package providers

import (
	"net"
	"net/http"
	"time"
)

const (
	longestConnect = 2 * time.Second // for the network and, separately, for the encryption
	idleConnection = 90 * time.Second

	// Go keeps only 2 free connections to one address unless told otherwise. With 50 callers, 48 of them would then pay
	// for a new connection and its encryption on every request. A gateway accepts 500 requests at once, and all of them may
	// go to one provider.
	freeConnectionsToOneProvider = 512
	freeConnectionsTogether      = 1024
)

// NewClient makes the HTTP client that all providers share. It keeps connections open and reuses them.
func NewClient() *http.Client {
	dialer := &net.Dialer{Timeout: longestConnect}
	return &http.Client{
		Transport: &http.Transport{
			Proxy:               http.ProxyFromEnvironment,
			DialContext:         dialer.DialContext,
			TLSHandshakeTimeout: longestConnect,
			ForceAttemptHTTP2:   true, // several requests over one connection, where the provider can do it
			MaxIdleConns:        freeConnectionsTogether,
			MaxIdleConnsPerHost: freeConnectionsToOneProvider,
			IdleConnTimeout:     idleConnection,
		},
		// Never follow a redirect. It would send the question, and perhaps our key, to an address nobody has checked.
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
}
