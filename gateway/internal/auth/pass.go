package auth

import (
	"context"
	"encoding/base64"
	"encoding/json/v2"
	"regexp"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// A pass is a JSON Web Token with one kind of signature. The name keeps it apart from the login token of the console, and
// from the passes that customers will get, which are not for LLM requests.
const (
	passKind      = "tomato-pass+jwt"
	passSignature = "EdDSA"
)

// passForm is how every pass looks: three parts in base64 with dots between them. The last one is a signature of 64 bytes.
var passForm = regexp.MustCompile(`^eyJ[A-Za-z0-9_-]{10,200}\.eyJ[A-Za-z0-9_-]{10,500}\.[A-Za-z0-9_-]{86}$`)

// pass is what the control plane gives to somebody who is signed in to the console. It says who they are and nothing about
// what they may do: that is in our settings, and there a change counts at once (docs/decisions/0025).
type pass struct {
	person, team string
	agent        string // that works for this person, or for nobody in particular. Empty: the person is asking themselves
	isEvaluation bool   // a comparison that this person has started
	ends         time.Time
	keyID        string // who checks the signature
	content      []byte // what was signed
	signature    []byte
}

// checkPass finds the person whom a pass stands for.
func checkPass(ctx context.Context, known Known, text string, now time.Time) (Caller, *chat.Error) {
	pass, isReadable := readPass(text)
	if !isReadable || !now.Before(pass.ends) {
		return Caller{}, chat.InvalidPass() // without asking anybody, so that nonsense costs us nothing
	}
	key, err := known.FindPassKey(ctx, pass.keyID)
	if err != nil {
		return Caller{}, cannotCheck(err)
	}
	if key == nil || !key.HasSigned(pass.content, pass.signature) {
		return Caller{}, chat.InvalidPass()
	}
	// Only now do we know that the control plane wrote it.
	if pass.agent != "" {
		return findAgent(ctx, known, pass)
	}
	return findMember(ctx, known, pass)
}

func findMember(ctx context.Context, known Known, pass pass) (Caller, *chat.Error) {
	person, settings, err := known.FindMember(ctx, pass.team, pass.person)
	if err != nil {
		return Caller{}, cannotCheck(err)
	}
	if person == nil {
		return Caller{}, chat.PermissionDenied("You are no longer a member of this team, or the team was disabled.")
	}
	return Caller{Key: person, Settings: settings, IsEvaluation: pass.isEvaluation}, nil
}

// findAgent finds an agent that we run, and the person for whom it works. Whoever has left their team is not served any more.
func findAgent(ctx context.Context, known Known, pass pass) (Caller, *chat.Error) {
	agent, settings, err := known.FindAgent(ctx, pass.agent)
	if err != nil {
		return Caller{}, cannotCheck(err)
	}
	if agent == nil {
		return Caller{}, chat.PermissionDenied("This agent was switched off, or its team was.")
	}
	if pass.person == "" {
		return Caller{Key: agent, Settings: settings}, nil
	}
	person, problem := findMember(ctx, known, pass)
	if problem != nil {
		return Caller{}, problem
	}
	return Caller{Key: agent.WorkingFor(person.Key), Settings: settings}, nil
}

// readPass only takes it apart. Nothing in it can be trusted before its signature is checked.
func readPass(text string) (found pass, isReadable bool) {
	var header struct {
		Kind      string `json:"typ"`
		Signature string `json:"alg"`
		KeyID     string `json:"kid"`
	}
	var claims struct {
		Person string `json:"sub"`
		Team   string `json:"team"`
		Agent  string `json:"agent"`
		For    string `json:"for"`
		Ends   int64  `json:"exp"` // seconds since 1970
	}
	parts := strings.Split(text, ".")
	signature, err := base64.RawURLEncoding.DecodeString(parts[2])
	if err != nil || !readPart(parts[0], &header) || !readPart(parts[1], &claims) {
		return pass{}, false
	}
	// We never let the pass choose how it is checked. Whoever writes "alg": "none" would need no signature at all.
	if header.Kind != passKind || header.Signature != passSignature {
		return pass{}, false
	}
	return pass{
		person: claims.Person, team: claims.Team, agent: claims.Agent, isEvaluation: claims.For == "evaluation", ends: time.Unix(claims.Ends, 0),
		keyID: header.KeyID, content: []byte(parts[0] + "." + parts[1]), signature: signature,
	}, true
}

func readPart(part string, into any) bool {
	text, err := base64.RawURLEncoding.DecodeString(part)
	return err == nil && json.Unmarshal(text, into) == nil
}
