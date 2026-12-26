package tools

import (
	"encoding/json/v2"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"slices"
	"strings"
	"testing"

	"golang.org/x/oauth2"

	"tomato-ai-platform/gateway/internal/config"
)

// pretendPlace is a tool server and the place where people sign in for it. A test changes what it says.
type pretendPlace struct {
	address   string
	challenge string                    // what the tool server says to a call without a key
	pages     map[string]map[string]any // by path
	tokens    func(form url.Values) (status int, answer string)
	asked     []string          // paths, in their order
	sent      map[string]string // what we sent to a page, with its type in front
}

func startPlace(t *testing.T) *pretendPlace {
	t.Helper()
	place := &pretendPlace{sent: map[string]string{}}
	server := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		place.asked = append(place.asked, request.URL.Path)
		switch page, isThere := place.pages[request.URL.Path]; {
		case request.URL.Path == "/mcp":
			response.Header().Set("WWW-Authenticate", place.challenge)
			response.WriteHeader(http.StatusUnauthorized)
		case request.URL.Path == "/token":
			_ = request.ParseForm()
			status, answer := place.tokens(request.PostForm)
			response.Header().Set("Content-Type", "application/json")
			response.WriteHeader(status)
			_, _ = response.Write([]byte(answer))
		case isThere:
			body, _ := io.ReadAll(request.Body)
			place.sent[request.URL.Path] = request.Header.Get("Content-Type") + " " + string(body)
			sendJSON(response, http.StatusOK, page)
		default:
			response.WriteHeader(http.StatusNotFound)
		}
	}))
	t.Cleanup(server.Close)
	place.address = server.URL
	place.pages = map[string]map[string]any{
		"/.well-known/oauth-protected-resource/mcp": {
			"resource": server.URL + "/mcp", "authorization_servers": []string{server.URL}, "scopes_supported": []string{"orders"},
		},
		"/.well-known/oauth-authorization-server": {
			"issuer": server.URL, "authorization_endpoint": server.URL + "/door", "token_endpoint": server.URL + "/token",
			"registration_endpoint": server.URL + "/register", "code_challenge_methods_supported": []string{"S256"},
		},
		"/register": {"client_id": "a new name"},
	}
	return place
}

// begin returns what the browser is sent to.
func (place *pretendPlace) begin(t *testing.T, wish beginning) (url.Values, string, error) {
	t.Helper()
	signIns, _ := newSignIns(t)
	wish.URL, wish.ReturnTo, wish.State = place.address+"/mcp", returnTo, "state"
	address, begun, err := signIns.begin(t.Context(), wish)
	parts, _ := url.Parse(address)
	return parts.Query(), begun, err
}

func TestWhereABrowserMayGo(t *testing.T) {
	for address, expected := range map[string]struct{ always, inDevelopment bool }{
		"https://shop.example/door": {true, true},
		"http://shop.example/door":  {false, true},
		"https:///door":             {false, false},
		"javascript:alert(1)":       {false, false},
		"javascript://shop.example": {false, false},
		"file:///etc/passwd":        {false, false},
		"/door":                     {false, false},
		"":                          {false, false},
		"https://a b/":              {false, false},
	} {
		if got := (&SignIns{}).isSafe(address); got != expected.always {
			t.Errorf("%q: got %t", address, got)
		}
		if got := (&SignIns{allowsPlain: true}).isSafe(address); got != expected.inDevelopment {
			t.Errorf("%q in development: got %t", address, got)
		}
	}
}

func TestWhatPeopleHaveToAllow(t *testing.T) {
	place := startPlace(t)
	about := place.pages["/.well-known/oauth-protected-resource/mcp"]
	door := place.pages["/.well-known/oauth-authorization-server"]
	ask := func() string {
		asked, _, err := place.begin(t, beginning{})
		if err != nil {
			t.Fatal(err)
		}
		if asked.Get("resource") != place.address+"/mcp" {
			t.Errorf("the token would be for %q", asked.Get("resource"))
		}
		return asked.Get("scope")
	}
	if got := ask(); got != "orders" {
		t.Errorf("got %q", got)
	}
	place.challenge = `Basic realm="a"`
	if got := ask(); got != "orders" {
		t.Errorf("that is not about tokens, and we ask for %q", got)
	}
	// The refusal itself says it more exactly, and where the page is.
	place.pages["/about-us"] = map[string]any{"resource": place.address + "/mcp", "authorization_servers": []string{place.address}}
	place.challenge = fmt.Sprintf(`Bearer resource_metadata="%s/about-us", scope="orders.read"`, place.address)
	place.asked = nil
	if got := ask(); got != "orders.read" || place.asked[1] != "/about-us" {
		t.Errorf("got %q after %v", got, place.asked)
	}
	// Some give a token that can be renewed only to those who ask for it.
	door["scopes_supported"] = []string{"orders", "offline_access"}
	if got := ask(); got != "orders.read offline_access" {
		t.Errorf("got %q", got)
	}
	about["scopes_supported"], place.challenge = []string{"offline_access"}, ""
	if got := ask(); got != "offline_access" {
		t.Errorf("got %q", got)
	}
}

func TestAPageAboutAnotherServerDoesNotCount(t *testing.T) {
	place := startPlace(t)
	place.pages["/.well-known/oauth-protected-resource/mcp"]["resource"] = "https://other.example/mcp"
	place.pages["/.well-known/oauth-protected-resource"] = map[string]any{"resource": place.address + "/", "authorization_servers": []string{}}
	if asked, _, err := place.begin(t, beginning{}); err != nil || asked.Get("scope") != "" {
		t.Errorf("got %q and %v", asked.Get("scope"), err)
	}
	if !slices.Contains(place.asked, "/.well-known/oauth-protected-resource") {
		t.Errorf("only asked %v", place.asked)
	}
}

func TestWhoWeAreAtAPlace(t *testing.T) {
	signIns, _ := newSignIns(t)
	place := startPlace(t)
	door := place.pages["/.well-known/oauth-authorization-server"]
	typed := func(secret string) *string {
		sealed, err := signIns.seal(client{ID: "typed in", Secret: secret}, forClient+place.address+"/mcp")
		if err != nil {
			t.Fatal(err)
		}
		return &sealed
	}
	const page = "https://console.example/about.json"
	for _, test := range []struct {
		name    string
		wish    beginning
		methods []string
		reads   bool
		given   map[string]any
		id      string
		style   oauth2.AuthStyle
	}{
		{"typed in, with a secret", beginning{ClientSealed: typed("s")}, nil, true, nil, "typed in", oauth2.AuthStyleInHeader},
		{"typed in, and it wants the secret in the form", beginning{ClientSealed: typed("s")}, []string{"client_secret_post"}, false, nil, "typed in", oauth2.AuthStyleInParams},
		{"typed in, without a secret", beginning{ClientSealed: typed("")}, []string{"client_secret_basic"}, false, nil, "typed in", oauth2.AuthStyleInParams},
		{"it reads our page", beginning{ClientDocument: page}, nil, true, nil, page, oauth2.AuthStyleInParams},
		{"it does not read our page", beginning{ClientDocument: page}, nil, false, map[string]any{"client_id": "new"}, "new", oauth2.AuthStyleInParams},
		{"we have no page", beginning{}, nil, true, map[string]any{"client_id": "new"}, "new", oauth2.AuthStyleInParams},
		{"it gives a secret", beginning{}, nil, false, map[string]any{"client_id": "new", "client_secret": "s"}, "new", oauth2.AuthStyleInHeader},
		{"it gives a secret for the form", beginning{}, nil, false, map[string]any{"client_id": "new", "client_secret": "s", "token_endpoint_auth_method": "client_secret_post"}, "new", oauth2.AuthStyleInParams},
	} {
		t.Run(test.name, func(t *testing.T) {
			door["token_endpoint_auth_methods_supported"], door["client_id_metadata_document_supported"] = test.methods, test.reads
			place.pages["/register"], place.asked = test.given, nil
			asked, begun, err := place.begin(t, test.wish)
			if err != nil {
				t.Fatal(err)
			}
			var note begunSignIn
			if err := signIns.open(begun, forBegun+place.address+"/mcp", &note); err != nil {
				t.Fatal(err)
			}
			if asked.Get("client_id") != test.id || note.Client.ID != test.id || note.Client.Style != test.style || note.Client.TokenURL != place.address+"/token" {
				t.Errorf("we are %q and %+v", asked.Get("client_id"), note.Client)
			}
			if slices.Contains(place.asked, "/register") != (test.given != nil) {
				t.Errorf("asked %v", place.asked)
			}
		})
	}

	place.pages["/register"] = map[string]any{"client_id": ""}
	if _, _, err := place.begin(t, beginning{}); err != errNoClient {
		t.Errorf("without a name: %v", err)
	}
	delete(door, "registration_endpoint")
	if _, _, err := place.begin(t, beginning{}); err != errNoClient {
		t.Errorf("nobody can introduce themselves: %v", err)
	}
}

func TestWhatWeTellAPlaceAboutUs(t *testing.T) {
	place := startPlace(t)
	if _, _, err := place.begin(t, beginning{}); err != nil {
		t.Fatal(err)
	}
	about := place.sent["/register"]
	if !strings.HasPrefix(about, "application/json {") || !strings.Contains(about, `"redirect_uris":["`+returnTo+`"]`) {
		t.Errorf("we introduce ourselves with %s", about)
	}
	if page := place.sent["/.well-known/oauth-authorization-server"]; page != " " {
		t.Errorf("we send %q, and only want to read", page)
	}
}

// Some companies have one address for all their customers, and each of these has a path of its own there.
func TestAPlaceWithAPath(t *testing.T) {
	place := startPlace(t)
	place.pages["/.well-known/oauth-protected-resource/mcp"]["authorization_servers"] = []string{place.address + "/tenant"}
	page := place.pages["/.well-known/oauth-authorization-server"]
	page["issuer"] = place.address + "/tenant"
	delete(place.pages, "/.well-known/oauth-authorization-server")
	if _, _, err := place.begin(t, beginning{}); err != errNoSignIn {
		t.Errorf("nobody says how: %v", err)
	}
	for _, path := range []string{
		"/.well-known/oauth-authorization-server/tenant", "/.well-known/openid-configuration/tenant", "/tenant/.well-known/openid-configuration",
	} {
		place.pages[path] = page
		if _, _, err := place.begin(t, beginning{}); err != nil {
			t.Errorf("%s: %v", path, err)
		}
		delete(place.pages, path)
	}
}

func TestTheAddressesForSigningIn(t *testing.T) {
	signIns, shop := newSignIns(t)
	server := httptest.NewServer(NewServer(Parts{
		Settings: config.NewStore(&world{}, nil), Token: "the-token", Client: signIns.client, AllowsPlain: true, Credentials: config.Credentials{Box: signIns.box},
	}).Handler())
	defer server.Close()
	ask := func(path, token, question string) (int, signInAnswer) {
		request, _ := http.NewRequestWithContext(t.Context(), http.MethodPost, server.URL+"/internal/"+path, strings.NewReader(question))
		request.Header.Set("Authorization", "Bearer "+token)
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		var answer signInAnswer
		_ = json.UnmarshalRead(response.Body, &answer)
		return response.StatusCode, answer
	}

	for _, path := range []string{"sign-in/begin", "sign-in/finish", "sign-in/renew", "look"} {
		if status, answer := ask(path, "wrong", `{"url": "`+shop+`"}`); status != http.StatusUnauthorized || answer != (signInAnswer{}) {
			t.Errorf("%s with a wrong token: %d %+v", path, status, answer)
		}
		if status, _ := ask(path, "the-token", `{`); status != http.StatusBadRequest {
			t.Errorf("%s with half a question: %d", path, status)
		}
	}
	status, begun := ask("sign-in/begin", "the-token", `{"url": "`+shop+`", "return_to": "`+returnTo+`", "state": "s"}`)
	if status != http.StatusOK || begun.Address == "" || begun.Sealed == "" || begun.Problem != "" {
		t.Errorf("to begin: %d %+v", status, begun)
	}
	if _, over := ask("sign-in/renew", "the-token", `{"url": "`+shop+`", "sealed": "nonsense"}`); !over.IsOver || over.Problem != explainSignIn(errOver) {
		t.Errorf("a sign-in that nobody can open: %+v", over)
	}
	if _, look := ask("look", "the-token", `{"url": "`+shop+`", "sign_in_sealed": "nonsense"}`); look.Problem != explainSignIn(errOver) {
		t.Errorf("to look with it: %+v", look)
	}
}

func TestWhenASignInIsOver(t *testing.T) {
	signIns, _ := newSignIns(t)
	place := startPlace(t)
	address := place.address + "/mcp"
	us := client{ID: "we", Style: oauth2.AuthStyleInParams, TokenURL: place.address + "/token"}
	keep := func(refresh string) string {
		sealed, err := signIns.seal(signIn{Client: us, Access: "old", Refresh: refresh}, forSignIn+address)
		if err != nil {
			t.Fatal(err)
		}
		return sealed
	}
	place.tokens = func(form url.Values) (int, string) {
		if form.Get("refresh_token") != "again" {
			t.Errorf("sent %v", form)
		}
		return http.StatusOK, `{"access_token": "new", "token_type": "Bearer"}`
	}
	renewed, endsAt, err := signIns.renew(t.Context(), address, keep("again"))
	if err != nil || endsAt != nil {
		t.Fatalf("got %v, ends at %v", err, endsAt)
	}
	var now signIn
	if err := signIns.open(renewed, forSignIn+address, &now); err != nil || now.Access != "new" || now.Refresh != "again" {
		t.Errorf("got %+v", now)
	}
	if _, _, err := signIns.renew(t.Context(), address, keep("")); err != errOver {
		t.Errorf("nothing to renew it with: %v", err)
	}
	// "No" is an answer. A server that is broken for a moment has not said "no", and the person stays signed in.
	for status, isOver := range map[int]bool{400: true, 401: true, 499: true, 500: false, 503: false} {
		place.tokens = func(url.Values) (int, string) {
			return status, `{"error": "invalid_grant", "error_description": "secret words"}`
		}
		_, _, err := signIns.renew(t.Context(), address, keep("again"))
		if err == nil || (err == errOver) != isOver || strings.Contains(err.Error(), "secret words") {
			t.Errorf("%d: got %v", status, err)
		}
	}
}

func TestAnOlderPlaceDoesNotSayWhoAnswers(t *testing.T) {
	signIns, _ := newSignIns(t)
	place := startPlace(t)
	place.tokens = func(form url.Values) (int, string) {
		answer, _ := json.Marshal(map[string]string{"access_token": "for " + form.Get("code"), "token_type": "Bearer"})
		return http.StatusOK, string(answer)
	}
	_, begun, err := place.begin(t, beginning{})
	if err != nil {
		t.Fatal(err)
	}
	address := place.address + "/mcp"
	for issuer, isGood := range map[string]bool{"": true, place.address: true, "https://evil.example": false} {
		_, _, err := signIns.finish(t.Context(), returning{URL: address, Begun: begun, Code: "asha", Issuer: issuer})
		if (err == nil) != isGood {
			t.Errorf("%q: got %v", issuer, err)
		}
	}
}
