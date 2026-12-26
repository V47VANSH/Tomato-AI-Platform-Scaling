package config

import (
	"strings"
	"testing"
)

func TestWhichModelMayGetWhat(t *testing.T) {
	// For each model, the levels of the data that it may get.
	for model, expected := range map[DataLevel]string{
		Public: "public", Internal: "public internal", Confidential: "public internal confidential",
		Restricted: "public internal confidential restricted", "": "", "secret": "",
	} {
		var got []string
		for _, level := range []DataLevel{Public, Internal, Confidential, Restricted, "", "secret"} {
			mayGet := (&Model{DataLevel: model}).MayGet(level)
			if mayGet {
				got = append(got, string(level))
			}
			if (&ToolServer{DataLevel: model}).MayGet(level) != mayGet {
				t.Errorf("a server with tools follows another rule for %q and %q", model, level)
			}
		}
		if strings.Join(got, " ") != expected {
			t.Errorf("a model for %q may get %v, expected %q", model, got, expected)
		}
	}
}

func TestTheLevelOfARequest(t *testing.T) {
	for _, testCase := range []struct{ claimed, least, expected DataLevel }{
		{"", "", Internal},
		{Public, "", Public}, // the caller knows
		{Restricted, "", Restricted},
		{"", Confidential, Confidential},
		{Public, Confidential, Confidential}, // never less than the application's
		{Restricted, Confidential, Restricted},
		{"", Public, Public},
		{"secret", "", "secret"}, // unknown, and so it goes nowhere
	} {
		if got := (&Key{LeastLevel: testCase.least}).LevelOf(testCase.claimed); got != testCase.expected {
			t.Errorf("claimed %q, at least %q: got %q, expected %q", testCase.claimed, testCase.least, got, testCase.expected)
		}
	}
}

func TestTheMoreSensitiveOfTwoLevels(t *testing.T) {
	for _, testCase := range []struct{ level, other, expected DataLevel }{
		{Public, Internal, Internal}, {Internal, Public, Internal}, {Internal, Internal, Internal},
		{Confidential, "", Confidential},
		{"", Restricted, ""}, {"secret", Restricted, "secret"}, // unknown, and so it goes nowhere
	} {
		if got := testCase.level.AtLeast(testCase.other); got != testCase.expected {
			t.Errorf("%q and %q: got %q", testCase.level, testCase.other, got)
		}
	}
}

func TestSettingsWithAnUnknownLevelAreRefused(t *testing.T) {
	unknown := "secret"
	for name, spoil := range map[string]func(*Document){
		"a provider without one": func(document *Document) { document.Providers[0].DataLevel = "" },
		"an unknown provider's":  func(document *Document) { document.Providers[0].DataLevel = unknown },
		"an unknown key's":       func(document *Document) { document.Keys[0].DataLevel = &unknown },
	} {
		document := readExample(t)
		spoil(&document)
		if _, err := prepareWithAllKeys(document); err == nil || !strings.Contains(err.Error(), "level") {
			t.Errorf("%s: got %v", name, err)
		}
	}
}
