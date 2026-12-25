package guardrails

import (
	"encoding/json/jsontext"
	"slices"
	"strings"
	"unicode/utf8"

	"tomato-ai-platform/gateway/internal/chat"
)

// Place is where in the life of a request a text is looked at.
type Place string

// The places. The last one belongs to searches in documents.
const (
	InQuestion Place = "question"
	InAnswer   Place = "answer"
	BeforeTool Place = "before_tool" // what the model wants to give to a tool
	AfterTool  Place = "after_tool"  // what the tool gave back
	InPassage  Place = "passage"
)

// Piece is a part of an answer that is ready to be judged.
type Piece struct {
	Place  Place
	Text   string
	Before int // letters of the same text that came earlier

	// IsRaw: the text is JSON as a whole, and not one of the texts in it.
	IsRaw bool
}

// Suits says whether a check should read this piece. The arguments of a tool call come twice: once each text for itself,
// because "DROP\nTABLE" in JSON is no new line, and once as a whole. The second is for the length, and for secrets:
// {"password": "…"} shows only together what it is.
func (check *Check) Suits(piece Piece) bool {
	return piece.Place != BeforeTool || piece.IsRaw == (check.Kind == Secrets || check.Kind == Length)
}

// Judge returns a piece as it may go on, or an error that ends the answer.
type Judge func(piece Piece) (string, error)

// JudgeStream lets a judge look at an answer while it arrives. It gets whole sentences, because half a password looks like
// nothing. The arguments of a tool call it gets when they are complete: nobody can use them earlier.
func JudgeStream(stream Stream, judge Judge) Stream {
	return hold(stream, &sentences{judge: judge, before: map[channel]int{}})
}

type sentences struct {
	judge  Judge
	before map[channel]int
}

func (sentences *sentences) take(where channel, text string) (ready, waits string, err error) {
	if where.part == arguments {
		return "", text, nil
	}
	end := endOfSentence(text)
	if end == 0 {
		return "", text, nil
	}
	ready, err = sentences.finish(where, text[:end])
	return ready, text[end:], err
}

func (sentences *sentences) finish(where channel, text string) (string, error) {
	if where.part == arguments {
		return judgeArguments(text, sentences.judge)
	}
	piece := Piece{Place: InAnswer, Text: text, Before: sentences.before[where]}
	sentences.before[where] += utf8.RuneCountInString(text)
	return sentences.judge(piece)
}

const (
	longSentence = 600  // bytes. A list without a full stop goes on after each word from here
	longestWait  = 8192 // bytes. Longer than any key, and more is not held back
	beginOfKey   = "-----BEGIN"
	endOfKey     = "-----END"
)

// endOfSentence returns where the last whole sentence ends, or 0 if there is none yet.
func endOfSentence(text string) int {
	if len(text) > longestWait {
		return len(text)
	}
	if key := strings.LastIndex(text, beginOfKey); key != -1 && !strings.Contains(text[key:], endOfKey) {
		text = text[:key] // a private key has many lines, and each of them would look harmless
	}
	if text == "" {
		return 0
	}
	end := strings.LastIndexByte(text, '\n') + 1
	for _, stop := range []string{". ", "! ", "? ", "। "} {
		if position := strings.LastIndex(text, stop); position != -1 {
			end = max(end, position+len(stop))
		}
	}
	if end == 0 && len(text) > longSentence {
		end = strings.LastIndexByte(text, ' ') + 1
	}
	return end
}

// JudgeAnswer does the same with a whole answer. The answer that came in is not changed.
func JudgeAnswer(answer chat.Completion, judge Judge) (chat.Completion, error) {
	var problem error
	until := func(judge func(string) (string, error)) func(string) string { // the first problem
		return func(text string) string {
			if problem == nil && text != "" {
				text, problem = judge(text)
			}
			return text
		}
	}
	inText := func(text string) (string, error) { return judge(Piece{Place: InAnswer, Text: text}) }
	inArguments := func(text string) (string, error) { return judgeArguments(text, judge) }
	changed := changeAnswer(answer, until(inText), until(inArguments))
	return changed, problem
}

// judgeArguments lets a judge look at what a model wants to give to a tool.
func judgeArguments(text string, judge Judge) (string, error) {
	arguments := jsontext.Value(text)
	if err := arguments.Format(); err != nil { // also writes "\u0041" as "A"
		return judge(Piece{Place: BeforeTool, Text: text, IsRaw: true}) // no JSON, so no tool will take it
	}
	var problem error
	work := changer{change: func(inside string) string {
		if problem == nil {
			inside, problem = judge(Piece{Place: BeforeTool, Text: inside})
		}
		return inside
	}}
	changed := work.changeJSON(arguments, inArguments)
	if problem != nil {
		return "", problem
	}
	whole, err := judge(Piece{Place: BeforeTool, Text: string(changed), IsRaw: true})
	if err == nil && whole == string(arguments) {
		return text, nil // as it came
	}
	return whole, err
}

// Texts are those of a question, sorted by who wrote them.
type Texts struct {
	Users []string
	Tools []string // what tools gave back
	All   []string // these two, and instructions, earlier answers, descriptions of tools and everything else
}

// TextsOf reads the texts of a request.
func TextsOf(request chat.Request) (Texts, error) {
	var texts Texts
	learn := func(text string) string {
		texts.All = append(texts.All, text)
		return text
	}
	if request.Call != nil {
		changeCall(*request.Call, isText(request.Call.Body), learn)
		return texts, nil
	}
	for _, message := range request.Messages {
		switch message.Role {
		case "user":
			texts.Users = append(texts.Users, readTexts(message)...)
		case "tool", "function":
			texts.Tools = append(texts.Tools, readTexts(message)...)
		}
	}
	reader := changer{change: learn, readsWhole: true}
	return texts, reader.readRequest(request)
}

// Removal replaces certain values wherever they stand.
type Removal struct {
	values []string // the longest first, so that a value inside another one does not break it
	signs  map[string]string
}

// Add takes one more value, and the sign that stands in its place.
func (removal *Removal) Add(value, sign string) {
	if _, isKnown := removal.signs[value]; isKnown || value == "" {
		return
	}
	if removal.signs == nil {
		removal.signs = map[string]string{}
	}
	removal.signs[value] = sign
	removal.values = append(removal.values, value)
	slices.SortStableFunc(removal.values, func(a, b string) int { return len(b) - len(a) })
}

// IsEmpty says whether there is nothing to replace.
func (removal *Removal) IsEmpty() bool { return len(removal.values) == 0 }

// From returns the text without the values.
func (removal *Removal) From(text string) string {
	for _, value := range removal.values {
		text = strings.ReplaceAll(text, value, removal.signs[value])
	}
	return text
}

// FromJSON does the same with every text of a JSON.
func (removal *Removal) FromJSON(value jsontext.Value) jsontext.Value {
	if len(value) == 0 || removal.IsEmpty() {
		return value
	}
	work := changer{change: removal.From}
	return work.changeJSON(value, inText)
}

// FromRequest returns a copy of a request without the values, in every text of it.
func (removal *Removal) FromRequest(request chat.Request) (chat.Request, error) {
	return (&changer{change: removal.From, readsWhole: true}).changeRequest(request)
}

// WithoutSecrets returns a request without keys and passwords. What we keep of a request never has them, whatever a team's
// policies say.
func WithoutSecrets(request chat.Request) chat.Request {
	clean, err := (&changer{change: HideSecrets, readsWhole: true, allowsWrongLetters: true}).changeRequest(request)
	if err != nil {
		return chat.Request{Model: request.Model, Task: request.Task}
	}
	return clean
}

var secretCheck = Check{Kind: Secrets, Sign: "[SECRET]", find: findSecrets}

// HideSecrets does the same for one text.
func HideSecrets(text string) string {
	clean, _ := secretCheck.Hide(text)
	return clean
}
