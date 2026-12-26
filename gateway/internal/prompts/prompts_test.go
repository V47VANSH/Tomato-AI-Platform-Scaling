package prompts

import (
	"encoding/base64"
	"encoding/json/v2"
	"os"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/sealed"
)

// keyOf returns the first key of the example in contracts/. Its team has the prompt "support-refund-reply".
func keyOf(t *testing.T, change func(document *config.Document)) *config.Key {
	t.Helper()
	text, err := os.ReadFile("../../../contracts/settings.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	var document config.Document
	if err := json.Unmarshal(text, &document); err != nil {
		t.Fatal(err)
	}
	if change != nil {
		change(&document)
	}
	nobody := func(config.ProviderDocument, config.Secrets) providers.Provider { return nil }
	box, err := sealed.NewBox(base64.StdEncoding.EncodeToString([]byte(strings.Repeat("k", 32)))) // it sealed the example
	if err != nil {
		t.Fatal(err)
	}
	credentials := config.Credentials{Getenv: func(string) string { return "" }, Box: box}
	settings, err := config.Prepare(document, credentials, nobody)
	if err != nil {
		t.Fatal(err)
	}
	return settings.FindKey(document.Keys[0].Hash)
}

func use(t *testing.T, key *config.Key, body string) (chat.Request, string, *chat.Error) {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	version, problem := Use(&request, key, time.Now())
	return request, version, problem
}

func said(request chat.Request) string {
	var lines []string
	for _, message := range request.Messages {
		lines = append(lines, message.Role+": "+string(message.Content))
	}
	return strings.Join(lines, "\n")
}

func TestAPromptComesFirst(t *testing.T) {
	key := keyOf(t, nil)
	for name, testCase := range map[string]struct{ body, want, model string }{
		"no prompt": {`{"model":"auto","messages":[{"role":"user","content":"Hi {{customer}}"}]}`, `user: "Hi {{customer}}"`, "auto"},
		"production": {
			`{"model":"auto","messages":[{"role":"user","content":"Hi"}],"tomato":{"prompt":{"name":"support-refund-reply","variables":{"customer":"Asha \"A\""}}}}`,
			"system: \"You answer Asha \\\"A\\\" about a refund. Be friendly.\"\nuser: \"Hi\"", "auto",
		},
		"a label, and only the prompt": {
			`{"model":"auto","tomato":{"prompt":{"name":"support-refund-reply","label":"staging","variables":{"customer":"Asha","tone":"too much"}}}}`,
			`system: "Decide about the refund of Asha."`, "own-server",
		},
		"a version, and a value that looks like a variable": {
			`{"model":"fast","tomato":{"prompt":{"name":"support-refund-reply","label":"staging","version":1,"variables":{"customer":"{{tone}}"}}}}`,
			`system: "You answer {{tone}} about a refund. Be friendly."`, "fast",
		},
	} {
		request, _, problem := use(t, key, testCase.body)
		if problem != nil || said(request) != testCase.want || request.Model != testCase.model {
			t.Errorf("%s: %v\n%s\nfor %s", name, problem, said(request), request.Model)
		}
	}
}

func TestTheSettingsOfAPrompt(t *testing.T) {
	key := keyOf(t, nil)
	const prompt = `"tomato":{"prompt":{"name":"support-refund-reply","version":2,"variables":{"customer":"Asha"}}}}`
	request, version, _ := use(t, key, `{"model":"auto",`+prompt)
	if *request.Temperature != 0.2 || *request.MaxTokens != 200 || !request.NeedsJSONSchema() || !strings.Contains(string(request.ResponseFormat.Unknown), `"refund"`) {
		t.Errorf("got %+v", request)
	}
	if version != "01900000-0000-7000-8000-000000000d12" {
		t.Errorf("it is version %q", version)
	}
	request, _, _ = use(t, key, `{"model":"auto","temperature":0,"max_completion_tokens":9,"response_format":{"type":"text"},`+prompt)
	if *request.Temperature != 0 || request.MaxTokens != nil || request.NeedsJSONSchema() {
		t.Errorf("the caller's own settings do not count: %+v", request)
	}
}

func TestWhatIsRefused(t *testing.T) {
	mayNot := func(document *config.Document) {
		for _, list := range document.Access {
			for position := range list.Things {
				if list.Things[position].Kind == "prompt" {
					list.Things[position].IsAllowed = false
				}
			}
		}
	}
	unknown := func(document *config.Document) { // as for another team, which has another list
		for position, list := range document.Access {
			document.Access[position].Things = list.Things[:0]
		}
	}
	for name, testCase := range map[string]struct {
		change func(*config.Document)
		prompt string
		status int
		field  string
	}{
		"another team's":   {unknown, `{"name":"support-refund-reply"}`, 400, "tomato.prompt.name"},
		"not for this one": {mayNot, `{"name":"support-refund-reply"}`, 403, ""},
		"no such label":    {nil, `{"name":"support-refund-reply","label":"beta"}`, 400, "tomato.prompt.label"},
		"no such version":  {nil, `{"name":"support-refund-reply","version":9}`, 400, "tomato.prompt.version"},
		"no such value":    {nil, `{"name":"support-refund-reply","variables":{"tone":"kind"}}`, 400, "tomato.prompt.variables"},
	} {
		_, _, problem := use(t, keyOf(t, testCase.change), `{"model":"auto","tomato":{"prompt":`+testCase.prompt+`}}`)
		if problem == nil || problem.Status != testCase.status || problem.Param != testCase.field {
			t.Errorf("%s: got %+v", name, problem)
		}
	}
}

func TestTheLongestValueOfAVariable(t *testing.T) {
	for length, isFine := range map[int]bool{longestValue: true, longestValue + 1: false} {
		value := strings.Repeat("a", length)
		_, _, problem := use(t, keyOf(t, nil), `{"model":"auto","tomato":{"prompt":{"name":"support-refund-reply","variables":{"customer":"`+value+`"}}}}`)
		if (problem == nil) != isFine {
			t.Errorf("%d letters: %+v", length, problem)
		}
	}
}
