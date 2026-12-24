package journal

import (
	"bytes"
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/records"
)

// longestAnswer is more than the database needs for 500 records.
const longestAnswer = 30 * time.Second

// LedgerClient reaches the ledger through the ingester, the only service that may write to it.
type LedgerClient struct {
	address string
	token   string
	client  *http.Client
}

// NewLedgerClient takes the address of the ingester, and the token that shows it that we are a gateway.
func NewLedgerClient(ingester, token string) *LedgerClient {
	return &LedgerClient{address: ingester + records.LedgerAddress, token: token, client: &http.Client{Timeout: longestAnswer}}
}

// Add is part of the interface Ledger.
func (ledger *LedgerClient) Add(ctx context.Context, usage []jsontext.Value) (int, error) {
	body, err := json.Marshal(usage)
	if err != nil {
		return 0, err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, ledger.address, bytes.NewReader(body))
	if err != nil {
		return 0, err
	}
	request.Header.Set("Authorization", "Bearer "+ledger.token)
	request.Header.Set("Content-Type", "application/json")
	response, err := ledger.client.Do(request)
	if err != nil {
		return 0, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return 0, fmt.Errorf("the ingester answered %d", response.StatusCode)
	}
	var added records.Added
	if err := json.UnmarshalRead(response.Body, &added); err != nil {
		return 0, fmt.Errorf("the ingester's answer is not readable: %w", err)
	}
	return added.New, nil
}
