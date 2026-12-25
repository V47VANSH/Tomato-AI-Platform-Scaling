package ingester

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"

	"tomato-ai-platform/gateway/internal/limits"
)

// Refusal means that the database will never accept a record, however often we try.
type Refusal struct {
	Code string // Postgres's own name for the reason, such as 23514
}

// Error makes a Refusal an error.
func (refusal *Refusal) Error() string { return "the database refuses the record: " + refusal.Code }

// Database is one of our two databases. We have the right to call a few functions there, and none to change a table
// (docs/decisions/0038).
type Database struct {
	pool *pgxpool.Pool
}

// ConnectDatabase reads an address such as postgresql://user:password@host/name. It does not wait for the connection.
func ConnectDatabase(ctx context.Context, address string) (*Database, error) {
	config, err := pgxpool.ParseConfig(address)
	if err != nil {
		return nil, errors.New("not an address such as postgresql://user:password@host/name") // err would repeat the password
	}
	config.MaxConns = 3 // one for the records, one for a gateway's journal, one to prepare tables
	config.ConnConfig.ConnectTimeout = 5 * time.Second
	// Whoever holds a table for long must not hold us as well. The records wait in Redis.
	config.ConnConfig.RuntimeParams["lock_timeout"] = "5s"
	config.ConnConfig.RuntimeParams["statement_timeout"] = "30s"
	config.ConnConfig.RuntimeParams["application_name"] = "ingester"
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		return nil, err
	}
	return &Database{pool: pool}, nil
}

// Close ends all connections.
func (database *Database) Close() { database.pool.Close() }

// AddUsage is a Save for the ledger, in the main database.
func (database *Database) AddUsage(ctx context.Context, all []string) (int, error) {
	return database.add(ctx, "SELECT billing.add_usage($1::jsonb)", all)
}

// AddTraces is a Save for the traces, in their own database.
func (database *Database) AddTraces(ctx context.Context, all []string) (int, error) {
	return database.add(ctx, "SELECT telemetry.add_traces($1::jsonb)", all)
}

func (database *Database) add(ctx context.Context, call string, all []string) (added int, err error) {
	err = database.pool.QueryRow(ctx, call, asList(all)).Scan(&added)
	return added, asRefusal(err)
}

// asRefusal finds out whether another attempt could help.
func asRefusal(err error) error {
	problem, isFromPostgres := errors.AsType[*pgconn.PgError](err)
	// Class 22: a value is not possible. Class 23: a rule of the table is broken.
	if isFromPostgres && (strings.HasPrefix(problem.Code, "22") || strings.HasPrefix(problem.Code, "23")) {
		return &Refusal{Code: problem.Code}
	}
	return err
}

// PrepareMonths creates the next parts of the ledger, and drops what nobody needs any more of the limits.
func (database *Database) PrepareMonths(ctx context.Context) error {
	_, err := database.pool.Exec(ctx, "SELECT billing.prepare_months(), billing.forget_limit_use()")
	return err
}

// PrepareDays creates the next parts of the traces, and drops what is too old, also from the summary by minute.
func (database *Database) PrepareDays(ctx context.Context) error {
	_, err := database.pool.Exec(ctx, "SELECT telemetry.prepare_days(), telemetry.forget_minutes()")
	return err
}

// ReadSpent and ReadCounted make this a limits.Ledger.
func (database *Database) ReadSpent(ctx context.Context, beginOfDay, beginOfMonth time.Time) ([]limits.Spent, error) {
	rows, err := database.pool.Query(ctx, `
		SELECT team_id::text, day_micro_inr, day_tokens, month_micro_inr, month_tokens, total_micro_inr, total_tokens
		FROM billing.spent($1, $2)`, beginOfDay, beginOfMonth)
	if err != nil {
		return nil, err
	}
	teams, err := pgx.CollectRows(rows, func(row pgx.CollectableRow) (spent limits.Spent, err error) {
		err = row.Scan(&spent.Team, &spent.Day.MicroRupees, &spent.Day.Tokens, &spent.Month.MicroRupees, &spent.Month.Tokens,
			&spent.Ever.MicroRupees, &spent.Ever.Tokens)
		return spent, err
	})
	if err != nil {
		return nil, fmt.Errorf("the ledger cannot be read: %w", err)
	}
	return teams, nil
}

// ReadCounted returns what was used of all limits whose period is not over.
func (database *Database) ReadCounted(ctx context.Context) ([]limits.Counted, error) {
	rows, err := database.pool.Query(ctx, "SELECT counter, ends_at, micro_inr, tokens, requests FROM billing.limits_in_use()")
	if err != nil {
		return nil, err
	}
	all, err := pgx.CollectRows(rows, func(row pgx.CollectableRow) (counted limits.Counted, err error) {
		used := &counted.Used
		err = row.Scan(&counted.Counter, &counted.EndsAt, &used.MicroRupees, &used.Tokens, &used.Requests)
		return counted, err
	})
	if err != nil {
		return nil, fmt.Errorf("the use of the limits cannot be read: %w", err)
	}
	return all, nil
}
