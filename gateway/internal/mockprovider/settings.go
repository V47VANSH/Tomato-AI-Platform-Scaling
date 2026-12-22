package mockprovider

import (
	"fmt"
	"time"
)

// Settings are chosen when the program starts and never change while it runs.
//
// Names that begin with a capital letter, such as Settings, can be used by other packages. Names that begin with a
// small letter can be used only inside this folder.
type Settings struct {
	// Address is where the server listens. 127.0.0.1 means that only this computer can reach it.
	Address string

	// FirstWordDelay is the time between receiving a request and sending the first word.
	FirstWordDelay time.Duration

	// WordDelay is the time between one word and the next.
	WordDelay time.Duration
}

const (
	defaultAddress        = "127.0.0.1:8900"
	defaultFirstWordDelay = 200 * time.Millisecond
	defaultWordDelay      = 20 * time.Millisecond
)

// ReadSettings reads the environment and uses a default for everything that is not set.
//
// It receives the function that reads one variable instead of calling os.Getenv itself. A test can then pass its own
// function and leave the real environment alone.
//
// Go functions return their errors, where Python would raise an exception. The caller checks the second value.
func ReadSettings(getenv func(name string) string) (Settings, error) {
	settings := Settings{
		Address:        defaultAddress,
		FirstWordDelay: defaultFirstWordDelay,
		WordDelay:      defaultWordDelay,
	}

	if address := getenv("MOCK_PROVIDER_ADDRESS"); address != "" {
		settings.Address = address
	}

	var err error
	settings.FirstWordDelay, err = readDelay(getenv, "MOCK_PROVIDER_FIRST_WORD_DELAY", defaultFirstWordDelay)
	if err != nil {
		return Settings{}, err
	}
	settings.WordDelay, err = readDelay(getenv, "MOCK_PROVIDER_WORD_DELAY", defaultWordDelay)
	if err != nil {
		return Settings{}, err
	}
	return settings, nil
}

// readDelay reads a time such as "200ms" or "1.5s".
func readDelay(getenv func(name string) string, name string, defaultDelay time.Duration) (time.Duration, error) {
	text := getenv(name)
	if text == "" {
		return defaultDelay, nil
	}

	delay, err := time.ParseDuration(text)
	if err != nil {
		// %w keeps the original error inside the new one, like "raise ... from error" in Python.
		return 0, fmt.Errorf("%s must be a time such as 200ms: %w", name, err)
	}
	if delay < 0 {
		return 0, fmt.Errorf("%s must not be negative, but is %s", name, text)
	}
	return delay, nil
}
