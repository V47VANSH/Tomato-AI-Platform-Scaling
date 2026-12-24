package ingester

import (
	"crypto/subtle"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"log/slog"
	"net/http"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/records"
)

// largestDelivery is several times what records.MostAtOnce of them need.
const largestDelivery = 2 << 20 // 2 MB

// Door is what others can ask us over HTTP: whether we are well, and to compare a gateway's journal with the ledger.
type Door struct {
	Token   string // of the gateways
	IsReady func() bool
	Redis   *redis.Client
	Save    Save // into the ledger
}

// Handler lists the addresses.
func (door *Door) Handler() http.Handler {
	addresses := http.NewServeMux()
	addresses.HandleFunc("GET /health", func(response http.ResponseWriter, _ *http.Request) {
		response.WriteHeader(http.StatusOK)
	})
	addresses.HandleFunc("GET /ready", func(response http.ResponseWriter, _ *http.Request) {
		if !door.IsReady() {
			response.WriteHeader(http.StatusServiceUnavailable)
		}
	})
	addresses.HandleFunc("POST "+records.LedgerAddress, door.takeJournal)
	return addresses
}

func (door *Door) takeJournal(response http.ResponseWriter, request *http.Request) {
	// ConstantTimeCompare needs the same time for every wrong token, so nobody can guess one letter after the other.
	given := []byte(request.Header.Get("Authorization"))
	if subtle.ConstantTimeCompare(given, []byte("Bearer "+door.Token)) != 1 {
		response.WriteHeader(http.StatusUnauthorized)
		return
	}
	var usage []jsontext.Value
	err := json.UnmarshalRead(http.MaxBytesReader(response, request.Body, largestDelivery), &usage)
	if err != nil || len(usage) == 0 || len(usage) > records.MostAtOnce {
		response.WriteHeader(http.StatusBadRequest)
		return
	}
	all := make([]string, 0, len(usage))
	for _, one := range usage {
		all = append(all, string(one))
	}
	added, err := SaveOrRefuse(request.Context(), door.Redis, "a gateway's journal", door.Save, all)
	if err != nil {
		slog.Error("a gateway's journal cannot be stored", "error", err)
		response.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	response.Header().Set("Content-Type", "application/json")
	_ = json.MarshalWrite(response, records.Added{New: added}) // if it does not arrive, the gateway asks again
}
