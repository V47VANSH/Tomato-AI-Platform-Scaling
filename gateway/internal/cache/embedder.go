package cache

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"net/http"
)

const largestReply = 1 << 20 // 1 MB. 384 numbers are 8 KB

// Embedder asks our own small models (platform/services/embedder). No text leaves the house for it.
type Embedder struct {
	Address string // such as http://embedder:8300
	Client  *http.Client
}

// Embed is part of the interface Models.
func (embedder *Embedder) Embed(ctx context.Context, text string) ([]float32, error) {
	var reply struct {
		Vectors [][]float32 `json:"vectors"`
	}
	question := map[string]any{"kind": "question", "texts": []string{text}}
	if err := embedder.ask(ctx, "/embed", question, &reply); err != nil {
		return nil, err
	}
	if len(reply.Vectors) != 1 {
		return nil, errors.New("the embedder has not answered with one vector")
	}
	return reply.Vectors[0], nil
}

// Compare is part of the interface Models. It says for each of the others how sure it is that it asks the same, from 0 to 1.
func (embedder *Embedder) Compare(ctx context.Context, question string, others []string) ([]float64, error) {
	var reply struct {
		Same []float64 `json:"same"`
	}
	if err := embedder.ask(ctx, "/compare", map[string]any{"question": question, "others": others}, &reply); err != nil {
		return nil, err
	}
	if len(reply.Same) != len(others) {
		return nil, errors.New("the embedder has not compared all questions")
	}
	return reply.Same, nil
}

func (embedder *Embedder) ask(ctx context.Context, path string, question, reply any) error {
	body, err := json.Marshal(question)
	if err != nil {
		return err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, embedder.Address+path, bytes.NewReader(body))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/json")
	response, err := embedder.Client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("the embedder answered with status %d", response.StatusCode)
	}
	return json.UnmarshalRead(io.LimitReader(response.Body, largestReply), reply)
}
