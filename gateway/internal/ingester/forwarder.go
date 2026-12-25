package ingester

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/records"
)

const (
	// mostWaiting is how many deliveries wait for the other system, of up to 100 traces each. If it is away for longer,
	// the next ones are left out: they are in our own database, and nothing of ours may wait for a system of others.
	mostWaiting = 100

	longestForward = 10 * time.Second
)

// Forwarder sends a copy of the traces to another system for monitoring, in the common format OTLP
// (https://opentelemetry.io/docs/specs/otlp). Only numbers and names of models: no text of a question or an answer, no
// person and no label.
type Forwarder struct {
	address string
	headers map[string]string // with its key
	client  *http.Client
	waiting chan []string

	isFailing bool
}

// NewForwarder reads the two settings that all programs with OpenTelemetry share. Without an address there is none.
func NewForwarder(endpoint, headers string) (*Forwarder, error) {
	if endpoint == "" {
		return nil, nil
	}
	address, err := url.Parse(endpoint)
	if err != nil || address.Host == "" || address.Scheme != "https" && address.Scheme != "http" {
		return nil, errors.New("OTEL_EXPORTER_OTLP_ENDPOINT is not an address")
	}
	forwarder := &Forwarder{
		address: strings.TrimRight(endpoint, "/") + "/v1/traces",
		headers: map[string]string{},
		waiting: make(chan []string, mostWaiting),
		client: &http.Client{
			Timeout: longestForward,
			// The key is for this address only, and not for wherever it might send us.
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
	}
	for pair := range strings.SplitSeq(headers, ",") {
		if strings.TrimSpace(pair) == "" {
			continue
		}
		name, value, isPair := strings.Cut(pair, "=")
		value, err := url.QueryUnescape(strings.TrimSpace(value))
		if !isPair || err != nil {
			return nil, errors.New("OTEL_EXPORTER_OTLP_HEADERS needs the form name=value,name=value") // without its content
		}
		forwarder.headers[strings.TrimSpace(name)] = value
	}
	return forwarder, nil
}

// After returns a Save that does the same as save, and then hands the records on.
func (forwarder *Forwarder) After(save Save) Save {
	return func(ctx context.Context, all []string) (int, error) {
		added, err := save(ctx, all)
		if err != nil {
			return added, err
		}
		select {
		case forwarder.waiting <- all:
		default: // the line is full
		}
		return added, nil
	}
}

// Run sends until ctx ends.
func (forwarder *Forwarder) Run(ctx context.Context) {
	for {
		select {
		case <-ctx.Done():
			return
		case all := <-forwarder.waiting:
			err := forwarder.send(ctx, all)
			if ctx.Err() == nil && (err != nil) != forwarder.isFailing { // only when it begins or ends
				forwarder.isFailing = err != nil
				slog.Warn("passing on traces to the other system", "works", err == nil, "error", err)
			}
		}
	}
}

func (forwarder *Forwarder) send(ctx context.Context, all []string) error {
	body, err := asOTLP(all)
	if err != nil {
		return err
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, forwarder.address, bytes.NewReader(body))
	if err != nil {
		return err
	}
	for name, value := range forwarder.headers {
		request.Header.Set(name, value)
	}
	request.Header.Set("Content-Type", "application/json")
	response, err := forwarder.client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	_, _ = io.Copy(io.Discard, io.LimitReader(response.Body, 64<<10)) // so that the connection can be used again
	if response.StatusCode >= 300 {
		return fmt.Errorf("it answered with %d", response.StatusCode)
	}
	return nil
}

// The parts of OTLP that we need, as JSON. Whole numbers are texts there, because they can have 64 bits.
type (
	otlpAttribute struct {
		Key   string         `json:"key"`
		Value map[string]any `json:"value"`
	}
	otlpStatus struct {
		Code int `json:"code"` // 1: fine, 2: an error
	}
	otlpSpan struct {
		TraceID    string          `json:"traceId"`
		SpanID     string          `json:"spanId"`
		Name       string          `json:"name"`
		Kind       int             `json:"kind"`
		Start      string          `json:"startTimeUnixNano"`
		End        string          `json:"endTimeUnixNano"`
		Attributes []otlpAttribute `json:"attributes"`
		Status     otlpStatus      `json:"status"`
	}
)

const kindServer = 2 // somebody asked us

func asOTLP(all []string) ([]byte, error) {
	spans := make([]otlpSpan, 0, len(all))
	for _, one := range all {
		var trace records.Trace
		if err := json.Unmarshal([]byte(one), &trace); err != nil {
			return nil, errors.New("a trace cannot be read") // err could repeat a part of it
		}
		spans = append(spans, asSpan(trace))
	}
	return json.Marshal(map[string]any{"resourceSpans": []any{map[string]any{
		"resource":   map[string]any{"attributes": []otlpAttribute{textAttribute("service.name", "tomato-gateway")}},
		"scopeSpans": []any{map[string]any{"scope": map[string]string{"name": "tomato-gateway"}, "spans": spans}},
	}}})
}

// asSpan uses the names that OpenTelemetry has agreed on for questions to models, and "tomato." for our own.
func asSpan(trace records.Trace) otlpSpan {
	id := strings.ReplaceAll(trace.RequestID, "-", "") // 32 digits, as OpenTelemetry wants them
	span := otlpSpan{
		TraceID: id,
		SpanID:  id[max(0, len(id)-16):], // the last part of our ids is random
		Name:    trace.Kind + " " + trace.RequestedModel,
		Kind:    kindServer,
		Start:   strconv.FormatInt(trace.StartedAt.UnixNano(), 10),
		End:     strconv.FormatInt(trace.StartedAt.Add(time.Duration(trace.TotalMs*float64(time.Millisecond))).UnixNano(), 10),
		Status:  otlpStatus{Code: 1},
		Attributes: []otlpAttribute{
			textAttribute("gen_ai.operation.name", trace.Kind),
			textAttribute("gen_ai.request.model", trace.RequestedModel),
			numberAttribute("gen_ai.usage.input_tokens", int64(trace.InputTokens)),
			numberAttribute("gen_ai.usage.output_tokens", int64(trace.OutputTokens)),
			numberAttribute("http.response.status_code", int64(trace.StatusCode)),
			textAttribute("deployment.environment.name", trace.Environment),
			textAttribute("tomato.team_id", trace.TeamID),
			textAttribute("tomato.application", trace.Application),
			textAttribute("tomato.route", trace.Route),
			textAttribute("tomato.cache", trace.CacheResult),
			numberAttribute("tomato.fallbacks", int64(trace.FallbackCount)),
			numberAttribute("tomato.cost_micro_inr", trace.Cost),
			{Key: "tomato.overhead_ms", Value: map[string]any{"doubleValue": trace.OverheadMs}},
		},
	}
	if trace.ServedProvider != nil && trace.ServedModel != nil {
		span.Attributes = append(span.Attributes,
			textAttribute("gen_ai.provider.name", *trace.ServedProvider), textAttribute("gen_ai.response.model", *trace.ServedModel))
	}
	if trace.ErrorCode != nil {
		span.Attributes = append(span.Attributes, textAttribute("error.type", *trace.ErrorCode))
		span.Status.Code = 2
	}
	return span
}

func textAttribute(key, value string) otlpAttribute {
	return otlpAttribute{Key: key, Value: map[string]any{"stringValue": value}}
}

func numberAttribute(key string, value int64) otlpAttribute {
	return otlpAttribute{Key: key, Value: map[string]any{"intValue": strconv.FormatInt(value, 10)}}
}
