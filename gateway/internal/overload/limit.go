// Package overload protects the gateway from more work than it can do. A quick "no" is better than a timeout for everyone.
package overload

import "sync"

// Limit hands out a fixed amount of something, such as places for requests or bytes of memory, and takes it back.
type Limit struct {
	lock sync.Mutex
	most int64
	used int64
}

// NewLimit returns a limit of which nothing is used.
func NewLimit(most int64) *Limit {
	return &Limit{most: most}
}

// Take asks for an amount. If there is not enough left it says no at once, because waiting would only make a queue.
// Whoever got it must call giveBack in the end. Calling it twice does no harm.
func (limit *Limit) Take(amount int64) (giveBack func(), isTaken bool) {
	limit.lock.Lock()
	defer limit.lock.Unlock()
	if limit.used+amount > limit.most {
		return nil, false
	}
	limit.used += amount
	return sync.OnceFunc(func() {
		limit.lock.Lock()
		defer limit.lock.Unlock()
		limit.used -= amount
	}), true
}

// Used returns how much is taken at the moment.
func (limit *Limit) Used() int64 {
	limit.lock.Lock()
	defer limit.lock.Unlock()
	return limit.used
}
