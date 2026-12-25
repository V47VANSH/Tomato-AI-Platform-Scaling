package mockprovider

import (
	"encoding/json"
	"strings"
	"testing"
)

const twoOrders = `[{"order_number": "TOM-1", "items": [{"name": "Raita"}, {"name": "Gulab Jamun"}]},` +
	`{"order_number": "TOM-2", "items": [{"name": "Margherita"}]}]`

// saySupport sends a conversation in which the tools have already said these results, and returns the model's message.
func saySupport(t *testing.T, question string, results ...string) answerMessage {
	t.Helper()
	messages := []map[string]string{{"role": "user", "content": "Hello"}, {"role": "tool", "content": "old"}}
	messages = append(messages, map[string]string{"role": "user", "content": question})
	for _, result := range results {
		messages = append(messages, map[string]string{"role": "tool", "content": result})
	}
	body, err := json.Marshal(map[string]any{"model": "mock-support", "messages": messages})
	if err != nil {
		t.Fatal(err)
	}
	return readAs[chatCompletion](t, send(NewServer(noDelays), "POST", chatAddress, string(body))).Choices[0].Message
}

func TestSupportReadsTheOrdersFirst(t *testing.T) {
	calls := saySupport(t, "My raita was missing").ToolCalls
	if len(calls) != 1 || calls[0].Function.Name != "read_orders" {
		t.Errorf("wrong calls: %+v", calls)
	}
}

func TestSupportRefundsWhatTheCustomerNames(t *testing.T) {
	calls := saySupport(t, "The margherita was cold", twoOrders).ToolCalls
	if len(calls) != 1 || calls[0].Function.Name != "refund" {
		t.Fatalf("wrong calls: %+v", calls)
	}
	expected := `{"items":["Margherita"],"order_number":"TOM-2","problem":"cold","words":"The margherita was cold"}`
	if calls[0].Function.Arguments != expected {
		t.Errorf("wrong arguments: %s", calls[0].Function.Arguments)
	}
}

func TestSupportAnswersInWords(t *testing.T) {
	for _, one := range []struct {
		question string
		results  []string
		expected string
	}{
		{"Hello", []string{twoOrders}, whatCanIDo},
		{"Raita", []string{"broken"}, whatCanIDo},
		{"Raita", []string{twoOrders, `{"refund": "made", "amount": "₹40", "rule": "Small"}`}, "₹40: made. Small"},
		{"Raita", []string{twoOrders, "One refund for each item"}, "One refund for each item"},
	} {
		message := saySupport(t, one.question, one.results...)
		if message.Content == nil || !strings.Contains(*message.Content, one.expected) {
			t.Errorf("%s: wrong answer %+v", one.question, message)
		}
	}
}
