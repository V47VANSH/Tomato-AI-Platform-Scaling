package guardrails

import (
	"errors"
	"regexp"
	"regexp/syntax"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

// mostPatternParts is for all patterns of a schema together. "^[a-z]{1,200}$" has 402 parts.
const mostPatternParts = 20_000

var errLargePatterns = errors.New("the patterns of the schema are too large")

// patternLimit counts the parts of all patterns in one schema. A pattern is short to write and large in memory:
// "(a{1,1000})" becomes a thousand parts. Three hundred of them fit into 8 KB, and took 280 MB.
type patternLimit struct {
	parts int
}

// compile is what the library calls for each pattern. It counts before the pattern takes any memory.
func (patterns *patternLimit) compile(text string) (jsonschema.Regexp, error) {
	pattern, err := syntax.Parse(text, syntax.Perl)
	if err != nil {
		return nil, err
	}
	patterns.parts += partsOf(pattern)
	if patterns.parts > mostPatternParts {
		return nil, errLargePatterns
	}
	return regexp.Compile(text)
}

// partsOf returns how large a pattern becomes when its repetitions are written out: 6 for "(ab){3}".
func partsOf(pattern *syntax.Regexp) int {
	parts := len(pattern.Rune) // letters, or the borders of a group such as [a-z]
	for _, inner := range pattern.Sub {
		parts += partsOf(inner)
	}
	parts = max(parts, 1) // "." and "^" have neither letters nor anything inside
	if pattern.Op == syntax.OpRepeat {
		parts *= max(pattern.Min, pattern.Max, 1) // Max is -1 for "at least"
	}
	return parts
}
