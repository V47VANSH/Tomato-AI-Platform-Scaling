package mockprovider

import (
	"strings"
	"testing"
	"time"
)

// environment returns a pretend os.Getenv that knows only the given variables.
func environment(variables map[string]string) func(string) string {
	return func(name string) string {
		return variables[name] // a missing name gives "", exactly as os.Getenv does
	}
}

func TestSettingsHaveDefaults(t *testing.T) {
	settings, err := ReadSettings(environment(nil))
	if err != nil {
		t.Fatalf("reading the defaults failed: %v", err)
	}

	expected := Settings{Address: "127.0.0.1:8900", FirstWordDelay: 200 * time.Millisecond, WordDelay: 20 * time.Millisecond}
	if settings != expected {
		t.Errorf("got %+v, expected %+v", settings, expected)
	}
}

func TestSettingsComeFromTheEnvironment(t *testing.T) {
	settings, err := ReadSettings(environment(map[string]string{
		"MOCK_PROVIDER_ADDRESS":          "0.0.0.0:9000",
		"MOCK_PROVIDER_FIRST_WORD_DELAY": "1.5s",
		"MOCK_PROVIDER_WORD_DELAY":       "0s",
	}))
	if err != nil {
		t.Fatalf("reading the settings failed: %v", err)
	}

	expected := Settings{Address: "0.0.0.0:9000", FirstWordDelay: 1500 * time.Millisecond, WordDelay: 0}
	if settings != expected {
		t.Errorf("got %+v, expected %+v", settings, expected)
	}
}

// Many Go tests are a list of cases and one loop, like pytest.mark.parametrize.
func TestWrongDelaysAreRefused(t *testing.T) {
	cases := []struct {
		variable string
		value    string
	}{
		{variable: "MOCK_PROVIDER_FIRST_WORD_DELAY", value: "200"}, // no unit
		{variable: "MOCK_PROVIDER_FIRST_WORD_DELAY", value: "-1s"},
		{variable: "MOCK_PROVIDER_WORD_DELAY", value: "soon"},
	}

	for _, testCase := range cases {
		t.Run(testCase.variable+"="+testCase.value, func(t *testing.T) {
			_, err := ReadSettings(environment(map[string]string{testCase.variable: testCase.value}))
			if err == nil {
				t.Fatal("the setting was accepted")
			}
			if !strings.Contains(err.Error(), testCase.variable) {
				t.Errorf("the error does not name the setting: %v", err)
			}
		})
	}
}
