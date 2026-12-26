package auth

import (
	"context"
	"errors"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// An invented key and its hash, worked out with another program:  printf 'tmt_AAA…' | sha256sum
const (
	goodKey     = "tmt_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	goodKeyHash = "4e5214bdb6aa7f0039c22537ddaa79fff513fdea3a84d7f920ca6d8b6e15ef0e"
)

var noon = time.Date(2030, 1, 1, 12, 0, 0, 0, time.UTC)

// pretendKnown holds settings, and notes what it was asked for.
type pretendKnown struct {
	settings *config.Settings
	err      error
	asked    []string
}

func (known *pretendKnown) FindKey(_ context.Context, hash string) (*config.Key, *config.Settings, error) {
	known.asked = append(known.asked, hash)
	if known.err != nil {
		return nil, nil, known.err
	}
	return known.settings.FindKey(hash), known.settings, nil
}

func (known *pretendKnown) FindMember(_ context.Context, team, person string) (*config.Key, *config.Settings, error) {
	known.asked = append(known.asked, team+" "+person)
	if known.err != nil {
		return nil, nil, known.err
	}
	return known.settings.FindMember(team, person), known.settings, nil
}

func (known *pretendKnown) FindAgent(_ context.Context, id string) (*config.Key, *config.Settings, error) {
	known.asked = append(known.asked, id)
	return known.settings.FindAgent(id), known.settings, known.err
}

func (known *pretendKnown) FindPassKey(_ context.Context, id string) (*config.PassKey, error) {
	known.asked = append(known.asked, id)
	return known.settings.FindPassKey(id), nil
}

// withKey makes settings whose only key is the good one, after a change. Its people and pass keys are those of the example.
func withKey(t *testing.T, change func(key *config.KeyDocument, roles []config.RoleDocument)) *pretendKnown {
	t.Helper()
	text, err := os.ReadFile("../../../contracts/settings.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	document, err := config.ReadDocument(text)
	if err != nil {
		t.Fatal(err)
	}
	key := &document.Keys[0]
	key.Hash = goodKeyHash
	key.Networks = nil // from everywhere
	change(key, document.Roles)
	document.Keys = document.Keys[:1]
	document.Providers = document.Providers[:0] // no request is sent here
	document.Models, document.Routes[0].Targets, document.Routes[0].Shadow = nil, nil, nil
	document.Routes[1].Targets, document.Routes[2].Targets, document.Routes[2].Shadow = nil, nil, nil
	document.Everyone, document.ToolServers, document.VirtualServers = nil, nil, nil
	for position := range document.Access {
		document.Access[position].Things = nil
	}
	noKeys := config.Credentials{}
	settings, err := config.Prepare(document, noKeys, func(config.ProviderDocument, config.Secrets) providers.Provider { return nil })
	if err != nil {
		t.Fatal(err)
	}
	return &pretendKnown{settings: settings}
}

func unchanged(*config.KeyDocument, []config.RoleDocument) {}

func TestAGoodKey(t *testing.T) {
	keys := withKey(t, unchanged)
	for _, header := range []string{"Bearer " + goodKey, "bearer " + goodKey, "BEARER " + goodKey} {
		caller, problem := Check(t.Context(), keys, Proof{Authorization: header}, noon)
		if problem != nil {
			t.Fatalf("%q is refused: %v", header, problem)
		}
		if caller.Settings != keys.settings || caller.Key != keys.settings.FindKey(goodKeyHash) {
			t.Errorf("the caller is %+v", caller)
		}
	}
}

func TestWhatDoesNotLookLikeAKeyIsRefusedWithoutAQuestion(t *testing.T) {
	keys := withKey(t, unchanged)
	for _, header := range []string{
		"", "Bearer", "Bearer ", goodKey, "Basic " + goodKey, "Bearer  " + goodKey, "Bearer " + goodKey + " ",
		"Bearer " + goodKey + "A", "Bearer " + goodKey[:len(goodKey)-1], "Bearer sk_" + goodKey[4:], "Bearer " + goodKey[:46] + "!",
		"Bearer x" + goodKey,
	} {
		_, problem := Check(t.Context(), keys, Proof{Authorization: header}, noon)
		if problem == nil || problem.Status != http.StatusUnauthorized {
			t.Errorf("%q: got %v", header, problem)
		}
	}
	if len(keys.asked) != 0 {
		t.Errorf("we looked for %v", keys.asked)
	}
}

func TestAKeyThatDoesNotExist(t *testing.T) {
	_, problem := Check(t.Context(), withKey(t, unchanged), Proof{Authorization: "Bearer tmt_" + strings.Repeat("B", 43)}, noon)
	if problem == nil || problem.Status != http.StatusUnauthorized {
		t.Errorf("got %v", problem)
	}
}

// Telling a good customer that the key is wrong sends people searching for a mistake they did not make.
func TestAKeyThatCannotBeCheckedIsNotCalledWrong(t *testing.T) {
	_, problem := Check(t.Context(), &pretendKnown{err: errors.New("no connection")}, Proof{Authorization: "Bearer " + goodKey}, noon)
	if problem == nil || problem.Status != http.StatusServiceUnavailable || problem.RetryAfter != time.Second {
		t.Errorf("got %+v", problem)
	}
}

func TestAKeyEndsAtItsTime(t *testing.T) {
	keys := withKey(t, func(key *config.KeyDocument, _ []config.RoleDocument) { key.ExpiresAt = &noon })
	if _, problem := Check(t.Context(), keys, Proof{Authorization: "Bearer " + goodKey}, noon.Add(-1)); problem != nil {
		t.Errorf("just before: got %v", problem)
	}
	if _, problem := Check(t.Context(), keys, Proof{Authorization: "Bearer " + goodKey}, noon); problem == nil || problem.Status != http.StatusUnauthorized {
		t.Errorf("exactly then: got %v", problem)
	}
}

func TestWhoMayAskModels(t *testing.T) {
	cases := []struct {
		name        string
		owner       string
		uses        []string
		permissions []string
		reason      string // empty: may
	}{
		{"an application", "application", []string{"models"}, nil, ""},
		{"an agent, for models and tools", "agent", []string{"tools", "models"}, nil, ""},
		{"a service, for tools only", "service", []string{"tools"}, []string{callWithOwnKey}, "not made for"},
		{"a developer", "person", []string{"models"}, []string{callWithOwnKey}, ""},
		{"a former developer", "person", []string{"models"}, []string{"usage.read"}, "Your role in this team does not allow"},
		{"a report key", "person", []string{"reports"}, []string{callWithOwnKey}, "not made for"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			keys := withKey(t, func(key *config.KeyDocument, roles []config.RoleDocument) {
				key.OwnerKind, key.Uses = testCase.owner, testCase.uses
				roles[0].Permissions = testCase.permissions
			})
			_, problem := Check(t.Context(), keys, Proof{Authorization: "Bearer " + goodKey}, noon)
			if testCase.reason == "" {
				if problem != nil {
					t.Errorf("refused: %v", problem)
				}
				return
			}
			if problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, testCase.reason) {
				t.Errorf("got %v", problem)
			}
		})
	}
}

func TestWhoMayReadReports(t *testing.T) {
	for _, test := range []struct {
		name        string
		uses        []string
		permissions []string
		reason      string // empty: may
	}{
		{"a report key", []string{"reports"}, []string{readWithReportKey}, ""},
		{"its owner lost the right", []string{"reports"}, []string{callWithOwnKey, useTools}, "does not allow report keys"},
		{"a key for everything else", []string{"models", "tools"}, []string{readWithReportKey}, "Only a report key"},
	} {
		t.Run(test.name, func(t *testing.T) {
			keys := withKey(t, func(key *config.KeyDocument, roles []config.RoleDocument) {
				key.OwnerKind, key.Uses, roles[0].Permissions = "person", test.uses, test.permissions
			})
			_, problem := CheckForReports(t.Context(), keys, Proof{Authorization: "Bearer " + goodKey}, noon)
			if test.reason == "" && problem != nil {
				t.Errorf("refused: %v", problem)
			}
			if test.reason != "" && (problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, test.reason)) {
				t.Errorf("got %v", problem)
			}
		})
	}
}

func TestWhoMayUseTools(t *testing.T) {
	for _, test := range []struct {
		name        string
		uses        []string
		permissions []string
		reason      string // empty: may
	}{
		{"tools", []string{"tools"}, []string{useTools}, ""},
		{"only knowledge, which is found with a tool too", []string{"tools"}, []string{useKnowledge}, ""},
		{"a role without both", []string{"tools"}, []string{callWithOwnKey}, "does not allow tools"},
		{"a key for models", []string{"models"}, []string{useTools, useKnowledge}, "not made for tools"},
	} {
		t.Run(test.name, func(t *testing.T) {
			keys := withKey(t, func(key *config.KeyDocument, roles []config.RoleDocument) {
				key.OwnerKind, key.Uses, roles[0].Permissions = "person", test.uses, test.permissions
			})
			_, problem := CheckForTools(t.Context(), keys, Proof{Authorization: "Bearer " + goodKey}, noon)
			if test.reason == "" && problem != nil {
				t.Errorf("refused: %v", problem)
			}
			if test.reason != "" && (problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, test.reason)) {
				t.Errorf("got %v", problem)
			}
		})
	}
}
