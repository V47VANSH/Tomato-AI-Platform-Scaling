package providers

import (
	"errors"
	"net/netip"
	"slices"
)

var errNotPublic = errors.New("this address is not on the public internet, so we do not connect")

// publicIPv6 is the only part of IPv6 that the public internet uses so far.
var publicIPv6 = netip.MustParsePrefix("2000::/3")

// reserved are blocks that look public and are not, from the lists of IANA, who gives out all addresses.
var reserved = []netip.Prefix{
	netip.MustParsePrefix("0.0.0.0/8"),
	netip.MustParsePrefix("100.64.0.0/10"), // inside the network of a provider. One cloud hands out its keys here
	netip.MustParsePrefix("192.0.0.0/24"),
	netip.MustParsePrefix("192.0.2.0/24"),
	netip.MustParsePrefix("192.88.99.0/24"),
	netip.MustParsePrefix("198.18.0.0/15"),
	netip.MustParsePrefix("198.51.100.0/24"),
	netip.MustParsePrefix("203.0.113.0/24"),
	netip.MustParsePrefix("240.0.0.0/4"),
	netip.MustParsePrefix("2001::/23"),
	netip.MustParsePrefix("2001:db8::/32"),
	netip.MustParsePrefix("2002::/16"), // has an IPv4 address inside, and that could be a private one
	netip.MustParsePrefix("3fff::/20"),
}

// mayConnect says whether a custom model may be at this address. Somebody typed it in, and it could point at our own
// database, or at 169.254.169.254, where clouds hand out their keys (docs/decisions/0011).
//
// The control plane follows the same rule when an address is saved. Both are tested with
// contracts/custom-model-addresses.json.
func mayConnect(address netip.Addr, allowsPrivate bool) bool {
	address = address.Unmap() // ::ffff:10.0.0.1 is only another way to write 10.0.0.1
	if address.IsLoopback() || address.IsPrivate() {
		return allowsPrivate
	}
	if address.Is6() && !publicIPv6.Contains(address) {
		return false
	}
	isReserved := slices.ContainsFunc(reserved, func(block netip.Prefix) bool { return block.Contains(address) })
	return address.IsGlobalUnicast() && !isReserved
}
