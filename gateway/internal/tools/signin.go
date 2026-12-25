package tools

import (
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"slices"
	"strings"
	"time"

	"github.com/modelcontextprotocol/go-sdk/oauthex"
	"golang.org/x/oauth2"

	"tomato-ai-platform/gateway/internal/sealed"
)

// This file lets a person sign in at a tool server with their own account there (OAuth, docs/decisions/0055). It has three steps:
//
//	begin   finds out where people sign in, and makes the address to send this person to
//	finish  exchanges the code that they come back with for tokens
//	renew   gets a fresh token, because they end after an hour or so
//
// We keep nothing in between. The control plane keeps what each step needs for the next one, sealed, so it cannot read it.

// What a sealed text is for. It is sealed together with that and with the address of the server, so it opens nowhere else.
const (
	forClient = "sign-in client " // our own name and password there, typed in by the team
	forBegun  = "sign-in begun "
	forSignIn = "sign-in "
)

var (
	errNoSignIn      = errors.New("the server does not say where people sign in")
	errNoClient      = errors.New("the server does not let programs introduce themselves")
	errOtherIssuer   = errors.New("the answer came from another place than where the person was sent")
	errStrangeSignIn = errors.New("the address for signing in is no web address")
)

// client is who we are at the place where people sign in.
type client struct {
	ID       string           `json:"id"`
	Secret   string           `json:"secret"` // empty: it needs none
	Style    oauth2.AuthStyle `json:"style"`  // where the secret has to stand in a request
	TokenURL string           `json:"token_url"`
}

// begunSignIn is what we have to know again when the person comes back.
type begunSignIn struct {
	Client      client   `json:"client"`
	Issuer      string   `json:"issuer"`
	SaysIssuer  bool     `json:"says_issuer"` // it promises to say who it is when the person comes back
	Resource    string   `json:"resource"`
	Verifier    string   `json:"verifier"` // proves that whoever exchanges the code also began (PKCE)
	ReturnTo    string   `json:"return_to"`
	Permissions []string `json:"permissions"`
}

// signIn is what a person got.
type signIn struct {
	Client  client `json:"client"`
	Access  string `json:"access"`
	Refresh string `json:"refresh"` // empty: they have to sign in again when it is over
}

// SignIns does the three steps.
type SignIns struct {
	client      *http.Client // connects only where we may go. It never follows a redirect
	box         *sealed.Box
	allowsPlain bool // also without https. Only for development
}

// beginning is what the control plane knows when somebody presses "Sign in".
type beginning struct {
	URL            string  `json:"url"` // of the tool server
	ReturnTo       string  `json:"return_to"`
	State          string  `json:"state"`           // comes back unchanged, so that the control plane finds the person again
	ClientSealed   *string `json:"client_sealed"`   // nil: we introduce ourselves
	ClientDocument string  `json:"client_document"` // a public page that describes us. Empty: there is none
}

func (signIns *SignIns) begin(ctx context.Context, wish beginning) (address, begun string, err error) {
	resource, permissions, err := signIns.findResource(ctx, wish.URL)
	if err != nil {
		return "", "", err
	}
	place, err := signIns.findPlace(ctx, resource.Places[0])
	if err != nil {
		return "", "", err
	}
	us, err := signIns.introduceOurselves(ctx, wish, place)
	if err != nil {
		return "", "", err
	}
	if slices.Contains(place.Permissions, "offline_access") && !slices.Contains(permissions, "offline_access") {
		permissions = append(permissions, "offline_access") // otherwise some give no way to renew a token
	}
	note := begunSignIn{
		Client: us, Issuer: place.Issuer, SaysIssuer: place.SaysIssuer, Resource: resource.Resource,
		Verifier: oauth2.GenerateVerifier(), ReturnTo: wish.ReturnTo, Permissions: permissions,
	}
	config := note.config()
	config.Endpoint.AuthURL = place.Door
	address = config.AuthCodeURL(wish.State, oauth2.S256ChallengeOption(note.Verifier), oauth2.SetAuthURLParam("resource", note.Resource))
	begun, err = signIns.seal(note, forBegun+wish.URL)
	return address, begun, err
}

// findResource asks the server without any key. Its refusal says where people sign in, and what they have to allow.
func (signIns *SignIns) findResource(ctx context.Context, address string) (*aboutResource, []string, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, address, strings.NewReader(`{"jsonrpc":"2.0","id":1,"method":"ping"}`))
	if err != nil {
		return nil, nil, err
	}
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Accept", "application/json, text/event-stream")
	response, err := signIns.client.Do(request)
	if err != nil {
		return nil, nil, err
	}
	_ = response.Body.Close()
	challenges, err := oauthex.ParseWWWAuthenticate(response.Header.Values("WWW-Authenticate"))
	if err != nil {
		challenges = nil // it said something unreadable. The usual addresses are left
	}
	told, permissions := "", []string(nil)
	for _, challenge := range challenges {
		if challenge.Scheme == "bearer" {
			told, permissions = challenge.Params["resource_metadata"], strings.Fields(challenge.Params["scope"])
		}
	}
	for _, page := range pagesAboutResource(told, address) {
		var found aboutResource
		err := signIns.ask(ctx, http.MethodGet, page.address, nil, &found)
		if err != nil || strings.TrimRight(found.Resource, "/") != strings.TrimRight(page.resource, "/") || len(found.Places) == 0 { // a page about another server helps nobody
			continue
		}
		if len(permissions) == 0 {
			permissions = found.Permissions
		}
		return &found, permissions, nil
	}
	// Older servers are themselves the place where people sign in.
	root, _ := splitAddress(address)
	return &aboutResource{Resource: address, Places: []string{root}}, permissions, nil
}

// findPlace reads how signing in works at one place.
func (signIns *SignIns) findPlace(ctx context.Context, issuer string) (*aboutPlace, error) {
	root, path := splitAddress(issuer)
	pages := []string{root + "/.well-known/oauth-authorization-server" + path, root + "/.well-known/openid-configuration" + path}
	if path != "" {
		pages = append(pages, root+path+"/.well-known/openid-configuration")
	}
	for _, page := range pages {
		var found aboutPlace
		if signIns.ask(ctx, http.MethodGet, page, nil, &found) != nil {
			continue
		}
		isRight := strings.TrimRight(found.Issuer, "/") == strings.TrimRight(issuer, "/") // otherwise one place could speak for another
		if !isRight || !slices.Contains(found.Proofs, "S256") {
			return nil, errNoSignIn
		}
		// A browser goes to the first one, so it must not be something like "javascript:".
		if !signIns.isSafe(found.Door) || !signIns.isSafe(found.TokenURL) {
			return nil, errStrangeSignIn
		}
		return &found, nil
	}
	return nil, errNoSignIn
}

type page struct{ address, resource string }

// pagesAboutResource are where a server can describe itself, in the order that the protocol wants.
func pagesAboutResource(told, address string) []page {
	const usual = "/.well-known/oauth-protected-resource"
	root, path := splitAddress(address)
	pages := []page{{root + usual + path, address}, {root + usual, root}}
	if told != "" {
		pages = slices.Insert(pages, 0, page{told, address})
	}
	return pages
}

// splitAddress makes "https://a.example/mcp" to "https://a.example" and "/mcp".
func splitAddress(address string) (root, path string) {
	parts, err := url.Parse(address)
	if err != nil {
		return address, ""
	}
	return parts.Scheme + "://" + parts.Host, strings.TrimRight(parts.Path, "/")
}

// introduceOurselves finds out who we are there: what the team typed in, or a page about us, or a new name that we ask for.
func (signIns *SignIns) introduceOurselves(ctx context.Context, wish beginning, place *aboutPlace) (client, error) {
	if wish.ClientSealed != nil {
		var typed client
		if err := signIns.open(*wish.ClientSealed, forClient+wish.URL, &typed); err != nil {
			return client{}, err
		}
		typed.TokenURL, typed.Style = place.TokenURL, oauth2.AuthStyleInHeader
		if typed.Secret == "" || slices.Contains(place.SecretMethods, "client_secret_post") {
			typed.Style = oauth2.AuthStyleInParams
		}
		return typed, nil
	}
	if wish.ClientDocument != "" && place.ReadsOurPage {
		return client{ID: wish.ClientDocument, Style: oauth2.AuthStyleInParams, TokenURL: place.TokenURL}, nil
	}
	if place.RegisterURL == "" {
		return client{}, errNoClient
	}
	var given newName
	err := signIns.ask(ctx, http.MethodPost, place.RegisterURL, map[string]any{
		"client_name": "Tomato AI gateway", "redirect_uris": []string{wish.ReturnTo}, "token_endpoint_auth_method": "none",
		"grant_types": []string{"authorization_code", "refresh_token"}, "response_types": []string{"code"},
	}, &given)
	if err != nil {
		return client{}, err
	}
	if given.ID == "" {
		return client{}, errNoClient
	}
	us := client{ID: given.ID, Secret: given.Secret, Style: oauth2.AuthStyleInParams, TokenURL: place.TokenURL}
	if given.Secret != "" && given.SecretMethod != "client_secret_post" {
		us.Style = oauth2.AuthStyleInHeader // what counts if it says nothing
	}
	return us, nil
}

type returning struct {
	URL    string `json:"url"`
	Begun  string `json:"begun"`
	Code   string `json:"code"`
	Issuer string `json:"issuer"` // who says that it is answering. Empty: it did not say
}

func (signIns *SignIns) finish(ctx context.Context, back returning) (string, *time.Time, error) {
	var note begunSignIn
	if err := signIns.open(back.Begun, forBegun+back.URL, &note); err != nil {
		return "", nil, err
	}
	// Another place could otherwise send its own code along, and get what the right one gives for it (RFC 9207).
	if (note.SaysIssuer || back.Issuer != "") && back.Issuer != note.Issuer {
		return "", nil, errOtherIssuer
	}
	token, err := note.config().Exchange(signIns.with(ctx), back.Code, oauth2.VerifierOption(note.Verifier), oauth2.SetAuthURLParam("resource", note.Resource))
	if err != nil {
		return "", nil, withoutAnswer(err)
	}
	return signIns.sealToken(back.URL, note.Client, token)
}

// renew returns errOver if the server does not accept it any more.
func (signIns *SignIns) renew(ctx context.Context, address, sealedSignIn string) (string, *time.Time, error) {
	var old signIn
	if err := signIns.open(sealedSignIn, forSignIn+address, &old); err != nil || old.Refresh == "" {
		return "", nil, errOver
	}
	config := (&begunSignIn{Client: old.Client}).config()
	token, err := config.TokenSource(signIns.with(ctx), &oauth2.Token{RefreshToken: old.Refresh}).Token()
	if refusal, isRefusal := errors.AsType[*oauth2.RetrieveError](err); isRefusal && refusal.Response.StatusCode < http.StatusInternalServerError {
		return "", nil, errOver
	}
	if err != nil {
		return "", nil, withoutAnswer(err)
	}
	return signIns.sealToken(address, old.Client, token)
}

var errOver = errors.New("the person has to sign in again")

func (signIns *SignIns) sealToken(address string, us client, token *oauth2.Token) (string, *time.Time, error) {
	text, err := signIns.seal(signIn{Client: us, Access: token.AccessToken, Refresh: token.RefreshToken}, forSignIn+address)
	if token.Expiry.IsZero() { // it did not say when
		return text, nil, err
	}
	return text, &token.Expiry, err
}

// OpenToken returns what a call has to carry.
func (signIns *SignIns) OpenToken(address, sealedSignIn string) (string, error) {
	var found signIn
	err := signIns.open(sealedSignIn, forSignIn+address, &found)
	return found.Access, err
}

func (begun *begunSignIn) config() *oauth2.Config {
	return &oauth2.Config{
		ClientID: begun.Client.ID, ClientSecret: begun.Client.Secret, RedirectURL: begun.ReturnTo, Scopes: begun.Permissions,
		Endpoint: oauth2.Endpoint{TokenURL: begun.Client.TokenURL, AuthStyle: begun.Client.Style},
	}
}

// with tells the library which client to use. That is its way of doing it.
func (signIns *SignIns) with(ctx context.Context) context.Context {
	return context.WithValue(ctx, oauth2.HTTPClient, signIns.client)
}

// withoutAnswer: the library repeats the whole answer in its error, and a token could be in there.
func withoutAnswer(err error) error {
	if refusal, isRefusal := errors.AsType[*oauth2.RetrieveError](err); isRefusal {
		return fmt.Errorf("it refused to give a token: status %d, %q", refusal.Response.StatusCode, refusal.ErrorCode)
	}
	return errors.New("no token came back")
}

func (signIns *SignIns) seal(value any, purpose string) (string, error) {
	text, err := json.Marshal(value)
	if err != nil {
		return "", err
	}
	return signIns.box.SealCredential(string(text), purpose), nil
}

func (signIns *SignIns) open(text, purpose string, into any) error {
	content, err := signIns.box.OpenCredential(text, purpose)
	if err != nil {
		return err
	}
	if json.Unmarshal([]byte(content), into) != nil {
		return sealed.ErrNotOurs // the error itself could repeat a token
	}
	return nil
}
