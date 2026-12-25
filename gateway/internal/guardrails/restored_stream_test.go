package guardrails

import (
	"encoding/json/jsontext"
	"errors"
	"io"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// pieces is a stream made of chunks that are ready. After them it returns ending.
type pieces struct {
	chunks   []chat.Chunk
	ending   error
	isClosed bool
}

func (stream *pieces) Next() (chat.Chunk, error) {
	if len(stream.chunks) == 0 {
		return chat.Chunk{}, stream.ending
	}
	chunk := stream.chunks[0]
	stream.chunks = stream.chunks[1:]
	return chunk, nil
}

func (stream *pieces) Close() { stream.isClosed = true }

func say(choice int, text string) chat.Chunk {
	return chat.Chunk{ID: "answer", Model: "m", Choices: []chat.ChunkChoice{{Index: choice, Delta: chat.Delta{Content: &text}}}}
}

func finish(choice int) chat.Chunk {
	reason := chat.FinishedSpeaking
	return chat.Chunk{ID: "answer", Model: "m", Choices: []chat.ChunkChoice{{Index: choice, FinishReason: &reason}}}
}

func callTool(call int, arguments string) chat.Chunk {
	delta := chat.Delta{ToolCalls: []chat.ToolCall{{Index: &call, Function: chat.CalledFunction{Arguments: arguments}}}}
	return chat.Chunk{ID: "answer", Choices: []chat.ChunkChoice{{Delta: delta}}}
}

func hiddenPhoneAndEmail() *Hidden {
	hidden := newHidden()
	hidden.learn("9876543210 asha@example.com")
	hidden.placeholderFor(Phone, "9876543210")
	hidden.placeholderFor(Email, "asha@example.com")
	return hidden
}

// heard is everything a caller got, by choice.
type heard struct {
	content, reasoning, arguments [2]string
	chunks                        []chat.Chunk
	ending                        error
}

func listen(stream Stream) heard {
	var all heard
	for {
		chunk, err := stream.Next()
		if err != nil {
			all.ending = err
			return all
		}
		all.chunks = append(all.chunks, chunk)
		for _, choice := range chunk.Choices {
			if choice.Delta.Content != nil {
				all.content[choice.Index] += *choice.Delta.Content
			}
			all.reasoning[choice.Index] += choice.Delta.Reasoning
			for _, call := range choice.Delta.ToolCalls {
				all.arguments[*call.Index] += call.Function.Arguments
			}
		}
	}
}

func TestAPlaceholderMayBeCutAnywhere(t *testing.T) {
	const answer, expected = "Call [PHONE_1] [or] [EMAIL_1]!", "Call 9876543210 [or] asha@example.com!"
	for first := 0; first <= len(answer); first++ {
		for second := first; second <= len(answer); second++ {
			chunks := []chat.Chunk{say(0, answer[:first]), say(0, answer[first:second]), say(0, answer[second:]), finish(0)}
			got := listen(RestoreStream(&pieces{chunks: chunks, ending: io.EOF}, hiddenPhoneAndEmail()))
			if got.content[0] != expected || got.ending != io.EOF {
				t.Fatalf("cut at %d and %d: got %q, then %v", first, second, got.content[0], got.ending)
			}
		}
	}
}

func TestOnlyWhatCouldBeAPlaceholderIsHeldBack(t *testing.T) {
	stream := RestoreStream(&pieces{chunks: []chat.Chunk{say(0, "a list [1, 2"), say(0, "] and [PHO"), say(0, "NE_7]")}, ending: io.EOF}, hiddenPhoneAndEmail())
	var got []string
	for _, chunk := range listen(stream).chunks {
		got = append(got, *chunk.Choices[0].Delta.Content)
	}
	if joined := strings.Join(got, "|"); joined != "a list [1, 2|] and |[PHONE_7]" {
		t.Errorf("got %q", joined)
	}
}

func TestTextsThatGrowTogetherAreKeptApart(t *testing.T) {
	thought := func(text string) chat.Chunk {
		return chat.Chunk{Choices: []chat.ChunkChoice{{Delta: chat.Delta{Reasoning: text}}}}
	}
	chunks := []chat.Chunk{
		say(0, "0: [PHO"), say(1, "1: [EMA"), thought("[PHONE"), callTool(0, `{"to":"[PH`), callTool(1, `{"to":"[EMAIL_`),
		say(0, "NE_1]"), say(1, "IL_1]"), thought("_1]"), callTool(0, `ONE_1]"}`), callTool(1, `1]"}`), finish(0), finish(1),
	}
	got := listen(RestoreStream(&pieces{chunks: chunks, ending: io.EOF}, hiddenPhoneAndEmail()))
	if got.content != [2]string{"0: 9876543210", "1: asha@example.com"} {
		t.Errorf("the texts are %q", got.content)
	}
	if got.reasoning[0] != "9876543210" {
		t.Errorf("the thought is %q", got.reasoning[0])
	}
	if got.arguments != [2]string{`{"to":"9876543210"}`, `{"to":"asha@example.com"}`} {
		t.Errorf("the arguments are %q", got.arguments)
	}
}

func TestNothingHeldBackIsLost(t *testing.T) {
	unfinished := func() []chat.Chunk {
		thought := chat.Chunk{ID: "answer", Model: "m", Choices: []chat.ChunkChoice{{Delta: chat.Delta{Reasoning: "b [PH"}}}}
		return []chat.Chunk{thought, callTool(1, "c [EM"), say(1, "d ["), say(0, "a [PHONE_")}
	}
	check := func(name string, got heard) {
		if got.content != [2]string{"a [PHONE_", "d ["} || got.reasoning[0] != "b [PH" || got.arguments[1] != "c [EM" || got.ending != io.EOF {
			t.Errorf("%s: got %+v", name, got)
		}
	}
	withReason := append(unfinished(), finish(0), finish(1))
	check("with a reason for the end", listen(RestoreStream(&pieces{chunks: withReason, ending: io.EOF}, hiddenPhoneAndEmail())))

	got := listen(RestoreStream(&pieces{chunks: unfinished(), ending: io.EOF}, hiddenPhoneAndEmail()))
	check("without one", got)
	if rest := got.chunks[len(got.chunks)-1]; rest.ID != "answer" || rest.Model != "m" {
		t.Errorf("the last piece does not say what it belongs to: %+v", rest)
	}
}

func TestTheRestComesWithTheLastPiece(t *testing.T) {
	last := say(0, " [")
	last.Choices[0].FinishReason = finish(0).Choices[0].FinishReason
	got := listen(RestoreStream(&pieces{chunks: []chat.Chunk{say(0, "x"), last}, ending: io.EOF}, hiddenPhoneAndEmail()))
	if got.content[0] != "x [" || len(got.chunks) != 2 {
		t.Errorf("got %q in %d pieces", got.content[0], len(got.chunks))
	}

	thought := finish(0)
	thought.Choices[0].Delta.Reasoning = "so [EM"
	if got := listen(RestoreStream(&pieces{chunks: []chat.Chunk{thought}, ending: io.EOF}, hiddenPhoneAndEmail())); got.reasoning[0] != "so [EM" {
		t.Errorf("the thought is %q", got.reasoning[0])
	}
}

func TestABrokenStreamStaysBroken(t *testing.T) {
	broken := errors.New("broken")
	source := &pieces{chunks: []chat.Chunk{say(0, "a [PH")}, ending: broken}
	stream := RestoreStream(source, hiddenPhoneAndEmail())
	if got := listen(stream); got.ending != broken || got.content[0] != "a " {
		t.Errorf("got %+v", got)
	}
	stream.Close()
	if !source.isClosed {
		t.Error("the provider's stream is still open")
	}
}

func TestWithoutPersonalDataTheStreamIsNotTouched(t *testing.T) {
	source := &pieces{ending: io.EOF}
	if RestoreStream(source, newHidden()) != Stream(source) {
		t.Error("it was wrapped for nothing")
	}
}

// In Anthropic's format a text has an end of its own, before the answer ends. What was held back must come there.
func TestAHeldBackEndComesWithTheEndOfItsText(t *testing.T) {
	_, hidden, err := HidePersonalData(chat.Request{Messages: []chat.Message{{Role: "user", Content: jsontext.Value(`"98765 43210"`)}}})
	if err != nil {
		t.Fatal(err)
	}
	words := "see [PHONE"
	stream := RestoreStream(&endingStream{pieces: []chat.Chunk{
		{Choices: []chat.ChunkChoice{{Delta: chat.Delta{Content: &words}}}, Original: &chat.OriginalEvent{}},
		{Choices: []chat.ChunkChoice{{}}, Original: &chat.OriginalEvent{EndsText: true}},
	}}, hidden)
	first, _ := stream.Next()
	last, _ := stream.Next()
	if *first.Choices[0].Delta.Content != "see " || last.Choices[0].Delta.Content == nil || *last.Choices[0].Delta.Content != "[PHONE" {
		t.Errorf("got %+v and %+v", first.Choices, last.Choices)
	}
}

type endingStream struct{ pieces []chat.Chunk }

func (stream *endingStream) Next() (chat.Chunk, error) {
	next := stream.pieces[0]
	stream.pieces = stream.pieces[1:]
	return next, nil
}

func (stream *endingStream) Close() {}
