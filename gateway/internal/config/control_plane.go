package config

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"
)

// largestSettings protects our memory. 10,000 keys take about 4 MB.
const largestSettings = 64 << 20 // 64 MB

// ControlPlane asks the control plane for settings, at its internal address.
type ControlPlane struct {
	address string // such as http://control-plane:8001
	token   string // proves that we are the gateway
	client  *http.Client
}

// NewControlPlane prepares the connection. Nothing is sent yet.
func NewControlPlane(address, token string, client *http.Client) *ControlPlane {
	return &ControlPlane{address: address, token: token, client: client}
}

// FetchSettings is part of the interface Source.
func (controlPlane *ControlPlane) FetchSettings(ctx context.Context, knownVersion string) (*Document, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, controlPlane.address+"/internal/settings", nil)
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+controlPlane.token)
	if knownVersion != "" {
		// HTTP's own way to say "only if it is newer than this". The answer is then 304, without a body.
		request.Header.Set("If-None-Match", `"`+knownVersion+`"`)
	}

	response, err := controlPlane.client.Do(request)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case http.StatusNotModified:
		return nil, nil
	case http.StatusOK:
	default:
		return nil, fmt.Errorf("the control plane answered with status %d", response.StatusCode)
	}

	text, err := io.ReadAll(io.LimitReader(response.Body, largestSettings))
	if err != nil {
		return nil, err
	}
	document, err := ReadDocument(text)
	if err != nil {
		return nil, err
	}
	return &document, nil
}

// SignIn is how a person has signed in at a tool server. Sealed is empty if they have not.
type SignIn struct {
	Sealed string     `json:"sealed"`
	EndsAt *time.Time `json:"ends_at"`
}

const largestAnswer = 256 << 10 // 256 KB. Some tokens are very long

// FindSignIn asks for one that is good for the next minute at least. The control plane has it renewed if it must be.
func (controlPlane *ControlPlane) FindSignIn(ctx context.Context, serverID, personID string) (SignIn, error) {
	question := map[string]string{"server_id": serverID, "person_id": personID}
	return ask[SignIn](ctx, controlPlane, "/internal/tool-sign-in", question)
}

// WaitingCall is a call of a tool that needs a person.
type WaitingCall struct {
	TeamID      string  `json:"team_id"`
	Fingerprint string  `json:"fingerprint"` // of the caller, the tool and the exact values
	ToolID      string  `json:"tool_id"`
	Tool        string  `json:"tool"`
	Effect      string  `json:"effect"`
	Arguments   string  `json:"arguments"` // as JSON, without personal data
	Why         string  `json:"why"`       // the name of the rule. Empty: the tool is marked so
	PersonID    *string `json:"person_id"` // who asked. nil: an application
	Application string  `json:"application"`
	RequestID   string  `json:"request_id"`
}

// Decision is what a person said about a WaitingCall.
type Decision struct {
	ID     string `json:"id"`     // of the waiting call
	Status string `json:"status"` // "approved": it may go now, once. Or "waiting" or "refused"
	Reason string `json:"reason"` // of who refused it
}

// AskAboutCall takes an approval if there is one. If nobody has decided yet, the call waits from now on.
func (controlPlane *ControlPlane) AskAboutCall(ctx context.Context, call WaitingCall) (Decision, error) {
	return ask[Decision](ctx, controlPlane, "/internal/tool-calls", call)
}

// ask sends a question as JSON and reads the answer.
func ask[Answer any](ctx context.Context, controlPlane *ControlPlane, path string, question any) (answer Answer, err error) {
	body, err := json.Marshal(question)
	if err != nil {
		return answer, err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, controlPlane.address+path, bytes.NewReader(body))
	if err != nil {
		return answer, err
	}
	request.Header.Set("Authorization", "Bearer "+controlPlane.token)
	request.Header.Set("Content-Type", "application/json")
	response, err := controlPlane.client.Do(request)
	if err != nil {
		return answer, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return answer, fmt.Errorf("the control plane answered with status %d", response.StatusCode)
	}
	if json.UnmarshalRead(io.LimitReader(response.Body, largestAnswer), &answer) != nil {
		return answer, errors.New("the answer of the control plane cannot be read")
	}
	return answer, nil
}
