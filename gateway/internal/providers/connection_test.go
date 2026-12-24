package providers

import (
	"net/http"
	"testing"
	"time"
)

// These numbers come from docs/architecture-v3.md or have a reason beside them. A change should be a decision, not a slip.
func TestTheConnectionSettings(t *testing.T) {
	transport := NewClient().Transport.(*http.Transport) // the type behind the interface. A wrong one would panic
	if longestConnect != 2*time.Second || transport.TLSHandshakeTimeout != longestConnect {
		t.Errorf("connecting may take %s, and the encryption %s", longestConnect, transport.TLSHandshakeTimeout)
	}
	if transport.IdleConnTimeout != 90*time.Second {
		t.Errorf("a free connection stays for %s", transport.IdleConnTimeout)
	}
	if transport.MaxIdleConnsPerHost < 500 || // as many as a gateway accepts at once
		transport.MaxIdleConns < transport.MaxIdleConnsPerHost {
		t.Errorf("%d free connections for one provider, %d together", transport.MaxIdleConnsPerHost, transport.MaxIdleConns)
	}
}

func TestTheConnectionOfCustomModels(t *testing.T) {
	usual, careful := NewClient().Transport.(*http.Transport), NewClientForCustomModels(false).Transport.(*http.Transport)
	if usual.Proxy == nil || careful.Proxy != nil {
		t.Error("a proxy would look up the name of a custom model itself, and we would not see its address")
	}
	if careful.MaxIdleConnsPerHost != usual.MaxIdleConnsPerHost || careful.TLSHandshakeTimeout != usual.TLSHandshakeTimeout {
		t.Error("the other settings are not the same")
	}
}
