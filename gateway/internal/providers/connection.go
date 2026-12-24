package providers

import (
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"syscall"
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

// NewClient makes the HTTP client that all built-in providers share. It keeps connections open and reuses them.
func NewClient() *http.Client {
	return newClient(&net.Dialer{Timeout: longestConnect}, http.ProxyFromEnvironment)
}

// NewClientForCustomModels makes a client that only connects to the public internet. allowsPrivate is for development: a
// model on this computer or in its network is allowed too.
func NewClientForCustomModels(allowsPrivate bool) *http.Client {
	dialer := &net.Dialer{Timeout: longestConnect}
	// Go calls Control when it has looked up the name and is about to connect. So we check the address that is really used.
	// Looking the name up ourselves before would not be enough: the second answer can be another one.
	dialer.Control = func(_, target string, _ syscall.RawConn) error { return checkTarget(target, allowsPrivate) }
	// No proxy: it would look up the name itself, and we would only see the address of the proxy.
	return newClient(dialer, nil)
}

// checkTarget gets an address with its port, such as 104.18.7.192:443. Go has looked up the name already.
func checkTarget(target string, allowsPrivate bool) error {
	address, err := netip.ParseAddrPort(target)
	if err != nil || !mayConnect(address.Addr(), allowsPrivate) {
		return errNotPublic
	}
	return nil
}

func newClient(dialer *net.Dialer, proxy func(*http.Request) (*url.URL, error)) *http.Client {
	return &http.Client{
		Transport: &http.Transport{
			Proxy:               proxy,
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
