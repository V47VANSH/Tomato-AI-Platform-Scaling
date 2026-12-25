package auth

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json/v2"
	"errors"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

// example is a pass that the control plane made. Its tests check that it still makes the same.
type example struct {
	SigningKey []byte   `json:"signing_key"`
	Person     string   `json:"person_id"`
	Team       string   `json:"team_id"`
	Issued     int64    `json:"issued_at"`
	Ends       int64    `json:"ends_at"`
	Parts      []string `json:"pass"`
	OfAgent    []string `json:"pass_of_the_agent"`
	OfRunner   []string `json:"pass_for_an_evaluation"`
	PassKey    struct {
		ID string `json:"id"`
	} `json:"pass_key"`
}

// whileItLasts is a moment within the five minutes of the example.
var whileItLasts = time.Unix(1893456100, 0)

func readPassExample(t *testing.T) example {
	t.Helper()
	text, err := os.ReadFile("../../../contracts/pass.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	var found example
	if err := json.Unmarshal(text, &found); err != nil {
		t.Fatal(err)
	}
	return found
}

// sign makes a pass as the control plane does, or as somebody would who tries to cheat.
func sign(seed []byte, header, claims string) string {
	content := base64.RawURLEncoding.EncodeToString([]byte(header)) + "." + base64.RawURLEncoding.EncodeToString([]byte(claims))
	signature := ed25519.Sign(ed25519.NewKeyFromSeed(seed), []byte(content))
	return content + "." + base64.RawURLEncoding.EncodeToString(signature)
}

func TestAPassOfTheControlPlane(t *testing.T) {
	example, known := readPassExample(t), withKey(t, unchanged)
	header := "Bearer " + strings.Join(example.Parts, ".")

	for _, now := range []time.Time{time.Unix(example.Issued, 0), time.Unix(example.Ends, -1)} {
		caller, problem := Check(t.Context(), known, Proof{Authorization: header}, now)
		if problem != nil {
			t.Fatalf("refused at %s: %v", now, problem)
		}
		if caller.Settings != known.settings || caller.Key.ID != nil || caller.Key.ActorID != example.Person || caller.Key.Team.ID != example.Team {
			t.Errorf("the caller is %+v", caller.Key)
		}
	}

	known.asked = nil
	if _, problem := Check(t.Context(), known, Proof{Authorization: header}, time.Unix(example.Ends, 0)); problem == nil || problem.Status != http.StatusUnauthorized || !strings.Contains(problem.Message, "has ended") {
		t.Errorf("after five minutes: %v", problem)
	}
	if len(known.asked) != 0 {
		t.Errorf("we looked for %v", known.asked)
	}
}

func TestAnEvaluationIsAskedForByAPerson(t *testing.T) {
	example, known := readPassExample(t), withKey(t, unchanged)
	for _, testCase := range []struct {
		parts        []string
		isEvaluation bool
	}{{example.OfRunner, true}, {example.Parts, false}} {
		caller, problem := Check(t.Context(), known, Proof{Authorization: "Bearer " + strings.Join(testCase.parts, ".")}, whileItLasts)
		if problem != nil || caller.IsEvaluation != testCase.isEvaluation || caller.Key.ActorID != example.Person {
			t.Errorf("got %+v, %v", caller, problem)
		}
	}
}

func TestPassesThatNobodyShouldBelieve(t *testing.T) {
	example := readPassExample(t)
	stranger := []byte(strings.Repeat("s", ed25519.SeedSize))
	const (
		header = `{"alg":"EdDSA","kid":"81ebc23c","typ":"tomato-pass+jwt"}`
		claims = `{"sub":"01900000-0000-7000-8000-000000000701","team":"01900000-0000-7000-8000-000000000502","exp":1893456300}`
	)
	if _, problem := Check(t.Context(), withKey(t, unchanged), Proof{Authorization: "Bearer " + sign(example.SigningKey, header, claims)}, whileItLasts); problem != nil {
		t.Fatalf("not even the good one is accepted: %v", problem)
	}
	otherTeam := strings.Replace(claims, "0502", "0501", 1)
	good := strings.Split(sign(example.SigningKey, header, claims), ".")
	changed := strings.Split(sign(example.SigningKey, header, otherTeam), ".")

	for name, secret := range map[string]string{
		"signed by a stranger":          sign(stranger, header, claims),
		"signed with a key we lack":     sign(stranger, strings.Replace(header, "81ebc23c", "00000000", 1), claims),
		"another team, old signature":   good[0] + "." + changed[1] + "." + good[2],
		"a login token":                 sign(example.SigningKey, strings.Replace(header, "tomato-pass+jwt", "JWT", 1), claims),
		"the pass of a customer":        sign(example.SigningKey, strings.Replace(header, "tomato-pass", "tomato-customer-pass", 1), claims),
		"it says that it needs nothing": sign(example.SigningKey, strings.Replace(header, "EdDSA", "none", 1), claims),
		"another kind of signature":     sign(example.SigningKey, strings.Replace(header, "EdDSA", "HS256", 1), claims),
		"without an end":                sign(example.SigningKey, header, strings.Replace(claims, `,"exp":1893456300`, "", 1)),
		"a header that is not JSON":     sign(example.SigningKey, `{"alg":"EdDSA",`, claims),
		"claims that are not JSON":      sign(example.SigningKey, header, `{"sub":"01900000-0000`),
		"a name that is a number":       sign(example.SigningKey, header, `{"sub":5,"team":"01900000-0000-7000-8000-000000000502","exp":1893456300}`),
		"without its signature":         good[0] + "." + good[1] + ".",
		"only two parts":                good[0] + "." + good[1],
		"half a signature":              good[0] + "." + good[1] + "." + good[2][:43],
		"very long":                     sign(example.SigningKey, header, `{"x":"`+strings.Repeat("x", 2000)+`"}`),
	} {
		_, problem := Check(t.Context(), withKey(t, unchanged), Proof{Authorization: "Bearer " + secret}, whileItLasts)
		if problem == nil || problem.Status != http.StatusUnauthorized || problem.Code != "invalid_api_key" {
			t.Errorf("%s: got %v", name, problem)
		}
	}
}

// A pass says who somebody is. What they may do is looked up at every request, so losing a role counts at once.
func TestWhatAPassDoesNotSay(t *testing.T) {
	example := readPassExample(t)
	for _, testCase := range []struct{ name, person, team, reason string }{
		{"may only look in this team", example.Person, "01900000-0000-7000-8000-000000000501", "Your role in this team does not allow"},
		{"has left the team", "01900000-0000-7000-8000-000000000799", example.Team, "no longer a member"},
		{"the team is gone", example.Person, "01900000-0000-7000-8000-000000000599", "no longer a member"},
	} {
		claims := `{"sub":"` + testCase.person + `","team":"` + testCase.team + `","exp":1893456300}`
		secret := sign(example.SigningKey, `{"alg":"EdDSA","kid":"81ebc23c","typ":"tomato-pass+jwt"}`, claims)
		_, problem := Check(t.Context(), withKey(t, unchanged), Proof{Authorization: "Bearer " + secret}, whileItLasts)
		if problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, testCase.reason) {
			t.Errorf("%s: got %v", testCase.name, problem)
		}
	}
}

func TestAPassThatCannotBeCheckedIsNotCalledWrong(t *testing.T) {
	known := withKey(t, unchanged)
	known.err = errors.New("no connection")
	header := "Bearer " + strings.Join(readPassExample(t).Parts, ".")
	if _, problem := Check(t.Context(), known, Proof{Authorization: header}, whileItLasts); problem == nil || problem.Status != http.StatusServiceUnavailable {
		t.Errorf("somebody who may have joined a moment ago: got %v", problem)
	}
	if _, problem := Check(t.Context(), noPassKeys{known}, Proof{Authorization: header}, whileItLasts); problem == nil || problem.Status != http.StatusServiceUnavailable {
		t.Errorf("a signing key that may be new: got %v", problem)
	}
}

// noPassKeys does not know the signing key, and cannot ask for newer settings.
type noPassKeys struct{ Known }

func (known noPassKeys) FindPassKey(context.Context, string) (*config.PassKey, error) {
	return nil, errors.New("no connection")
}
