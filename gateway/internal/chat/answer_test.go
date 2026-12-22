package chat

import (
	oldjson "encoding/json" // renamed, because both packages are called json
	"encoding/json/v2"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

const recordings = "../providers/testdata"

// expectSameJSON compares two JSON texts by meaning, so the order of fields does not matter.
func expectSameJSON(t *testing.T, got, expected string) {
	t.Helper()
	if !reflect.DeepEqual(readAny(t, got), readAny(t, expected)) {
		t.Errorf("got      %s\nexpected %s", got, expected)
	}
}

// readAny reads JSON of any shape. UseNumber keeps the digits of a number: as a float64, two large ones could look the same.
func readAny(t *testing.T, text string) any {
	t.Helper()
	decoder := oldjson.NewDecoder(strings.NewReader(text))
	decoder.UseNumber()
	var value any
	if err := decoder.Decode(&value); err != nil {
		t.Fatalf("not JSON: %v\n%s", err, text)
	}
	return value
}

// missingFrom lists what the original says and the copy does not. A null counts as not said.
func missingFrom(copied, original any, place string) []string {
	switch original := original.(type) { // a switch on the type, like a row of isinstance() in Python
	case nil:
		return nil
	case map[string]any:
		fields, _ := copied.(map[string]any)
		var missing []string
		for name, value := range original {
			missing = append(missing, missingFrom(fields[name], value, place+"."+name)...)
		}
		return missing
	case []any:
		items, _ := copied.([]any)
		if len(items) != len(original) {
			return []string{place}
		}
		var missing []string
		for position, value := range original {
			missing = append(missing, missingFrom(items[position], value, place+"[]")...)
		}
		return missing
	default:
		if copied != original {
			return []string{place}
		}
		return nil
	}
}

func readRecordings(t *testing.T, pattern string) map[string]string {
	t.Helper()
	files, err := filepath.Glob(filepath.Join(recordings, "*", pattern))
	if err != nil || len(files) == 0 {
		t.Fatalf("no recordings like %s: %v", pattern, err)
	}
	texts := map[string]string{}
	for _, file := range files {
		text, err := os.ReadFile(file)
		if err != nil {
			t.Fatal(err)
		}
		texts[file] = string(text)
	}
	return texts
}

func expectNothingLost[Shape any](t *testing.T, text string) {
	t.Helper()
	var shape Shape
	if err := json.Unmarshal([]byte(text), &shape); err != nil {
		t.Fatalf("unreadable: %v", err)
	}
	written, err := json.Marshal(shape)
	if err != nil {
		t.Fatal(err)
	}
	if missing := missingFrom(readAny(t, string(written)), readAny(t, text), ""); len(missing) > 0 {
		t.Errorf("lost: %v", missing)
	}
}

func TestNothingOfARealAnswerIsLost(t *testing.T) {
	for _, pattern := range []string{"plain.json", "tool_call.json"} {
		for file, text := range readRecordings(t, pattern) {
			t.Run(file, func(t *testing.T) { expectNothingLost[Completion](t, text) })
		}
	}
}

func TestNothingOfARealStreamIsLost(t *testing.T) {
	for file, text := range readRecordings(t, "streamed*.txt") {
		t.Run(file, func(t *testing.T) {
			for line := range strings.Lines(text) {
				data, isEvent := strings.CutPrefix(strings.TrimSpace(line), "data: ")
				if isEvent && data != "[DONE]" {
					expectNothingLost[Chunk](t, data)
				}
			}
		})
	}
}
