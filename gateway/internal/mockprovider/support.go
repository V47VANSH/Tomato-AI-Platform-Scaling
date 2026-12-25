package mockprovider

import (
	"encoding/json"
	"fmt"
	"strings"
	"time"
)

// This file pretends to be a model that helps the customers of Tomato. It is as simple as possible: it reads the orders,
// asks for a refund of the items that the customer has named, and repeats what came out.

const whatCanIDo = "Hello! Tell me what was wrong with your order, and I will look at it."

// orderOfCustomer is what the tool read_orders says about one order. Only the fields that we need.
type orderOfCustomer struct {
	Number string `json:"order_number"`
	Items  []struct {
		Name string `json:"name"`
	} `json:"items"`
}

type refundResult struct {
	Refund string `json:"refund"` // "made", "waits for a person of our team" or "not possible"
	Amount string `json:"amount"`
	Rule   string `json:"rule"`
}

func helpCustomer(chat chatRequest, receivedAt time.Time) answer {
	question, results := lastTurn(chat.Messages)
	if len(results) == 0 {
		return answerWithToolCall(chat, "read_orders", []string{"{}"}, receivedAt)
	}
	if len(results) == 1 {
		arguments := findRefund(question, results[0])
		if arguments == "" {
			return answerInWords(chat, whatCanIDo, receivedAt)
		}
		return answerWithToolCall(chat, "refund", []string{arguments}, receivedAt)
	}
	return answerInWords(chat, sayResult(results[1]), receivedAt)
}

// lastTurn returns the last thing that the customer wrote, and what the tools have said since then.
func lastTurn(messages []requestMessage) (question string, results []string) {
	for _, message := range messages {
		switch message.Role {
		case "user":
			question, results = message.text(), nil
		case "tool":
			results = append(results, message.text())
		}
	}
	return question, results
}

// findRefund returns the arguments for the tool refund, or an empty text if the customer has named nothing they ordered.
func findRefund(question string, orders string) string {
	var known []orderOfCustomer
	if json.Unmarshal([]byte(orders), &known) != nil {
		return ""
	}
	said := strings.ToLower(question)
	for _, order := range known {
		var named []string
		for _, item := range order.Items {
			if strings.Contains(said, strings.ToLower(item.Name)) {
				named = append(named, item.Name)
			}
		}
		if len(named) == 0 {
			continue
		}
		problem := "missing"
		if strings.Contains(said, "cold") {
			problem = "cold"
		}
		arguments, _ := json.Marshal(map[string]any{ // these values can always be written as JSON
			"order_number": order.Number, "items": named, "problem": problem, "words": question,
		})
		return string(arguments)
	}
	return ""
}

func sayResult(result string) string {
	var refund refundResult
	if json.Unmarshal([]byte(result), &refund) != nil { // a problem is said in words
		return "I am sorry, that is not possible. " + result
	}
	return fmt.Sprintf("Your refund of %s: %s. %s", refund.Amount, refund.Refund, refund.Rule)
}
