package mockprovider

import (
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"hash/fnv"
	"io"
	"math"
	"net/http"
	"slices"
	"strings"
	"time"
)

// This file pretends to be models that do not chat. They count words, so that the results mean a little: texts with the
// same words are similar.

// taskRequest has the fields of all three kinds of requests.
type taskRequest struct {
	Model          string          `json:"model"`
	Input          json.RawMessage `json:"input"` // a text or a list of texts
	Query          string          `json:"query"`
	Documents      []string        `json:"documents"`
	EncodingFormat string          `json:"encoding_format"`
}

// answerTask returns the function for one address. work makes the answer.
func (provider *mockProvider) answerTask(work func(taskRequest) map[string]any) http.HandlerFunc {
	return func(response http.ResponseWriter, request *http.Request) {
		receivedAt := time.Now()
		body, err := io.ReadAll(http.MaxBytesReader(response, request.Body, largestBody))
		if err != nil {
			sendUnreadableBody(response, err)
			return
		}
		provider.received.add(request.Header, body, receivedAt)

		var asked taskRequest
		if err := json.Unmarshal(body, &asked); err != nil {
			sendError(response, http.StatusBadRequest, "invalid_request_error", "invalid_request", err.Error())
			return
		}
		if asked.Model == "mock-error-500" {
			failWithServerError(response)
			return
		}
		sendJSON(response, http.StatusOK, work(asked))
	}
}

func embed(asked taskRequest) map[string]any {
	texts := textsOf(asked.Input)
	data, tokens := []map[string]any{}, 0
	for position, text := range texts {
		numbers := vectorOf(text)
		var embedding any = numbers
		if asked.EncodingFormat == "base64" { // OpenAI's own library asks for this
			embedding = inBase64(numbers)
		}
		data = append(data, map[string]any{"object": "embedding", "index": position, "embedding": embedding})
		tokens += len(strings.Fields(text))
	}
	return map[string]any{
		"object": "list", "model": asked.Model, "data": data, "usage": map[string]int{"prompt_tokens": tokens, "total_tokens": tokens},
	}
}

func rerank(asked taskRequest) map[string]any {
	type result struct {
		Index     int     `json:"index"`
		Relevance float64 `json:"relevance_score"`
		Document  any     `json:"document"`
	}
	question, tokens := vectorOf(asked.Query), len(strings.Fields(asked.Query))
	results := []result{}
	for position, text := range asked.Documents {
		results = append(results, result{position, similarity(question, vectorOf(text)), map[string]string{"text": text}})
		tokens += len(strings.Fields(text))
	}
	slices.SortStableFunc(results, func(a, b result) int {
		if a.Relevance > b.Relevance {
			return -1
		}
		if a.Relevance < b.Relevance {
			return 1
		}
		return 0
	})
	return map[string]any{"model": asked.Model, "results": results, "usage": map[string]int{"total_tokens": tokens}}
}

// moderate finds a text harmful if it says "attack".
func moderate(asked taskRequest) map[string]any {
	results := []map[string]any{}
	for _, text := range textsOf(asked.Input) {
		isHarmful, score := strings.Contains(strings.ToLower(text), "attack"), 0.01
		if isHarmful {
			score = 0.99
		}
		results = append(results, map[string]any{
			"flagged": isHarmful, "categories": map[string]bool{"violence": isHarmful}, "category_scores": map[string]float64{"violence": score},
		})
	}
	return map[string]any{"id": "modr-mock", "model": asked.Model, "results": results}
}

func textsOf(input json.RawMessage) []string {
	var one string
	if json.Unmarshal(input, &one) == nil {
		return []string{one}
	}
	var texts []string
	if json.Unmarshal(input, &texts) != nil {
		return nil
	}
	return texts
}

const dimensions = 64

// vectorOf gives each word a place among the 64 numbers, and counts the words there. Its length is always 1, as with real
// models.
func vectorOf(text string) []float32 {
	numbers := make([]float32, dimensions)
	numbers[0] = 0.01 // so that a text without words has a direction too
	for word := range strings.FieldsSeq(strings.ToLower(text)) {
		place := fnv.New32a()
		_, _ = place.Write([]byte(strings.Trim(word, ".,!?")))
		numbers[place.Sum32()%dimensions]++
	}
	length := math.Sqrt(similarity(numbers, numbers))
	for position := range numbers {
		numbers[position] = float32(float64(numbers[position]) / length)
	}
	return numbers
}

func similarity(a, b []float32) float64 {
	sum := 0.0
	for position := range a {
		sum += float64(a[position]) * float64(b[position])
	}
	return sum
}

func inBase64(numbers []float32) string {
	var bytes []byte
	for _, number := range numbers {
		bytes = binary.LittleEndian.AppendUint32(bytes, math.Float32bits(number))
	}
	return base64.StdEncoding.EncodeToString(bytes)
}
