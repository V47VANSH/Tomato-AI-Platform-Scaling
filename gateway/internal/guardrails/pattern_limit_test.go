package guardrails

import (
	"fmt"
	"regexp/syntax"
	"strings"
	"testing"
)

func TestThePartsOfAPattern(t *testing.T) {
	for text, expected := range map[string]int{
		"":                 1,
		"abc":              3,
		"(ab){3}":          6,
		"a{2,5}":           5,
		"a{7,}":            7,
		"a{0}":             1,
		"(a{10}b){20}":     220,
		"^[a-z]{1,200}$":   402, // a group has a first and a last letter
		"a|bcd":            4,
		"(a{1,1000}){0,1}": 1000,
	} {
		pattern, err := syntax.Parse(text, syntax.Perl)
		if err != nil {
			t.Fatal(err)
		}
		if parts := partsOf(pattern); parts != expected {
			t.Errorf("%q has %d parts, not %d", text, parts, expected)
		}
	}
}

func TestAllPatternsOfASchemaCountTogether(t *testing.T) {
	compileAll := func(number int) error {
		patterns := &patternLimit{}
		for range number {
			if _, err := patterns.compile("a{1,1000}"); err != nil {
				return err
			}
		}
		return nil
	}
	if err := compileAll(mostPatternParts / 1000); err != nil {
		t.Errorf("at the limit: %v", err)
	}
	if err := compileAll(mostPatternParts/1000 + 1); err != errLargePatterns {
		t.Errorf("above the limit: %v", err)
	}
}

// An honest schema with many fields must pass.
func TestAHundredFieldsWithPatternsAreFine(t *testing.T) {
	var fields strings.Builder
	for number := range 100 {
		fmt.Fprintf(&fields, `"field%d":{"type":"string","pattern":"^[A-Z]{2}[0-9]{1,10}$"},`, number)
	}
	format := readFormat(t, demandSchema(t, `{"properties":{`+fields.String()+`"last":{"pattern":"^\\d+$"}}}`))
	if problems := check(t, format, `{"field1":"AB12","last":"5"}`); problems != nil {
		t.Errorf("got %q", problems)
	}
	if problems := check(t, format, `{"field1":"A","last":"five"}`); len(problems) != 2 {
		t.Errorf("got %q", problems)
	}
}
