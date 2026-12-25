package tools

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"fmt"
	"io"
	"net/http"
	"net/url"
)

// This file has the pages that places for signing in must have (RFC 9728, 8414 and 7591), with what we use of them.

// aboutResource is what a tool server says about itself.
type aboutResource struct {
	Resource    string   `json:"resource"`
	Places      []string `json:"authorization_servers"` // where people sign in
	Permissions []string `json:"scopes_supported"`
}

// aboutPlace is what the place where people sign in says about itself.
type aboutPlace struct {
	Issuer        string   `json:"issuer"`
	Door          string   `json:"authorization_endpoint"` // for the browser
	TokenURL      string   `json:"token_endpoint"`
	RegisterURL   string   `json:"registration_endpoint"`
	Permissions   []string `json:"scopes_supported"`
	Proofs        []string `json:"code_challenge_methods_supported"`
	SecretMethods []string `json:"token_endpoint_auth_methods_supported"`
	ReadsOurPage  bool     `json:"client_id_metadata_document_supported"`
	SaysIssuer    bool     `json:"authorization_response_iss_parameter_supported"`
}

// newName is what we get when we introduce ourselves.
type newName struct {
	ID           string `json:"client_id"`
	Secret       string `json:"client_secret"`
	SecretMethod string `json:"token_endpoint_auth_method"`
}

const largestPage = 1 << 20 // 1 MB

// ask reads one of these pages. question: nil if there is nothing to send.
func (signIns *SignIns) ask(ctx context.Context, method, address string, question, into any) error {
	if !signIns.isSafe(address) {
		return errStrangeSignIn
	}
	var body bytes.Buffer
	if question != nil {
		if err := json.MarshalWrite(&body, question); err != nil {
			return err
		}
	}
	request, err := http.NewRequestWithContext(ctx, method, address, &body)
	if err != nil {
		return err
	}
	request.Header.Set("Accept", "application/json")
	if question != nil {
		request.Header.Set("Content-Type", "application/json")
	}
	response, err := signIns.client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK && response.StatusCode != http.StatusCreated {
		return fmt.Errorf("%s answered with status %d", request.URL.Host, response.StatusCode)
	}
	return json.UnmarshalRead(io.LimitReader(response.Body, largestPage), into)
}

// isSafe says whether we, or a browser, may go there. Passwords and tokens travel this way.
func (signIns *SignIns) isSafe(address string) bool {
	parts, err := url.Parse(address)
	return err == nil && parts.Host != "" && (parts.Scheme == "https" || (parts.Scheme == "http" && signIns.allowsPlain))
}
