// Package limits decides whether a team may send one more request, and counts what it used.
//
// Two steps belong together. Admit reserves what a request will probably cost, before it goes to a provider. Settle
// replaces this with the real cost afterwards. Without the reservation, fifty requests at the same moment would all see
// the same free budget (docs/decisions/0006).
package limits

// Amount is what a request uses, or what is left.
type Amount struct {
	MicroRupees int64 // ₹1 is 1,000,000. A whole number, because amounts with a point are rounded differently each time
	Tokens      int64 // of question and answer together
}

const perMillion = 1_000_000

// Cost works out the price of a request in micro-rupees, rounded to the nearest one. The prices are for a million tokens.
func Cost(inputTokens, outputTokens int, inputPrice, outputPrice int64) int64 {
	together := int64(inputTokens)*inputPrice + int64(outputTokens)*outputPrice
	return (together + perMillion/2) / perMillion
}
