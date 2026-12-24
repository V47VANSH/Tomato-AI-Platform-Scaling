package guardrails

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"strings"

	"github.com/santhosh-tekuri/jsonschema/v6"
	"golang.org/x/text/language"
	"golang.org/x/text/message"

	"tomato-ai-platform/gateway/internal/chat"
)

// Format is what an answer must look like, because the caller said so in "response_format".
type Format struct {
	schema *jsonschema.Schema
	work   *workLimit
}

// anyObject is the schema for "json_object", which asks for JSON and does not say which.
const anyObject = `{"type": "object"}`

const schemaField = "response_format.json_schema.schema"

// longestSchema is in bytes. A schema with a hundred described fields has about 10,000.
const longestSchema = 100_000

// ReadFormat returns nil if the caller made no demand. A schema that is wrong itself is the caller's mistake, and found
// before a provider costs money.
func ReadFormat(request chat.Request) (*Format, *chat.Error) {
	if request.ResponseFormat == nil {
		return nil, nil
	}
	switch request.ResponseFormat.Type {
	case "json_object":
		return prepareFormat(anyObject)
	case "json_schema":
		var fields struct {
			JSONSchema struct {
				Schema jsontext.Value `json:"schema"`
			} `json:"json_schema"`
		}
		if json.Unmarshal(request.ResponseFormat.Unknown, &fields) != nil || fields.JSONSchema.Schema == nil {
			return nil, chat.InvalidRequest(schemaField, fmt.Sprintf("%q is missing.", schemaField))
		}
		return prepareFormat(string(fields.JSONSchema.Schema))
	}
	return nil, nil
}

func prepareFormat(schema string) (*Format, *chat.Error) {
	if len(schema) > longestSchema {
		return nil, chat.InvalidRequest(schemaField, fmt.Sprintf("The schema is longer than %d bytes.", longestSchema))
	}
	defer takeTurn()()
	document, err := jsonschema.UnmarshalJSON(strings.NewReader(schema))
	if err != nil {
		return nil, chat.InvalidRequest(schemaField, "The schema is not valid JSON.")
	}
	if isTooDeep(document, mostLevels) {
		return nil, chat.InvalidRequest(schemaField, fmt.Sprintf("The schema has more than %d levels.", mostLevels))
	}
	// Only a name. The library can repeat it in a message, and without the beginning it would add a folder of ours.
	const address = "schema:///answer.json"
	work := &workLimit{}
	compiler := jsonschema.NewCompiler()
	compiler.UseLoader(nothingElse{})
	compiler.UseRegexpEngine((&patternLimit{}).compile)
	compiler.DefaultDraft(jsonschema.Draft2020)
	compiler.RegisterVocabulary(work.asVocabulary())
	compiler.AssertVocabs()
	if err := compiler.AddResource(address, document); err != nil {
		return nil, chat.InvalidRequest(schemaField, "The schema cannot be used.")
	}
	compiled, err := compiler.Compile(address)
	if err != nil {
		return nil, chat.InvalidRequest(schemaField, "The schema is not a valid JSON schema, refers to another document, or has patterns that are too large.")
	}
	return &Format{schema: compiled, work: work}, nil
}

// nothingElse refuses to open other documents. With "$ref": "file:///etc/passwd" or an address in our network, a caller
// could otherwise make the gateway read it.
type nothingElse struct{}

// Load is part of the library's interface for opening documents.
func (nothingElse) Load(string) (any, error) {
	return nil, errors.New("other documents are not allowed")
}

// mostProblems is enough to repair an answer. A list of a thousand wrong rows would only cost tokens.
const mostProblems = 10

// Check returns what is wrong with an answer, one line for each problem, or nothing if it is right. The lines can repeat
// parts of the answer, so they are as personal as the answer itself.
//
// An error means that we gave up, because the schema makes too much work. Use a Format for one request at a time.
func (format *Format) Check(answer string) (problems []string, tooMuch *chat.Error) {
	defer takeTurn()()
	document, err := jsonschema.UnmarshalJSON(strings.NewReader(answer))
	if err != nil {
		return []string{"it is not valid JSON"}, nil
	}
	if isTooDeep(document, mostLevels) {
		return []string{fmt.Sprintf("it has more than %d levels", mostLevels)}, nil
	}
	var wrong *jsonschema.ValidationError
	err = format.work.limit(func() error { return format.schema.Validate(document) })
	switch {
	case err == nil:
		return nil, nil
	case errors.As(err, &wrong):
		problems = listProblems(wrong, nil)
		return problems[:min(len(problems), mostProblems)], nil
	}
	return nil, chat.InvalidRequest(schemaField, "Checking an answer against this schema takes too long. Please use a simpler one.")
}

var english = message.NewPrinter(language.English)

// listProblems collects the real causes. The library returns a tree in which the upper parts only say "something below is
// wrong".
func listProblems(wrong *jsonschema.ValidationError, problems []string) []string {
	if len(wrong.Causes) == 0 {
		place := "/" + strings.Join(wrong.InstanceLocation, "/")
		return append(problems, fmt.Sprintf("at %s: %s", place, wrong.ErrorKind.LocalizedString(english)))
	}
	for _, cause := range wrong.Causes {
		problems = listProblems(cause, problems)
	}
	return problems
}
