package providers

import (
	"bufio"
	"bytes"
	"cmp"
	"context"
	"errors"
	"io"
	"net/http"
	"net/url"
	"sync"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// This file is what the adapters of both formats share: sending a question, finding out why it failed, and the time limits
// of an answer that arrives line by line.

// Account is where a provider is, and what proves to it that we may ask.
type Account struct {
	Name    string
	BaseURL string            // ends before "/chat/completions" or "/messages"
	Key     string            // empty: it needs none
	Headers map[string]string // what some servers want besides the key
}

// TimeLimits say how long one attempt may take.
type TimeLimits struct {
	FirstWord time.Duration // or first thought
	Whole     time.Duration
	Silence   time.Duration // between two lines. 0: no limit of its own
}

// DefaultTimeLimits are those of docs/architecture-v7.md, "One request, step by step".
var DefaultTimeLimits = TimeLimits{FirstWord: 10 * time.Second, Whole: 60 * time.Second}

const (
	// largestRefusal protects our memory from an error answer that never stops.
	largestRefusal = 1 << 20 // 1 MB

	// longestLine is the most memory that one piece of an answer may take.
	longestLine = 4 << 20 // 4 MB

	// longestGoodbye is how long the end of a finished answer may take before we give up its connection.
	longestGoodbye = time.Second
)

// ErrTooLong is the reason to give a context if a provider has only a certain time. Its failure is a TimedOut then, and not
// a CallerLeft.
var ErrTooLong = errors.New("the answer took too long")

var errNoFirstWord = errors.New("no first word in time")

var errEndedEarly = errors.New("the stream ended before the answer did")

// sender asks one account.
type sender struct {
	account Account
	client  *http.Client
	limits  TimeLimits
}

// Name is part of the interface Provider.
func (sender *sender) Name() string {
	return sender.account.Name
}

// send makes the request and returns the answer once its headers are there and say 200.
func (sender *sender) send(ctx context.Context, request chat.Request, path string, body []byte, headers map[string]string) (*http.Response, error) {
	call, err := http.NewRequestWithContext(ctx, http.MethodPost, sender.account.BaseURL+path, bytes.NewReader(body))
	if err != nil {
		return nil, &Failure{Kind: OurMistake, Provider: sender.account.Name, Cause: err} // the address is wrong
	}
	call.Header.Set("Content-Type", "application/json")
	call.Header.Set("User-Agent", "llm-gateway/1.0") // some providers refuse Go's own name for itself
	for name, value := range request.Headers {       // first, so that they cannot replace what shows who we are
		call.Header.Set(name, value)
	}
	for name, value := range headers {
		call.Header.Set(name, value)
	}
	for name, value := range sender.account.Headers { // last, so that a caller cannot replace what the account says
		call.Header.Set(name, value)
	}

	response, err := sender.client.Do(call)
	if err != nil {
		return nil, sender.explain(ctx, err, Unreachable)
	}
	if response.StatusCode != http.StatusOK {
		defer response.Body.Close()
		return nil, sender.refused(response)
	}
	return response, nil
}

// refused turns an answer with an error status into a Failure.
func (sender *sender) refused(response *http.Response) *Failure {
	// If the body cannot be read, the status still says enough.
	body, _ := io.ReadAll(io.LimitReader(response.Body, largestRefusal))
	told, _ := readRefusal(body)
	return &Failure{
		Kind:        kindOf(response.StatusCode, told.Message),
		Provider:    sender.account.Name,
		Status:      response.StatusCode,
		Explanation: told.Message,
		RetryAfter:  readRetryAfter(response.Header, time.Now()),
	}
}

// refusedLate is for an error that arrives after status 200. If it names no status, the provider has a problem.
func (sender *sender) refusedLate(told refusal) *Failure {
	status := told.status()
	kind := ServerError
	if status >= http.StatusBadRequest {
		kind = kindOf(status, told.Message)
	}
	return &Failure{Kind: kind, Provider: sender.account.Name, Status: status, Explanation: told.Message}
}

// explain finds out why a request ended early. "otherwise" is the reason if neither we nor the caller ended it.
func (sender *sender) explain(ctx context.Context, err error, otherwise FailureKind) *Failure {
	kind := otherwise
	switch context.Cause(ctx) {
	case nil:
	case errNoFirstWord:
		kind = TooSlow
	case ErrTooLong:
		kind = TimedOut
	default:
		kind = CallerLeft
	}
	return &Failure{Kind: kind, Provider: sender.account.Name, Cause: withoutAddress(err)}
}

// withoutAddress takes the address out of an error, because a custom model's address can hold a secret.
func withoutAddress(err error) error {
	if withAddress, ok := errors.AsType[*url.Error](err); ok {
		return withAddress.Err
	}
	return err
}

// openAnswer is an answer that is still arriving. The streams of both formats are built on it. It is not safe for use by two
// goroutines at once.
type openAnswer struct {
	sender     *sender
	ctx        context.Context
	stop       context.CancelCauseFunc
	firstWord  *time.Timer
	silence    *time.Timer // nil: no limit
	body       io.ReadCloser
	lines      *bufio.Scanner
	isFinished bool // the provider has said that this was all
	closeOnce  sync.Once
}

// open sends the question. All time limits begin now. Whoever has seen the first word must call hasBegun.
func (sender *sender) open(ctx context.Context, request chat.Request, path string, body []byte, headers map[string]string) (*openAnswer, error) {
	ctx, stop := context.WithCancelCause(ctx)
	whole := time.AfterFunc(sender.limits.Whole, func() { stop(ErrTooLong) })
	context.AfterFunc(ctx, func() { whole.Stop() }) // no timer stays behind when the answer is closed

	firstWord := time.AfterFunc(cmp.Or(request.FirstWord, sender.limits.FirstWord), func() { stop(errNoFirstWord) })
	response, err := sender.send(ctx, request, path, body, headers)
	if err != nil {
		firstWord.Stop()
		stop(nil)
		return nil, err
	}

	lines := bufio.NewScanner(response.Body)
	lines.Buffer(make([]byte, 0, 4<<10), longestLine)
	return &openAnswer{sender: sender, ctx: ctx, stop: stop, firstWord: firstWord, body: response.Body, lines: lines}, nil
}

// hasBegun ends the time limit for the first word, and begins the one for silence.
func (answer *openAnswer) hasBegun() {
	answer.firstWord.Stop()
	if limit := answer.sender.limits.Silence; limit > 0 {
		answer.silence = time.AfterFunc(limit, func() { answer.stop(ErrTooLong) })
	}
}

// scan waits for the next line. It returns false at the end, and when the connection breaks.
func (answer *openAnswer) scan() bool {
	hasLine := answer.lines.Scan()
	if answer.silence != nil {
		answer.silence.Reset(answer.sender.limits.Silence)
	}
	return hasLine
}

func (answer *openAnswer) endedEarly() *Failure {
	return &Failure{Kind: BrokenAnswer, Provider: answer.sender.Name(), Status: http.StatusOK, Cause: errEndedEarly}
}

// Close is part of the interface Stream.
func (answer *openAnswer) Close() {
	answer.closeOnce.Do(func() {
		answer.firstWord.Stop()
		if answer.silence != nil {
			answer.silence.Stop()
		}
		if answer.isFinished {
			go answer.sayGoodbye() // in a goroutine of its own, so that nobody waits for it
			return
		}
		answer.hangUp()
	})
}

// hangUp ends the request at once. The provider notices and stops working on it.
func (answer *openAnswer) hangUp() {
	answer.stop(nil)
	_ = answer.body.Close() // nothing is left to do if this fails
}

// sayGoodbye reads the few bytes that follow the end. Go uses a connection again only if it was read to its end, and a new
// one to a real provider takes longer than all our own work together.
func (answer *openAnswer) sayGoodbye() {
	tooLong := time.AfterFunc(longestGoodbye, answer.hangUp)
	defer tooLong.Stop()
	_, _ = io.Copy(io.Discard, answer.body) // if this fails, the connection is not used again, and that is all
	answer.hangUp()
}
