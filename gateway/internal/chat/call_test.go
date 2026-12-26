package chat

import "testing"

// A second person has approved one address. Nobody may reach another one with it.
func TestWhatAnApprovedCallAllows(t *testing.T) {
	for _, test := range []struct {
		approved, method, rest string
		isAllowed              bool
	}{
		{"POST /search", "POST", "", true},
		{"POST /search", "GET", "", false},
		{"POST /search", "POST", "/all", false},
		{"GET /places/", "GET", "", true},
		{"GET /places/", "GET", "42/photos", true},
		{"GET /places/", "DELETE", "42", false},
	} {
		approved, isGood := ReadApprovedCall(test.approved)
		if !isGood || approved.Allows(Call{Method: test.method, Rest: test.rest}) != test.isAllowed {
			t.Errorf("%s with %s %q: expected %v", test.approved, test.method, test.rest, test.isAllowed)
		}
	}
	for _, text := range []string{"", "POST", "POST search", "post /search", "TRACE /search", "/search", "GET /a b", "GET /a?b=1", "GET /a#b"} {
		if _, isGood := ReadApprovedCall(text); isGood {
			t.Errorf("%q is no approved call", text)
		}
	}
}
