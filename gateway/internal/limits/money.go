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
	Requests    int64 // 1, or 0 for one that a request of somebody else has caused
}

func (amount Amount) plus(other Amount) Amount {
	return Amount{
		MicroRupees: amount.MicroRupees + other.MicroRupees, Tokens: amount.Tokens + other.Tokens, Requests: amount.Requests + other.Requests,
	}
}

func (amount Amount) negative() Amount {
	return Amount{MicroRupees: -amount.MicroRupees, Tokens: -amount.Tokens, Requests: -amount.Requests}
}

const perMillion = 1_000_000

// Tokens are some tokens that have the same price.
type Tokens struct {
	Count int
	Price int64 // of a million, in micro-rupees
}

// Cost works out the price of a request in micro-rupees, rounded to the nearest one. It rounds once, at the end.
func Cost(parts ...Tokens) int64 {
	together := int64(0)
	for _, part := range parts {
		together += int64(part.Count) * part.Price
	}
	return (together + perMillion/2) / perMillion
}
