package auth

import (
	"net/http"
	"net/netip"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// Proof is what a call brings with it so that we know who it is.
type Proof struct {
	Authorization string     // the header
	From          netip.Addr // see FindAddress
}

// ReadProof is for calls whose key is in the usual header.
func ReadProof(request *http.Request, isBehindProxy bool) Proof {
	return Proof{Authorization: request.Header.Get("Authorization"), From: FindAddress(request, isBehindProxy)}
}

// FindAddress returns the address that a call came from. isBehindProxy: every call comes through our own proxy, so what it
// writes into a header can be trusted.
func FindAddress(request *http.Request, isBehindProxy bool) netip.Addr {
	if isBehindProxy {
		// "X-Forwarded-For: 1.2.3.4, 203.0.113.7". Every proxy adds the address it saw at the end, so only the last one
		// is from our own proxy. The caller may have invented those before it.
		all := strings.Join(request.Header.Values("X-Forwarded-For"), ",")
		if last, err := netip.ParseAddr(strings.TrimSpace(all[strings.LastIndex(all, ",")+1:])); err == nil {
			return last.Unmap()
		}
	}
	from, _ := netip.ParseAddrPort(request.RemoteAddr) // Go itself wrote it, so it has the right form
	return from.Addr().Unmap()                         // "::ffff:192.0.2.1" is the same as "192.0.2.1"
}

// checkNetwork refuses a key that is used from somewhere else than its application said. So a stolen key is of no use
// outside. The answer names the address, because whoever sets this up needs it, and a thief knows it anyway.
func checkNetwork(key *config.Key, from netip.Addr) *chat.Error {
	if key.WorksFrom(from) {
		return nil
	}
	return chat.PermissionDenied("This API key does not work from the address " + from.String() + ".")
}
