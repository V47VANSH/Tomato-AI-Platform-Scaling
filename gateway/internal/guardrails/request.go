package guardrails

import (
	"bytes"
	"encoding/json/jsontext"
	"io"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// HidePersonalData returns the request as a provider may see it, and what is needed to restore the answer. The request
// that came in is not changed.
//
// It looks into every text of the request: messages, tool calls and their results, descriptions of tools, and also fields
// that we do not know. It goes through them twice: once to learn all values, once to replace them everywhere. Most requests
// have none, and then the first round is all.
func HidePersonalData(request chat.Request) (chat.Request, *Hidden, error) {
	hidden := newHidden()
	learn := func(text string) string {
		hidden.learn(text)
		return text
	}
	if err := learnFrom(request, learn); err != nil {
		return chat.Request{}, nil, err
	}
	if hidden.IsEmpty() {
		return request, hidden, nil
	}
	clean, err := changeTexts(request, hidden.hide)
	if err != nil {
		return chat.Request{}, nil, err
	}
	return clean, hidden, nil
}

// learnFrom shows every text to learn. An original has all texts of the request, and also those that our shapes leave out.
func learnFrom(request chat.Request, learn func(string) string) error {
	return (&changer{change: learn}).readRequest(request)
}

func (work *changer) readRequest(request chat.Request) error {
	if request.Original != nil {
		work.changeJSON(request.Original.Body, inText)
		return work.problem
	}
	_, err := work.changeRequest(request)
	return err
}

// changeTexts calls change for every text of a request, and returns a copy with the results.
func changeTexts(request chat.Request, change func(string) string) (chat.Request, error) {
	return (&changer{change: change}).changeRequest(request)
}

func (work *changer) changeRequest(request chat.Request) (chat.Request, error) {
	request.Messages = slices.Clone(request.Messages) // the caller keeps its own list
	for position := range request.Messages {
		message := &request.Messages[position]
		message.Content = work.changeJSON(message.Content, inText)
		message.Unknown = work.changeJSON(message.Unknown, inText)
	}
	request.Tools = slices.Clone(request.Tools)
	for position := range request.Tools {
		request.Tools[position] = work.changeJSON(request.Tools[position], inText)
	}
	if request.ResponseFormat != nil {
		format := *request.ResponseFormat // a copy
		format.Unknown = work.changeJSON(format.Unknown, inText)
		request.ResponseFormat = &format
	}
	request.Unknown = work.changeJSON(request.Unknown, inText)
	if request.Original != nil {
		original := *request.Original // a copy
		original.Body = work.changeJSON(original.Body, inText)
		request.Original = &original
	}
	return request, work.problem
}

// changer goes through JSON. It remembers the first problem, so that the list above needs no check after each line.
type changer struct {
	change  func(string) string
	problem error

	// readsWhole: arguments of tools are also shown as one text, because {"password": "…"} says only together what it is.
	readsWhole bool

	allowsWrongLetters bool // that are not UTF-8. For a trace, where a part is better than nothing
}

func (work *changer) changeWholeToo(arguments string) string {
	if !work.readsWhole {
		return arguments
	}
	if changed := work.change(arguments); jsontext.Value(changed).IsValid() {
		return changed
	}
	return arguments
}

// place says what a number in the JSON may be.
type place int

const (
	inText      place = iota // a number is a setting such as "seed", and stays
	inArguments              // a number can be a phone number: {"phone": 9876543210}
)

// changeJSON copies JSON piece by piece and changes the texts in it, names of fields included.
func (work *changer) changeJSON(value jsontext.Value, where place) jsontext.Value {
	if work.problem != nil {
		return value
	}
	var changed bytes.Buffer
	letters := jsontext.AllowInvalidUTF8(work.allowsWrongLetters)
	reader, writer := jsontext.NewDecoder(bytes.NewReader(value), letters), jsontext.NewEncoder(&changed, letters)
	isChanged := false
	for {
		token, err := reader.ReadToken()
		if err == io.EOF {
			break
		}
		if err == nil {
			text := token.String()
			newText := work.changeToken(token.Kind(), text, reader, where)
			if newText != text {
				token = jsontext.String(newText) // a number becomes a text here, because "[PHONE_1]" is no number
				isChanged = true
			}
			err = writer.WriteToken(token)
		}
		if err != nil {
			work.problem = err
			return value
		}
	}
	if !isChanged {
		return value // as it came, to the last byte
	}
	return jsontext.Value(bytes.TrimSuffix(changed.Bytes(), []byte("\n")))
}

func (work *changer) changeToken(kind jsontext.Kind, text string, reader *jsontext.Decoder, where place) string {
	switch {
	case kind == '0' && (where == inArguments || isInputOfTool(reader.StackPointer())):
		return work.change(text)
	case kind != '"' || isData(text) || isEncoded(reader.StackPointer(), text):
		return text
	case strings.HasPrefix(text, "{") && strings.HasSuffix(string(reader.StackPointer()), "/function/arguments"):
		// JSON inside a text. It must still be JSON afterwards, or the provider refuses the request.
		if arguments := jsontext.Value(text); arguments.IsValid() {
			return work.changeWholeToo(string(work.changeJSON(arguments, inArguments)))
		}
	}
	newText := work.change(text)
	if newText != text && isOpaque(reader.StackPointer()) {
		return text
	}
	return newText
}

// isData recognises a picture or another file inside the request: "data:image/png;base64,iVBORw0…". Its letters and digits
// mean nothing by themselves, and changing them would destroy it.
func isData(text string) bool {
	beginning := text[:min(len(text), 100)]
	return strings.HasPrefix(beginning, "data:") && strings.Contains(beginning, ";base64,")
}

// isInputOfTool recognises the arguments of a tool call in Anthropic's format: /messages/3/content/1/input/phone
func isInputOfTool(field jsontext.Pointer) bool {
	steps := strings.Split(string(field), "/")
	return len(steps) > 5 && steps[1] == "messages" && steps[3] == "content" && steps[5] == "input"
}

// shortestCode is shorter than every signature and picture, and longer than every number of a person.
const shortestCode = 64

// isEncoded recognises pictures, signatures and other codes in Anthropic's format, where they stand in a field of their own.
// The name of the field is not enough: "data" can also be the text of a document.
func isEncoded(field jsontext.Pointer, text string) bool {
	switch field.LastToken() {
	case "data", "signature", "encrypted_content", "encrypted_index":
		return len(text) >= shortestCode && strings.Trim(text, codeLetters) == ""
	}
	return false
}

const codeLetters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=-_"

// isOpaque recognises a field that somebody else must get back unchanged: Google's signature, and recorded speech.
func isOpaque(field jsontext.Pointer) bool {
	return field.LastToken() == "thought_signature" || strings.HasSuffix(string(field), "/input_audio/data")
}
