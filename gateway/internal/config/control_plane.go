package config

import (
	"context"
	"fmt"
	"io"
	"net/http"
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
