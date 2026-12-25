package chat

import (
	"net/http"
	"slices"
	"strings"
)

// Call is a request to a web service that is no model, such as a search or a map (docs/decisions/0049). We do not know its
// format, so it travels as it came.
type Call struct {
	Method      string
	Rest        string // what follows the approved path, already escaped. Often empty
	Query       string // without the question mark
	ContentType string
	Accept      string // which formats the caller can read
	Body        []byte
}

// Reply is what the web service said.
type Reply struct {
	Status      int
	ContentType string
	Body        []byte
}

// ApprovedCall is what a second person has allowed: "POST /search", or "GET /places/" for everything below that path.
type ApprovedCall struct {
	Method, Path string
}

var methods = []string{http.MethodGet, http.MethodPost, http.MethodPut, http.MethodPatch, http.MethodDelete}

// ReadApprovedCall returns false for anything that does not look like "POST /search".
func ReadApprovedCall(text string) (ApprovedCall, bool) {
	method, path, _ := strings.Cut(text, " ")
	isGood := slices.Contains(methods, method) && strings.HasPrefix(path, "/") && !strings.ContainsAny(path, " ?#")
	return ApprovedCall{Method: method, Path: path}, isGood
}

// Allows says whether a caller may send this.
func (approved ApprovedCall) Allows(call Call) bool {
	hasFolder := strings.HasSuffix(approved.Path, "/")
	return call.Method == approved.Method && (call.Rest == "" || hasFolder)
}
