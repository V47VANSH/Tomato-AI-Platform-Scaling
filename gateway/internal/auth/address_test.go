package auth

import (
	"net/http"
	"net/http/httptest"
	"net/netip"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

func TestWhereACallComesFrom(t *testing.T) {
	const direct = "192.0.2.1"
	cases := []struct {
		name          string
		isBehindProxy bool
		forwarded     []string
		expected      string
	}{
		{"no proxy", false, nil, direct},
		{"no proxy, and the caller invents a header", false, []string{"203.0.113.7"}, direct},
		{"our proxy", true, []string{"203.0.113.7"}, "203.0.113.7"},
		{"our proxy, and the caller invents one before it", true, []string{"1.1.1.1, 203.0.113.7"}, "203.0.113.7"},
		{"the same as two headers", true, []string{"1.1.1.1", "203.0.113.7"}, "203.0.113.7"},
		{"IPv6", true, []string{"2001:db8::1"}, "2001:db8::1"},
		{"our proxy says nothing", true, nil, direct},
		{"nonsense", true, []string{"203.0.113.7, unknown"}, direct},
	}
	for _, testCase := range cases {
		request := httptest.NewRequest("POST", "/api/eval/team", nil)
		request.Header["X-Forwarded-For"] = testCase.forwarded
		if got := FindAddress(request, testCase.isBehindProxy).String(); got != testCase.expected {
			t.Errorf("%s: got %q", testCase.name, got)
		}
	}
}

func TestAKeyWorksOnlyFromItsNetworks(t *testing.T) {
	ofOffice := func(key *config.KeyDocument, _ []config.RoleDocument) {
		key.Networks = []netip.Prefix{netip.MustParsePrefix("203.0.113.0/24"), netip.MustParsePrefix("2001:db8::/32")}
	}
	anywhere := func(key *config.KeyDocument, _ []config.RoleDocument) { key.Networks = nil }
	cases := []struct {
		name   string
		change func(*config.KeyDocument, []config.RoleDocument)
		from   netip.Addr
		works  bool
	}{
		{"from the office", ofOffice, netip.MustParseAddr("203.0.113.77"), true},
		{"with IPv6", ofOffice, netip.MustParseAddr("2001:db8::7"), true},
		{"from outside", ofOffice, netip.MustParseAddr("198.51.100.1"), false},
		{"nobody knows from where", ofOffice, netip.Addr{}, false},
		{"without networks", anywhere, netip.MustParseAddr("198.51.100.1"), true},
	}
	for _, testCase := range cases {
		proof := Proof{Authorization: "Bearer " + goodKey, From: testCase.from}
		_, problem := Check(t.Context(), withKey(t, testCase.change), proof, noon)
		if works := problem == nil; works != testCase.works {
			t.Errorf("%s: got %v", testCase.name, problem)
		}
		if problem != nil && problem.Status != http.StatusForbidden {
			t.Errorf("%s: the status is %d", testCase.name, problem.Status)
		}
	}
}
