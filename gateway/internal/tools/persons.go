package tools

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"sync"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// This file finds the token of the person who is asking, for servers where everybody signs in themselves.

const (
	// So long we use a token without asking for it again. Whoever signs out in the console is signed out after that time.
	trustToken = 30 * time.Second
	// A call may take a minute, so a token must not end before.
	leastTimeLeft = time.Minute
	mostTokens    = 10_000
)

// SignInKeeper is the control plane. It keeps the sign-ins of all people, and has them renewed by us, one after another:
// many servers accept each renewal only once.
type SignInKeeper interface {
	FindSignIn(ctx context.Context, serverID, personID string) (config.SignIn, error)
}

type whose struct{ server, person string }

type knownToken struct {
	token string
	until time.Time
}

// tokens remembers those of the last seconds.
type tokens struct {
	keeper  SignInKeeper
	signIns *SignIns

	mutex sync.Mutex
	known map[whose]knownToken
}

// find returns a *chat.Error if the person has to do something first.
func (tokens *tokens) find(ctx context.Context, server *config.ToolServer, key *config.Key) (string, error) {
	who := whose{server.ID, key.Person()}
	if who.person == "" {
		return "", chat.PermissionDenied(fmt.Sprintf("At %q everybody works with their own account, and no person is asking here. "+
			"Please use a key of a person, or an agent that works for one.", server.Name))
	}
	if token, isKnown := tokens.recall(who, time.Now()); isKnown {
		return token, nil
	}
	found, err := tokens.keeper.FindSignIn(ctx, server.ID, who.person)
	if err != nil {
		return "", fmt.Errorf("the control plane did not say how the person signs in: %w", err)
	}
	if found.Sealed == "" {
		return "", mustSignIn(server)
	}
	token, err := tokens.signIns.OpenToken(server.Address, found.Sealed)
	if err != nil {
		slog.Error("a sign-in cannot be opened", "server", server.Name, "error", err)
		return "", mustSignIn(server)
	}
	tokens.remember(who, token, found.EndsAt, time.Now())
	return token, nil
}

func mustSignIn(server *config.ToolServer) *chat.Error {
	return chat.PermissionDenied(fmt.Sprintf("You are not signed in at %q, or no longer. Please open it in the console, under Tools, and press \"Sign in\".", server.Name))
}

func (tokens *tokens) recall(who whose, now time.Time) (string, bool) {
	tokens.mutex.Lock()
	defer tokens.mutex.Unlock()
	known, isKnown := tokens.known[who]
	return known.token, isKnown && now.Before(known.until)
}

func (tokens *tokens) remember(who whose, token string, endsAt *time.Time, now time.Time) {
	until := now.Add(trustToken)
	if endsAt != nil && endsAt.Add(-leastTimeLeft).Before(until) {
		until = endsAt.Add(-leastTimeLeft)
	}
	tokens.mutex.Lock()
	defer tokens.mutex.Unlock()
	if len(tokens.known) >= mostTokens {
		clear(tokens.known) // rare, and it only costs one more question for each person
	}
	tokens.known[who] = knownToken{token, until}
}

func (tokens *tokens) forget(server *config.ToolServer, key *config.Key) {
	tokens.mutex.Lock()
	defer tokens.mutex.Unlock()
	delete(tokens.known, whose{server.ID, key.Person()})
}

// callAs calls a tool with the company's key, or as the person who is asking.
func (server *Server) callAs(ctx context.Context, key *config.Key, tool *config.Tool, call func(secrets config.Secrets) error) error {
	secrets := tool.Server.Secrets
	if !tool.Server.IsPersonal {
		return call(secrets)
	}
	token, err := server.tokens.find(ctx, tool.Server, key)
	if err != nil {
		return err
	}
	secrets.Key = token
	err = call(secrets)
	if errors.Is(err, errKeyRefused) {
		server.tokens.forget(tool.Server, key)
		return mustSignIn(tool.Server)
	}
	return err
}
