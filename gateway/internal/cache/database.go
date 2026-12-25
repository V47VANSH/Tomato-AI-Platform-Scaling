package cache

import (
	"context"
	"errors"
	"strconv"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

const mostConnections = 10 // for each gateway. A search takes about a millisecond

// Database is the table cache.entries. Its row rules show us one team at a time, and only after we have said which.
type Database struct{ pool *pgxpool.Pool }

// ConnectDatabase reads an address such as postgresql://user:password@host/name. It does not wait for the connection.
func ConnectDatabase(ctx context.Context, address string) (*Database, error) {
	config, err := pgxpool.ParseConfig(address)
	if err != nil {
		return nil, errors.New("not an address such as postgresql://user:password@host/name") // err would repeat the password
	}
	config.MaxConns = mostConnections
	config.ConnConfig.ConnectTimeout = 2 * time.Second
	config.ConnConfig.RuntimeParams["statement_timeout"] = "10s"
	config.ConnConfig.RuntimeParams["application_name"] = "gateway"
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		return nil, err
	}
	return &Database{pool: pool}, nil
}

// Close ends all connections.
func (database *Database) Close() { database.pool.Close() }

// A place has the same question in other words, so first come those with the same text and then those with the same words.
const findSame = `
SELECT answer, model, input_tokens, output_tokens, (question = $3 OR words = $4) AS is_same
FROM cache.entries
WHERE team_id = $1 AND place = $2 AND created_at > now() - make_interval(secs => $5) AND model = ANY ($6)
ORDER BY question = $3 DESC, words = $4 DESC, created_at DESC
LIMIT 1`

// "<=>" is how far two directions are from each other: 0 is the same. There is no index for it on purpose: an index finds
// nearly all of the nearest, and only after it has forgotten which place we want.
const findSimilar = `
SELECT question, answer, model, input_tokens, output_tokens
FROM cache.entries
WHERE team_id = $1 AND place = $2 AND created_at > now() - make_interval(secs => $3) AND model = ANY ($4)
  AND 1 - (meaning <=> $5::vector) >= $6
ORDER BY meaning <=> $5::vector
LIMIT $7`

const keep = `
INSERT INTO cache.entries (team_id, place, question, words, meaning, answer, model, input_tokens, output_tokens)
VALUES ($1, $2, $3, $4, $5::vector, $6, $7, $8, $9)
ON CONFLICT (team_id, place, question) DO UPDATE
SET answer = excluded.answer, model = excluded.model, input_tokens = excluded.input_tokens,
  output_tokens = excluded.output_tokens, created_at = now()`

// FindSame is part of the interface Store.
func (database *Database) FindSame(ctx context.Context, question Question, lasts time.Duration, models []string) (answer Answer, isSame, isThere bool, err error) {
	err = database.forTeam(ctx, question.TeamID, func(rows pgx.Rows) error {
		isThere = true
		return rows.Scan(&answer.Text, &answer.Model, &answer.InputTokens, &answer.OutputTokens, &isSame)
	}, findSame, question.TeamID, question.place[:], question.Text, question.words, lasts.Seconds(), models)
	return answer, isSame, isThere, err
}

// FindSimilar is part of the interface Store.
func (database *Database) FindSimilar(ctx context.Context, question Question, meaning []float32, policy Policy, models []string, most int) (similar []Similar, err error) {
	err = database.forTeam(ctx, question.TeamID, func(rows pgx.Rows) error {
		var one Similar
		err := rows.Scan(&one.Question, &one.Answer.Text, &one.Answer.Model, &one.Answer.InputTokens, &one.Answer.OutputTokens)
		similar = append(similar, one)
		return err
	}, findSimilar, question.TeamID, question.place[:], policy.Lasts.Seconds(), models, writeVector(meaning), policy.Similarity, most)
	return similar, err
}

// Keep is part of the interface Store. The same question again replaces its older answer.
func (database *Database) Keep(ctx context.Context, question Question, meaning []float32, answer Answer) error {
	return database.forTeam(ctx, question.TeamID, nil, keep, question.TeamID, question.place[:], question.Text, question.words,
		writeVector(meaning), answer.Text, answer.Model, answer.InputTokens, answer.OutputTokens)
}

// ForgetOld is part of the interface Store.
func (database *Database) ForgetOld(ctx context.Context, mostInOnePlace int) error {
	_, err := database.pool.Exec(ctx, "SELECT cache.forget_old($1)", mostInOnePlace)
	return err
}

// forTeam says for which team we work, and runs one statement. Both go to the database in one message, which is also one
// transaction. So the name of the team is forgotten afterwards.
func (database *Database) forTeam(ctx context.Context, teamID string, read func(pgx.Rows) error, statement string, values ...any) error {
	var batch pgx.Batch
	batch.Queue("SELECT set_config('app.team', $1, true)", teamID)
	batch.Queue(statement, values...).Query(func(rows pgx.Rows) error {
		for rows.Next() {
			if err := read(rows); err != nil {
				return err
			}
		}
		return rows.Err()
	})
	return database.pool.SendBatch(ctx, &batch).Close()
}

// writeVector writes numbers the way Postgres reads them: [0.1,0.2]
func writeVector(numbers []float32) string {
	var text strings.Builder
	text.WriteByte('[')
	for position, number := range numbers {
		if position > 0 {
			text.WriteByte(',')
		}
		text.WriteString(strconv.FormatFloat(float64(number), 'g', -1, 32))
	}
	text.WriteByte(']')
	return text.String()
}
