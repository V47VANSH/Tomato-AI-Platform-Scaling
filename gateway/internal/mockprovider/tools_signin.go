package mockprovider

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"html"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/modelcontextprotocol/go-sdk/auth"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// This file is a pretend server where everybody signs in themselves (OAuth). Its address is /mcp-with-sign-in. There are no
// passwords: whoever signs in types a name, and the tool who_am_i says it. Codes and tokens are not secret at all, they only
// contain what the next step has to check.

const (
	signInServer = "/mcp-with-sign-in"
	tokenLives   = time.Hour
)

func addSignIn(addresses *http.ServeMux) {
	addresses.Handle(signInServer, toolsForPersons())
	addresses.HandleFunc("GET /.well-known/oauth-protected-resource"+signInServer, func(response http.ResponseWriter, request *http.Request) {
		us := "http://" + request.Host
		sendJSON(response, http.StatusOK, map[string]any{"resource": us + signInServer, "authorization_servers": []string{us}, "scopes_supported": []string{"orders"}})
	})
	addresses.HandleFunc("GET /.well-known/oauth-authorization-server", func(response http.ResponseWriter, request *http.Request) {
		us := "http://" + request.Host
		sendJSON(response, http.StatusOK, map[string]any{
			"issuer": us, "token_endpoint": us + "/sign-in/token", "registration_endpoint": us + "/sign-in/register",
			"authorization_endpoint":           strings.Replace(us, "mock-provider", "localhost", 1) + "/sign-in", // a browser is outside of Docker
			"code_challenge_methods_supported": []string{"S256"}, "response_types_supported": []string{"code"},
			"authorization_response_iss_parameter_supported": true,
		})
	})
	addresses.HandleFunc("POST /sign-in/register", func(response http.ResponseWriter, _ *http.Request) {
		sendJSON(response, http.StatusCreated, map[string]any{"client_id": "pretend-client", "redirect_uris": []string{}, "token_endpoint_auth_method": "none"})
	})
	addresses.HandleFunc("GET /sign-in", askForName)
	addresses.HandleFunc("POST /sign-in", sendBack)
	addresses.HandleFunc("POST /sign-in/token", giveToken)
}

// askForName shows a page with one field. What came in the address goes on with it.
func askForName(response http.ResponseWriter, request *http.Request) {
	response.Header().Set("Content-Type", "text/html; charset=utf-8")
	_, _ = fmt.Fprint(response, `<title>Pretend shop</title><h1>Sign in at the pretend shop</h1><form method="post">`)
	for _, name := range []string{"redirect_uri", "state", "code_challenge"} {
		_, _ = fmt.Fprintf(response, `<input type="hidden" name="%s" value="%s">`, name, html.EscapeString(request.URL.Query().Get(name)))
	}
	_, _ = fmt.Fprint(response, `<label>Your name <input name="name" required></label> <button>Sign in</button></form>`)
}

func sendBack(response http.ResponseWriter, request *http.Request) {
	code := url.Values{"name": {request.PostFormValue("name")}, "challenge": {request.PostFormValue("code_challenge")}}
	issuer := "http://" + strings.Replace(request.Host, "localhost", "mock-provider", 1)
	answer := url.Values{"state": {request.PostFormValue("state")}, "code": {code.Encode()}, "iss": {issuer}}
	http.Redirect(response, request, request.PostFormValue("redirect_uri")+"?"+answer.Encode(), http.StatusSeeOther)
}

func giveToken(response http.ResponseWriter, request *http.Request) {
	name, isOld := strings.CutPrefix(request.PostFormValue("refresh_token"), "again-")
	if !isOld {
		code, _ := url.ParseQuery(request.PostFormValue("code"))
		digest := sha256.Sum256([]byte(request.PostFormValue("code_verifier")))
		if code.Get("challenge") != base64.RawURLEncoding.EncodeToString(digest[:]) {
			sendJSON(response, http.StatusBadRequest, map[string]string{"error": "invalid_grant"})
			return
		}
		name = code.Get("name")
	}
	sendJSON(response, http.StatusOK, map[string]any{
		"access_token": "person-" + name, "token_type": "Bearer", "refresh_token": "again-" + name, "expires_in": int(tokenLives.Seconds()),
	})
}

func toolsForPersons() http.Handler {
	server := mcp.NewServer(&mcp.Implementation{Name: "pretend-shop-with-sign-in", Version: "1"}, nil)
	mcp.AddTool(server, &mcp.Tool{Name: "who_am_i", Description: "Says who has signed in.", Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true}},
		func(_ context.Context, request *mcp.CallToolRequest, _ struct{}) (*mcp.CallToolResult, any, error) {
			return say("You are " + request.Extra.TokenInfo.UserID + "."), nil, nil
		})
	handler := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, &mcp.StreamableHTTPOptions{
		Stateless: true, JSONResponse: true, DisableLocalhostProtection: true,
	})
	check := func(_ context.Context, token string, _ *http.Request) (*auth.TokenInfo, error) {
		name, isPerson := strings.CutPrefix(token, "person-")
		if !isPerson {
			return nil, auth.ErrInvalidToken
		}
		return &auth.TokenInfo{UserID: name, Expiration: time.Now().Add(tokenLives)}, nil
	}
	return http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		page := "http://" + request.Host + "/.well-known/oauth-protected-resource" + signInServer
		auth.RequireBearerToken(check, &auth.RequireBearerTokenOptions{ResourceMetadataURL: page})(handler).ServeHTTP(response, request)
	})
}
