package overload

import "sync"

// Shares gives every name the same number of places. A name is a team or a model, so that one team's runaway loop, or
// one slow model, cannot take all places of the gateway.
type Shares struct {
	lock sync.Mutex
	most int
	used map[string]int
}

// NewShares returns shares of which nothing is used.
func NewShares(most int) *Shares {
	return &Shares{most: most, used: map[string]int{}}
}

// Take asks for one place, by the same rules as Limit.Take.
func (shares *Shares) Take(name string) (giveBack func(), isTaken bool) {
	shares.lock.Lock()
	defer shares.lock.Unlock()
	if shares.used[name] >= shares.most {
		return nil, false
	}
	shares.used[name]++
	return sync.OnceFunc(func() { shares.giveBack(name) }), true
}

func (shares *Shares) giveBack(name string) {
	shares.lock.Lock()
	defer shares.lock.Unlock()
	shares.used[name]--
	if shares.used[name] == 0 {
		delete(shares.used, name) // otherwise every test team would stay in memory for ever
	}
}
