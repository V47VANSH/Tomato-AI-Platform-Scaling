package config

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"io"
	"log/slog"
	"net/http"
	"strconv"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

const (
	// longestCreation is how long an evaluator waits for a new team before we say that it does not work.
	longestCreation = 10 * time.Second

	largestCreationAnswer = 64 << 10 // 64 KB. The answer is one key, or one sentence

	// tryAgainAfterFault is a guess: a control plane that restarts is back within seconds.
	tryAgainAfterFault = 5 * time.Second
)

// CreateTestTeam asks the control plane for a team with one key. wish is what the evaluator sent, and may be empty.
// callerAddress is where the evaluator called from, because one address may create only so many teams.
func (controlPlane *ControlPlane) CreateTestTeam(ctx context.Context, wish []byte, callerAddress string) (key string, problem *chat.Error) {
	ctx, cancel := context.WithTimeout(ctx, longestCreation)
	defer cancel()
	answer, err := controlPlane.postTestTeam(ctx, wish, callerAddress)
	if err != nil {
		slog.Warn("no test team was created", "reason", err)
		return "", cannotCreate()
	}

	switch answer.status {
	case http.StatusOK:
		if answer.APIKey != "" {
			return answer.APIKey, nil
		}
	case http.StatusBadRequest:
		return "", chat.InvalidRequest(answer.Field, answer.Message)
	case http.StatusNotFound: // the hook is switched off there
		return "", chat.NoSuchAddress()
	case http.StatusTooManyRequests:
		return "", chat.TooManyRequests(answer.Message, answer.retryAfter)
	}
	slog.Warn("no test team was created", "status", answer.status)
	return "", cannotCreate()
}

func cannotCreate() *chat.Error {
	return chat.Unavailable("Test teams cannot be created at the moment.", tryAgainAfterFault)
}

// creationAnswer is either a key, or a reason and perhaps the field that is wrong.
type creationAnswer struct {
	APIKey  string `json:"api_key"`
	Message string `json:"message"`
	Field   string `json:"field"` // null becomes ""

	status     int
	retryAfter time.Duration
}

func (controlPlane *ControlPlane) postTestTeam(ctx context.Context, wish []byte, callerAddress string) (creationAnswer, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, controlPlane.address+"/internal/eval/team", bytes.NewReader(wish))
	if err != nil {
		return creationAnswer{}, err
	}
	request.Header.Set("Authorization", "Bearer "+controlPlane.token)
	request.Header.Set("X-Caller-Address", callerAddress)
	response, err := controlPlane.client.Do(request)
	if err != nil {
		return creationAnswer{}, err
	}
	defer response.Body.Close()

	var answer creationAnswer
	text, err := io.ReadAll(io.LimitReader(response.Body, largestCreationAnswer))
	if err != nil {
		return creationAnswer{}, err
	}
	if err := json.Unmarshal(text, &answer); err != nil {
		// Without err: it could repeat a part of the answer, and that may be a key.
		slog.Warn("the control plane's answer about a test team is not readable", "status", response.StatusCode)
	}
	answer.status = response.StatusCode
	seconds, _ := strconv.Atoi(response.Header.Get("Retry-After")) // 0 if there is none
	answer.retryAfter = time.Duration(seconds) * time.Second
	return answer, nil
}
