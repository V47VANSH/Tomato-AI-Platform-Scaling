package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Everything here repairs a habit that one of the recordings in testdata/ shows. Each repair does nothing to an answer
// that is already right, so all providers get all of them and none needs a list of its habits.

const (
	thoughtBegins = "<thought>"
	thoughtEnds   = "</thought>"
)

// streamRepair brings the pieces of one streamed answer into OpenAI's form. It has a memory, because some repairs depend
// on what came before.
type streamRepair struct {
	usage   chat.Usage            // the newest count
	choices map[int]*choiceMemory // by the index of the choice
}

// choiceMemory is what we remember about one choice.
type choiceMemory struct {
	isThinking bool // between <thought> and </thought>
	isFinished bool
	toolCalls  int // how many tool calls have begun
}

func newStreamRepair() *streamRepair {
	return &streamRepair{choices: map[int]*choiceMemory{}}
}

// repair changes one piece. It returns false when nothing is left in it that the caller needs.
func (repair *streamRepair) repair(chunk *chat.Chunk) bool {
	// Gemini repeats the count so far in every piece, and Groq sends the last one twice. Only the newest is right, so
	// the count is kept back and sent once, at the end.
	if chunk.Usage != nil {
		repair.usage = *chunk.Usage
		chunk.Usage = nil
	}

	useful := chunk.Choices[:0] // an empty list that uses the same memory
	for _, choice := range chunk.Choices {
		if repair.repairChoice(&choice) {
			useful = append(useful, choice)
		}
	}
	chunk.Choices = useful
	return len(useful) > 0
}

func (repair *streamRepair) repairChoice(choice *chat.ChunkChoice) bool {
	memory := repair.choices[choice.Index]
	if memory == nil {
		memory = &choiceMemory{}
		repair.choices[choice.Index] = memory
	}

	// OpenRouter says twice that the answer has ended. An SDK would handle the end twice.
	if memory.isFinished {
		return false
	}
	memory.numberToolCalls(choice.Delta.ToolCalls)
	memory.moveThoughtOut(&choice.Delta)
	if choice.FinishReason != nil {
		memory.isFinished = true
		if memory.toolCalls > 0 {
			corrected := correctFinish(*choice.FinishReason)
			choice.FinishReason = &corrected
		}
	}
	return true
}

// numberToolCalls gives a tool call its number when the provider left it out, as Gemini does. SDKs join the pieces of a
// call by this number. A piece with an id begins a new call, and one without continues the last.
func (memory *choiceMemory) numberToolCalls(pieces []chat.ToolCall) {
	for position := range pieces {
		piece := &pieces[position]
		if piece.Index != nil {
			memory.toolCalls = max(memory.toolCalls, *piece.Index+1)
			continue
		}
		if piece.ID != "" || memory.toolCalls == 0 {
			memory.toolCalls++
		}
		number := memory.toolCalls - 1
		piece.Index = &number
	}
}

// moveThoughtOut moves what Gemma thought out of its answer: "<thought>The user asks…</thought>A refund is…". Gemma sends
// each of the two marks in one piece, never split over two.
func (memory *choiceMemory) moveThoughtOut(delta *chat.Delta) {
	if delta.Content == nil {
		return
	}
	text := *delta.Content
	if inside, begins := strings.CutPrefix(text, thoughtBegins); begins && isMarkedAsThought(delta.Unknown) {
		memory.isThinking = true
		text = inside
	}
	if !memory.isThinking {
		return
	}

	thought, spoken, ends := strings.Cut(text, thoughtEnds)
	delta.Reasoning += thought
	delta.Content = nil
	if ends {
		memory.isThinking = false
		if spoken != "" {
			delta.Content = &spoken
		}
	}
}

// isComplete says whether every choice that began has also ended.
func (repair *streamRepair) isComplete() bool {
	for _, memory := range repair.choices {
		if !memory.isFinished {
			return false
		}
	}
	return len(repair.choices) > 0
}

// correctFinish is for answers with a tool call. Gemini ends them with "stop", and an agent would then believe that the
// answer is finished and never run the tool.
func correctFinish(reason string) string {
	if reason == chat.FinishedSpeaking {
		return chat.FinishedWithTools
	}
	return reason
}

// isMarkedAsThought looks for Google's mark: {"extra_content": {"google": {"thought": true}}}. The word <thought> alone
// proves nothing, because a team may ask any model to write it.
func isMarkedAsThought(unknownFields jsontext.Value) bool {
	var fields struct {
		ExtraContent struct {
			Google struct {
				Thought bool `json:"thought"`
			} `json:"google"`
		} `json:"extra_content"`
	}
	return json.Unmarshal(unknownFields, &fields) == nil && fields.ExtraContent.Google.Thought
}

// countReasoning adds tokens that Gemma reports only in the total. They are paid for like the rest of the answer.
func countReasoning(usage *chat.Usage) {
	withReasoning := usage.TotalTokens - usage.PromptTokens
	usage.CompletionTokens = max(usage.CompletionTokens, withReasoning)
	// Some servers leave the total out.
	usage.TotalTokens = usage.PromptTokens + usage.CompletionTokens
}
