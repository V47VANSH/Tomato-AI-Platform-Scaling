package guardrails

import "regexp"

// The ways to write a phone number. Each stands for one habit, so that a wrong one can be found and changed alone.
//
// Not every row of ten digits is one: "add 75 82 59 12 53" has ten digits too, and a model cannot add what it cannot see.
var phoneShapes = []*regexp.Regexp{
	// +91 98765 43210, 0091-9876543210, +91 (98765) 43210   India, with its country in front: any grouping
	regexp.MustCompile(`(?:\+|\b00)91(?:[ .()-]{0,2}\d){10}`),
	// +1 (415) 555-2671, +447911123456   any other country. A plus sign in front of so many digits is nothing else
	regexp.MustCompile(`\+[1-9](?:[ .()-]{0,2}\d){7,14}`),
	// 9876543210, 919876543210, 09876543210, 91-98765 43210, 98765-43210   a mobile number in India
	regexp.MustCompile(`(?:91[ .-]?|0[ -]?)?[6-9]\d{4}[ .-]?\d{5}`),
	// 987 654 3210, 987-654-3210, (415) 555-2671, 415.555.2671   as in North America
	regexp.MustCompile(`(?:\(\d{3}\) ?|(?:91[ .-]|0)?[2-9]\d{2}[ .-])\d{3}[ .-]\d{4}`),
	// 9876 543 210, 9876-543210   two rarer groupings
	regexp.MustCompile(`(?:91[ .-]|0)?[6-9]\d{3}[ .-]\d{3}[ .-]?\d{3}`),
	// 9 8 7 6 5 4 3 2 1 0, 9-8-7-6-5-4-3-2-1-0   spelled out, perhaps to get past a filter
	regexp.MustCompile(`[6-9](?:[ .-]\d){9}`),
	// 022-23456789, 080 2345 6789, 0522-2345678   a landline in India: 0, then ten digits
	regexp.MustCompile(`0[1-8]\d{1,3}[ -]\d{3,4}[ -]?\d{3,4}`),
}

const digitsOfLandline = 11

// tenDigits could be anything: an order, an amount, or an invented number such as 1234567890. A word decides.
var tenDigits = regexp.MustCompile(`\d{10}|\d{5}[ -]\d{5}`)

// phoneWords match "phone", "Mobile no.", "phone_number", "call me", and not "tell" or "recall". Then the same in Hindi.
var phoneWords = regexp.MustCompile(`(?i)(?:^|[^a-z])(?:phone|telephone|mobile|whatsapp|contact|(?:call|tel|cell|mob|ph|sms)(?:[^a-z]|$))|` + phoneWordsInHindi)

// phoneWordsInHindi: phone, whose first letter can have a dot, in one sign or in two; mobile; the official word for phone;
// contact; the many ways to write WhatsApp; SMS; and "call", which is also the end of "protocol".
const phoneWordsInHindi = `फ\x{093C}?ोन|\x{095E}ोन|मोबा[इई]ल|दूरभाष|(?:सं|सम्)पर्क|(?:व्हा|व्हॉ|वॉ|वा)ट्स|एसएमएस|(?:^|[^\p{L}\p{M}])कॉल`

func findPhones(text string, rows []span) []span {
	var found []span
	for number, shape := range phoneShapes {
		isLandline := number == len(phoneShapes)-1
		for _, candidate := range findAlone(text, rows, shape) {
			if isLandline && countDigits(text[candidate.start:candidate.end]) != digitsOfLandline {
				continue
			}
			found = append(found, candidate)
		}
	}
	for _, candidate := range findAlone(text, rows, tenDigits) {
		if hasWordNear(text, candidate, phoneWords) {
			found = append(found, candidate)
		}
	}
	return found
}
