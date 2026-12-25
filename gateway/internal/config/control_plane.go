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

const largestSignIn = 256 << 10 // 256 KB. Some tokens are very long

// FindSignIn asks for one that is good for the next minute at least. The control plane has it renewed if it must be.
func (controlPlane *ControlPlane) FindSignIn(ctx context.Context, serverID, personID string) (SignIn, error) {
	question, err := json.Marshal(map[string]string{"server_id": serverID, "person_id": personID})
	if err != nil {
		return SignIn{}, err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, controlPlane.address+"/internal/tool-sign-in", bytes.NewReader(question))
	if err != nil {
		return SignIn{}, err
	}
	request.Header.Set("Authorization", "Bearer "+controlPlane.token)
	request.Header.Set("Content-Type", "application/json")
	response, err := controlPlane.client.Do(request)
	if err != nil {
		return SignIn{}, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return SignIn{}, fmt.Errorf("the control plane answered with status %d", response.StatusCode)
	}
	var found SignIn
	if json.UnmarshalRead(io.LimitReader(response.Body, largestSignIn), &found) != nil {
		return SignIn{}, errors.New("the answer of the control plane cannot be read")
	}
	return found, nil
}
