// Package auth decides who is calling and whether they may. This file is about API keys, pass.go about people who come
// from the console.
package auth

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"log/slog"
	"regexp"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

const (
	useForModels  = "models"
	useForTools   = "tools"
	useForReports = "reports"

	// What a role needs, for people and for applications. Which of the two, depends on the tool (config.FindDoor).
	useTools     = "tools.use"
	useKnowledge = "knowledge.use"

	// callWithOwnKey is what a role needs so that a person's own key works, or their pass from the console. It is the same
	// permission as for making such a key, so a key stops when its owner could no longer make one.
	callWithOwnKey = "development_keys.create"

	readWithReportKey = "report_keys.create" // the same for a report key (docs/decisions/0025)

	tryAgainSoon = time.Second
)

// keyForm is how every key looks:  tmt_Zk3vQ8dK1mP0aXw7Lr5tYc2uBn9eHs4gJi6oVf-_qEA  (tmt_ and 32 random bytes in base64)
var keyForm = regexp.MustCompile(`^tmt_[A-Za-z0-9_-]{43}$`)

// Known is where we look up who is calling. *config.Store is one.
type Known interface {
	FindKey(ctx context.Context, hash string) (*config.Key, *config.Settings, error)
	FindMember(ctx context.Context, team, person string) (*config.Key, *config.Settings, error)
	FindAgent(ctx context.Context, id string) (*config.Key, *config.Settings, error)
	FindPassKey(ctx context.Context, id string) (*config.PassKey, error)
}

// Caller is who sent a request, and the settings that hold for the whole of this request.
type Caller struct {
	Key      *config.Key
	Settings *config.Settings

	// IsEvaluation: our eval runner asks for this person, to compare prompts and models. Nobody waits for the answer.
	IsEvaluation bool
}

// Check finds the caller of a request, and refuses who may not ask a model.
func Check(ctx context.Context, known Known, proof Proof, now time.Time) (Caller, *chat.Error) {
	return checkFor(ctx, known, proof, now, mayAskModels)
}

// CheckForTools does the same, and refuses who may not use tools.
func CheckForTools(ctx context.Context, known Known, proof Proof, now time.Time) (Caller, *chat.Error) {
	return checkFor(ctx, known, proof, now, mayUseTools)
}

// CheckForReports is for our own server with tools. Only a report key opens it. Which numbers it shows, the control plane decides.
func CheckForReports(ctx context.Context, known Known, proof Proof, now time.Time) (Caller, *chat.Error) {
	return checkFor(ctx, known, proof, now, mayReadReports)
}

func checkFor(ctx context.Context, known Known, proof Proof, now time.Time, may func(*config.Key) *chat.Error) (Caller, *chat.Error) {
	caller, problem := findCaller(ctx, known, ReadBearer(proof.Authorization), now)
	if problem == nil {
		problem = checkNetwork(caller.Key, proof.From)
	}
	if problem == nil {
		problem = may(caller.Key)
	}
	if problem != nil {
		return Caller{}, problem
	}
	return caller, nil
}

func findCaller(ctx context.Context, known Known, text string, now time.Time) (Caller, *chat.Error) {
	switch {
	case keyForm.MatchString(text):
		return checkKey(ctx, known, text, now)
	case passForm.MatchString(text):
		return checkPass(ctx, known, text, now)
	default:
		return Caller{}, chat.InvalidKey() // without asking anybody, so that nonsense costs us nothing
	}
}

func checkKey(ctx context.Context, known Known, text string, now time.Time) (Caller, *chat.Error) {
	key, settings, err := known.FindKey(ctx, hashKey(text))
	if err != nil {
		return Caller{}, cannotCheck(err)
	}
	if key == nil || isExpired(key, now) {
		return Caller{}, chat.InvalidKey()
	}
	return Caller{Key: key, Settings: settings}, nil
}

func cannotCheck(err error) *chat.Error {
	slog.Warn("a key could not be checked", "error", err)
	return chat.Unavailable("The API key could not be checked right now. It may be correct. Please try again.", tryAgainSoon)
}

// ReadBearer returns what follows the word "Bearer", which may be written in any case, as HTTP says.
func ReadBearer(authorization string) string {
	scheme, text, _ := strings.Cut(authorization, " ")
	if !strings.EqualFold(scheme, "Bearer") {
		return ""
	}
	return text
}

// hashKey is one-way. Whoever reads our settings learns no key. A slow hash, as for passwords, is not needed: nobody can
// guess 32 random bytes.
func hashKey(key string) string {
	digest := sha256.Sum256([]byte(key))
	return hex.EncodeToString(digest[:])
}

// isExpired also ends a key whose time runs out while we have no contact with the control plane.
func isExpired(key *config.Key, now time.Time) bool {
	return key.ExpiresAt != nil && !now.Before(*key.ExpiresAt)
}

func mayUseTools(key *config.Key) *chat.Error {
	if !key.MayBeUsedFor(useForTools) {
		return chat.PermissionDenied("This API key was not made for tools.")
	}
	if !key.Allows(useTools) && !key.Allows(useKnowledge) {
		return chat.PermissionDenied("The role of this caller does not allow tools.")
	}
	return nil
}

func mayReadReports(key *config.Key) *chat.Error {
	if !key.MayBeUsedFor(useForReports) {
		return chat.PermissionDenied("Only a report key opens this address. You can make one in the console, on the page of your keys.")
	}
	if !key.Allows(readWithReportKey) {
		return chat.PermissionDenied("Your role in this team does not allow report keys any more.")
	}
	return nil
}

func mayAskModels(key *config.Key) *chat.Error {
	if !key.MayBeUsedFor(useForModels) {
		return chat.PermissionDenied("This API key was not made for LLM requests.")
	}
	if key.OwnerKind == config.OwnedByPerson && !key.Allows(callWithOwnKey) {
		return chat.PermissionDenied("Your role in this team does not allow LLM requests of your own.")
	}
	return nil
}
