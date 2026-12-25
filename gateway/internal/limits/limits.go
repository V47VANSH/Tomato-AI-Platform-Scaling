package limits

import (
	"context"
	_ "embed" // lets the lines "//go:embed" below put a file into the program
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/records"
)

//go:embed admit.lua
var admitText string

//go:embed settle.lua
var settleText string

// Redis keeps a script after its first use. From then on only its short fingerprint travels.
var (
	admitScript  = redis.NewScript(admitText)
	settleScript = redis.NewScript(settleText)
)

// UsageRecords is the line in Redis from which the ingester takes usage records.
const UsageRecords = records.UsageStream

const (
	// longestWait is for one script. Redis usually answers in less than a millisecond (docs/architecture, "hot path").
	longestWait = 100 * time.Millisecond

	// reservationLasts is longer than any request, which takes four and a half minutes at most.
	reservationLasts = 5 * time.Minute

	// signLasts is how long we recognise a request that is settled a second time.
	signLasts = time.Hour
)

// Client is the part of a connection to Redis that we use.
type Client interface {
	redis.Scripter
	Set(ctx context.Context, key string, value any, lasts time.Duration) *redis.StatusCmd
	Exists(ctx context.Context, keys ...string) *redis.IntCmd
}

// Limits asks Redis, where all gateways count together.
type Limits struct {
	client        Client
	testAllowance int64
	now           func() time.Time
	wait          time.Duration // for one script
}

// New returns limits. testAllowance is what all test teams together may spend in a day, in micro-rupees.
//
// The client needs ContextTimeoutEnabled, as shared.Connect sets it. Otherwise the library ignores our 100 ms, and a Redis
// that hangs would hold every caller for five seconds.
func New(client Client, testAllowance int64) *Limits {
	return &Limits{client: client, testAllowance: testAllowance, now: time.Now, wait: longestWait}
}

// Ask is the question whether a request may go on.
type Ask struct {
	Request  string // its id. Asking twice with the same one reserves once
	Key      *config.Key
	Limits   []config.CountedLimit // that count for it, besides the budgets of its team
	Estimate Amount

	// IsPart: the request was admitted before, and this is only about the limits of one model that it goes to. The budgets of
	// the team and the requests per minute do not count a second time.
	IsPart bool

	// IsTool: it is a call of a tool, which costs nothing here. Only the requests per minute count, and they are counted
	// apart from those to models.
	IsTool bool

	// CanWait: nobody is waiting for the answer. It may use only the first 80 percent of each limit, so that live requests
	// still have the rest.
	CanWait bool
}

// shareOfWaiting is the part of a limit for requests that can wait, in percent.
const shareOfWaiting = 80

// leaveRoom returns the limit as it counts for this request.
func leaveRoom[Number int | int64](ask Ask, limit *Number) *Number {
	if limit == nil || !ask.CanWait {
		return limit
	}
	return new(*limit * shareOfWaiting / 100)
}

// Admission is the permission for one request. Whoever has one must settle it.
type Admission struct {
	request  string
	team     string
	counters []counter

	// At is the moment that decides which day and month the request counts for.
	At time.Time

	// PlacesLeft is how many more requests the key may send in this minute, or nil if it has no limit.
	PlacesLeft *int
}

// Refusal says which limit was reached.
type Refusal struct {
	Reason     Reason
	Period     config.Period // of the budget
	IsShared   bool          // it is the allowance of all test teams together
	Limit      *config.Limit // nil: it is a budget of the team, or the requests per minute of the key
	RetryAfter time.Duration // 0: waiting does not help

	counter string // its name
}

// Reason is what there is nothing left of.
type Reason string

// The reasons.
const (
	TooManyRequests Reason = "rate" // in one minute, with this key
	NoMoneyLeft     Reason = "money"
	NoTokensLeft    Reason = "tokens"
	NoRequestsLeft  Reason = "requests"
)

// Admit asks whether a request may go on, and reserves the estimate. Exactly one of the three results is set. An error
// means that Redis did not answer or has lost its counters. It says nothing about the limits.
func (limits *Limits) Admit(ctx context.Context, ask Ask) (*Admission, *Refusal, error) {
	ctx, cancel := context.WithTimeout(ctx, limits.wait)
	defer cancel()

	admission := limits.newAdmission(ask, limits.now())
	perMinute := leaveRoom(ask, ask.Key.PerMinute)
	if ask.IsPart {
		perMinute = nil
	}
	keys := append([]string{"tomato:rl:{" + admission.team + "}:" + ask.Key.CountsAs, admission.openReservations(), admission.reservation(), Ready}, admission.counterKeys()...)
	estimate := ask.Estimate
	values := []any{ask.Request, numberOrNothing(perMinute), estimate.MicroRupees, estimate.Tokens, estimate.Requests, reservationLasts.Milliseconds()}
	for _, counter := range admission.counters {
		limit := counter.limit
		if !counter.refuses() {
			limit = config.Budget{}
		}
		values = append(values, numberOrNothing(leaveRoom(ask, limit.MicroRupees)), numberOrNothing(leaveRoom(ask, limit.Tokens)),
			numberOrNothing(leaveRoom(ask, limit.Requests)), counter.forgetAfter())
	}

	answer, err := admitScript.Run(ctx, limits.client, keys, values...).Slice()
	if err != nil {
		return nil, nil, fmt.Errorf("the limits cannot be checked: %w", err)
	}
	refusal, err := admission.read(answer)
	if err != nil {
		return nil, nil, err
	}
	if refusal != nil {
		return nil, refusal, nil
	}
	return admission, nil, nil
}

func (limits *Limits) newAdmission(ask Ask, now time.Time) *Admission {
	return &Admission{request: ask.Request, team: ask.Key.Team.ID, At: now, counters: countersOf(ask, limits.testAllowance, now)}
}

// Check says whether Redis can count for us. It writes something, because a Redis whose memory is full still answers.
func (limits *Limits) Check(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, limits.wait)
	defer cancel()
	if err := limits.client.Set(ctx, "tomato:limits:check", "1", minute).Err(); err != nil {
		return err
	}
	found, err := limits.client.Exists(ctx, Ready).Result()
	if err == nil && found == 0 {
		return errEmpty
	}
	return err
}

var errUnknownAnswer = errors.New("the script for the limits gave an unknown answer")

// read understands what admit.lua returns.
func (admission *Admission) read(answer []any) (*Refusal, error) {
	if len(answer) < 2 {
		return nil, errUnknownAnswer
	}
	number, isNumber := answer[1].(int64)
	if !isNumber {
		return nil, errUnknownAnswer
	}
	switch answer[0] {
	case "empty":
		return nil, errEmpty
	case "admitted":
		if number >= 0 {
			places := int(number)
			admission.PlacesLeft = &places
		}
		return nil, nil
	case "rate":
		return &Refusal{Reason: TooManyRequests, RetryAfter: time.Duration(number) * time.Millisecond}, nil
	case "budget":
		reason, _ := answer[2].(string)
		return admission.counters[number-1].refusal(Reason(reason)), nil
	}
	return nil, errUnknownAnswer
}

// Settle replaces the reservation by what was really used. record is the usage record as JSON, or empty if no provider
// did any work. To settle twice does no harm.
func (limits *Limits) Settle(ctx context.Context, admission *Admission, used Amount, record []byte) error {
	ctx, cancel := context.WithTimeout(ctx, limits.wait)
	defer cancel()

	sign := admission.reservation() + ":settled"
	keys := append([]string{admission.openReservations(), admission.reservation(), sign, UsageRecords, Ready, records.AlertStream}, admission.counterKeys()...)
	values := []any{used.MicroRupees, used.Tokens, used.Requests, int(signLasts.Seconds()), record}
	for _, counter := range admission.counters {
		limit := counter.limit
		values = append(values, numberOrNothing(limit.MicroRupees), numberOrNothing(limit.Tokens), numberOrNothing(limit.Requests), counter.forgetAfter(), counter.about())
	}
	result, err := settleScript.Run(ctx, limits.client, keys, values...).Int()
	if err == nil && result == -1 {
		err = errEmpty
	}
	if err != nil {
		return fmt.Errorf("the usage of request %s was not counted: %w", admission.request, err)
	}
	return nil
}

func (admission *Admission) openReservations() string {
	return "tomato:resv:{" + admission.team + "}"
}

func (admission *Admission) reservation() string {
	return admission.openReservations() + ":" + admission.request
}

func (admission *Admission) counterKeys() []string {
	var keys []string
	for _, counter := range admission.counters {
		keys = append(keys, counter.key)
	}
	return keys
}

// CountedIn tells the ledger which limits this request counts for. It leaves out those of a minute: nobody needs them later.
func (admission *Admission) CountedIn() []records.CountedIn {
	var all []records.CountedIn
	for _, counter := range admission.counters {
		if counter.drawnBy == nil || counter.limit.Period == config.PerMinute {
			continue
		}
		entry := records.CountedIn{LimitID: counter.drawnBy.ID, Subject: counter.drawnBy.Subject, Counter: strings.TrimPrefix(counter.key, limitCounters)}
		if counter.window.resetsIn > 0 {
			entry.EndsAt = new(admission.At.Add(counter.window.resetsIn).UTC())
		}
		all = append(all, entry)
	}
	return all
}

// numberOrNothing writes a limit for a script, in which "" means that there is none. The square brackets make one function
// for both kinds of whole numbers.
func numberOrNothing[Number int | int64](limit *Number) string {
	if limit == nil {
		return ""
	}
	return fmt.Sprint(*limit)
}
