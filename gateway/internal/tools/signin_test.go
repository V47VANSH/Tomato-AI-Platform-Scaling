package tools

import (
	"context"
	"encoding/base64"
	"io"
	"maps"
	"net/http"
	"net/http/httptest"
	"net/url"
	"slices"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/mockprovider"
	"tomato-ai-platform/gateway/internal/sealed"
)

const returnTo = "https://console.example/tools/signed-in"

func newSignIns(t *testing.T) (signIns *SignIns, shop string) {
	t.Helper()
	box, err := sealed.NewBox(base64.StdEncoding.EncodeToString([]byte("0123456789abcdef0123456789abcdef")))
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(mockprovider.NewServer(mockprovider.Settings{}))
	t.Cleanup(server.Close)
	noRedirects := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	return &SignIns{client: noRedirects, box: box, allowsPlain: true}, server.URL + "/mcp-with-sign-in"
}

// signInAs does what a browser and a person do between the two steps, and returns what comes back in the address.
func signInAs(t *testing.T, address, name string) url.Values {
	t.Helper()
	asked, err := url.Parse(address)
	if err != nil {
		t.Fatal(err)
	}
	form := asked.Query()
	form.Set("name", name)
	noRedirects := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	response, err := noRedirects.PostForm(address, form)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	back := response.Header.Get("Location")
	if !strings.HasPrefix(back, returnTo+"?") {
		text, _ := io.ReadAll(response.Body)
		t.Fatalf("sent back to %q: %s", back, text)
	}
	values, _ := url.ParseQuery(strings.TrimPrefix(back, returnTo+"?"))
	return values
}

func TestAPersonSignsIn(t *testing.T) {
	signIns, shop := newSignIns(t)
	address, begun, err := signIns.begin(t.Context(), beginning{URL: shop, ReturnTo: returnTo, State: "state-1"})
	if err != nil {
		t.Fatal(err)
	}
	back := signInAs(t, address, "Asha")
	if back.Get("state") != "state-1" {
		t.Errorf("the state is %q", back.Get("state"))
	}
	right := returning{URL: shop, Begun: begun, Code: back.Get("code"), Issuer: back.Get("iss")}

	for name, wrong := range map[string]returning{
		"another place answers":    {URL: shop, Begun: begun, Code: right.Code, Issuer: "https://evil.example"},
		"nobody says who answers":  {URL: shop, Begun: begun, Code: right.Code},
		"it was for another place": {URL: shop + "/other", Begun: begun, Code: right.Code, Issuer: right.Issuer},
		"another code":             {URL: shop, Begun: begun, Code: "name=Asha&challenge=other", Issuer: right.Issuer},
	} {
		if _, _, err := signIns.finish(t.Context(), wrong); err == nil {
			t.Errorf("%s: it was accepted", name)
		}
	}

	first, endsAt, err := signIns.finish(t.Context(), right)
	if err != nil {
		t.Fatal(err)
	}
	if endsAt == nil || time.Until(*endsAt) < 50*time.Minute {
		t.Errorf("it ends at %v", endsAt)
	}
	if token, err := signIns.OpenToken(shop, first); err != nil || token != "person-Asha" {
		t.Errorf("the token is %q, %v", token, err)
	}
	second, _, err := signIns.renew(t.Context(), shop, first)
	if err != nil {
		t.Fatal(err)
	}
	if token, _ := signIns.OpenToken(shop, second); token != "person-Asha" {
		t.Errorf("the renewed token is %q", token)
	}
	if _, _, err := signIns.renew(t.Context(), shop+"/other", first); err != errOver {
		t.Errorf("at another address: %v", err)
	}
}

// A place for signing in is a stranger, and what it says goes to a browser.
func TestAStrangePlaceForSigningInIsRefused(t *testing.T) {
	signIns, _ := newSignIns(t)
	for name, change := range map[string]map[string]any{
		"it runs a script":        {"authorization_endpoint": "javascript:alert(1)"},
		"it speaks for another":   {"issuer": "https://other.example"},
		"no proof who began":      {"code_challenge_methods_supported": []string{"plain"}},
		"no address for the code": {"token_endpoint": ""},
	} {
		var place *httptest.Server
		place = httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
			page := map[string]any{
				"issuer": place.URL, "authorization_endpoint": place.URL + "/door", "token_endpoint": place.URL + "/token",
				"registration_endpoint": place.URL + "/register", "code_challenge_methods_supported": []string{"S256"}, "client_id": "we",
			}
			maps.Copy(page, change)
			sendJSON(response, http.StatusOK, page)
		}))
		if address, _, err := signIns.begin(t.Context(), beginning{URL: place.URL + "/mcp", ReturnTo: returnTo, State: "s"}); err == nil {
			t.Errorf("%s: we would send people to %s", name, address)
		}
		place.Close()
	}
}

type pretendKeeper map[string]config.SignIn

func (keeper pretendKeeper) FindSignIn(_ context.Context, _, personID string) (config.SignIn, error) {
	return keeper[personID], nil
}

// Two people never get each other's token, and an application gets none.
func TestEveryoneUsesTheirOwnToken(t *testing.T) {
	signIns, shop := newSignIns(t)
	seal := func(token string) string {
		text, err := signIns.seal(signIn{Access: token}, forSignIn+shop)
		if err != nil {
			t.Fatal(err)
		}
		return text
	}
	soon := time.Now().Add(30 * time.Second)
	keeper := pretendKeeper{"asha": {Sealed: seal("a")}, "ravi": {Sealed: seal("r"), EndsAt: &soon}}
	tokens := &tokens{keeper: keeper, signIns: signIns, known: map[whose]knownToken{}}
	server := &config.ToolServer{ID: "s1", Name: "shop", Address: shop, IsPersonal: true}
	asks := func(kind, who string) (string, error) {
		return tokens.find(t.Context(), server, &config.Key{OwnerKind: kind, ActorID: who})
	}
	for range 2 { // the second time from memory
		for who, want := range map[string]string{"asha": "a", "ravi": "r"} {
			if got, err := asks(config.OwnedByPerson, who); err != nil || got != want {
				t.Errorf("%s gets %q, %v", who, got, err)
			}
		}
	}
	for _, refused := range [][2]string{{config.OwnedByPerson, "mina"}, {config.OwnedByApplication, "asha"}} {
		_, err := asks(refused[0], refused[1])
		if problem, isOurs := err.(*chat.Error); !isOurs || problem.Status != http.StatusForbidden {
			t.Errorf("%v: %v", refused, err)
		}
	}
	agent := &config.Key{OwnerKind: config.OwnedByAgent, ActorID: "helper"}
	if _, err := tokens.find(t.Context(), server, agent); err == nil {
		t.Error("an agent that works for nobody has an account")
	}
	forAsha := agent.WorkingFor(&config.Key{OwnerKind: config.OwnedByPerson, ActorID: "asha"})
	if got, err := tokens.find(t.Context(), server, forAsha); err != nil || got != "a" {
		t.Errorf("an agent that works for Asha gets %q, %v", got, err)
	}
	// Signed out: after half a minute at most, and at once for a token that is about to end.
	clear(keeper)
	if _, err := asks(config.OwnedByPerson, "ravi"); err == nil {
		t.Error("a token that ends soon was used again")
	}
	if _, isKnown := tokens.recall(whose{"s1", "asha"}, time.Now().Add(trustToken)); isKnown {
		t.Error("a token was trusted for too long")
	}
}

// A person can take their permission back at the server at any time. We learn it from the next call.
func TestATokenThatTheServerRefusesIsForgotten(t *testing.T) {
	signIns, shop := newSignIns(t)
	sealed, err := signIns.seal(signIn{Access: "a"}, forSignIn+shop)
	if err != nil {
		t.Fatal(err)
	}
	keeper := pretendKeeper{"asha": {Sealed: sealed}}
	server := &Server{tokens: &tokens{keeper: keeper, signIns: signIns, known: map[whose]knownToken{}}}
	tool := &config.Tool{Server: &config.ToolServer{ID: "s1", Name: "shop", Address: shop, IsPersonal: true}}
	asha := &config.Key{OwnerKind: config.OwnedByPerson, ActorID: "asha"}
	var used []string
	call := func(answer error) error {
		return server.callAs(t.Context(), asha, tool, func(secrets config.Secrets) error {
			used = append(used, secrets.Key)
			return answer
		})
	}
	if err := call(nil); err != nil {
		t.Fatal(err)
	}
	delete(keeper, "asha") // only our memory still knows it
	if err := call(errKeyRefused); err == nil || !strings.Contains(err.Error(), "not signed in") {
		t.Errorf("they were told %v", err)
	}
	if err := call(nil); err == nil || !slices.Equal(used, []string{"a", "a"}) {
		t.Errorf("a refused token was used again: %v after %q", err, used)
	}
}
