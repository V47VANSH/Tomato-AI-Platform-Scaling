package tools

import (
	"context"
	"crypto/subtle"
	"encoding/json/v2"
	"errors"
	"log/slog"
	"net/http"
	"time"
)

// This file has the addresses for the control plane that belong to signing in. See signin.go for the steps.

const longestSignIn = 20 * time.Second

type signInAnswer struct {
	Problem string     `json:"problem"` // for people. Empty: it worked
	IsOver  bool       `json:"is_over"` // it can never be renewed again
	Address string     `json:"address"` // where the browser has to go
	Sealed  string     `json:"sealed"`  // for the next step
	EndsAt  *time.Time `json:"ends_at"` // nil: nobody said
}

func (server *Server) beginSignIn(response http.ResponseWriter, request *http.Request) {
	answerStep(server, response, request, func(ctx context.Context, wish beginning) (answer signInAnswer, err error) {
		answer.Address, answer.Sealed, err = server.signIns.begin(ctx, wish)
		return answer, err
	})
}

func (server *Server) finishSignIn(response http.ResponseWriter, request *http.Request) {
	answerStep(server, response, request, func(ctx context.Context, back returning) (answer signInAnswer, err error) {
		answer.Sealed, answer.EndsAt, err = server.signIns.finish(ctx, back)
		return answer, err
	})
}

type renewing struct {
	URL    string `json:"url"`
	Sealed string `json:"sealed"`
}

func (server *Server) renewSignIn(response http.ResponseWriter, request *http.Request) {
	answerStep(server, response, request, func(ctx context.Context, old renewing) (answer signInAnswer, err error) {
		answer.Sealed, answer.EndsAt, err = server.signIns.renew(ctx, old.URL, old.Sealed)
		return answer, err
	})
}

// answerStep reads the question, does one step and answers. Question is a different type for each of them.
func answerStep[Question any](server *Server, response http.ResponseWriter, request *http.Request, step func(context.Context, Question) (signInAnswer, error)) {
	question, isReadable := readFromControlPlane[Question](server, response, request)
	if !isReadable {
		return
	}
	ctx, cancel := context.WithTimeout(request.Context(), longestSignIn)
	defer cancel()
	answer, err := step(ctx, question)
	if err != nil {
		slog.Warn("a sign-in at a tool server did not work", "error", err)
		answer = signInAnswer{Problem: explainSignIn(err), IsOver: errors.Is(err, errOver)}
	}
	sendJSON(response, http.StatusOK, answer)
}

func explainSignIn(err error) string {
	switch {
	case errors.Is(err, errOver):
		return "The sign-in is over. Please sign in again."
	case errors.Is(err, errNoSignIn), errors.Is(err, errStrangeSignIn):
		return "This server does not say where people sign in. Perhaps it wants a key instead."
	case errors.Is(err, errNoClient):
		return "This server only knows programs that somebody has registered there. Please enter the client id and its secret."
	case errors.Is(err, errOtherIssuer):
		return "The answer came from another place than the one where you signed in, so we did not use it."
	}
	return "Signing in there did not work. Please try again."
}

// readFromControlPlane checks the token that also opens the settings for us, and reads the question. false: it has answered.
func readFromControlPlane[Question any](server *Server, response http.ResponseWriter, request *http.Request) (question Question, isReadable bool) {
	if subtle.ConstantTimeCompare([]byte(request.Header.Get("Authorization")), []byte("Bearer "+server.parts.Token)) != 1 {
		sendJSON(response, http.StatusUnauthorized, map[string]string{"error": "this address is for the control plane"})
		return question, false
	}
	if err := json.UnmarshalRead(http.MaxBytesReader(response, request.Body, largestQuestion), &question); err != nil {
		sendJSON(response, http.StatusBadRequest, map[string]string{"error": "the question cannot be read"})
		return question, false
	}
	return question, true
}
