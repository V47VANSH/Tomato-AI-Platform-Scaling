package sealed

import (
	"bytes"
	"encoding/base64"
	"errors"
	"strings"
	"testing"
)

// An invented key: 32 times the letter k.
var testKey = base64.StdEncoding.EncodeToString([]byte(strings.Repeat("k", 32)))

func newBox(t *testing.T, key string) *Box {
	t.Helper()
	box, err := NewBox(key)
	if err != nil {
		t.Fatal(err)
	}
	return box
}

func TestWhatIsSealedCanBeOpened(t *testing.T) {
	box := newBox(t, testKey)
	for _, content := range []string{"", "x", strings.Repeat("settings ", 1000)} {
		sealed := box.Seal([]byte(content))
		if len(content) > 1 && bytes.Contains(sealed, []byte(content)) {
			t.Error("the content can be read")
		}
		if opened, err := box.Open(sealed); err != nil || string(opened) != content {
			t.Errorf("got %q and %v", opened, err)
		}
	}
}

func TestTheSameContentLooksDifferentEveryTime(t *testing.T) {
	box := newBox(t, testKey)
	if bytes.Equal(box.Seal([]byte("x")), box.Seal([]byte("x"))) {
		t.Error("both are equal")
	}
}

// Sealed by the control plane's sealing.py with testKey, so that both sides are known to agree.
const fromPython = "dG9tYXRvLXNldHRpbmdzLTFIn691Je3acqU+FaHGCEm1Tg8wDAqnuor8o/R+iwk3zifOJ4WVcvfN"

func TestTheControlPlanesSealIsUnderstood(t *testing.T) {
	sealed, err := base64.StdEncoding.DecodeString(fromPython)
	if err != nil {
		t.Fatal(err)
	}
	if opened, err := newBox(t, testKey).Open(sealed); err != nil || string(opened) != `{"format":1}` {
		t.Errorf("got %q and %v", opened, err)
	}
}

func TestEveryChangeIsNoticed(t *testing.T) {
	box := newBox(t, testKey)
	sealed := box.Seal([]byte("content"))
	for position := range sealed {
		changed := bytes.Clone(sealed)
		changed[position] ^= 1 // turns one bit around
		if _, err := box.Open(changed); !errors.Is(err, ErrNotOurs) {
			t.Errorf("a change at %d: %v", position, err)
		}
	}
	for length := range sealed {
		if _, err := box.Open(sealed[:length]); !errors.Is(err, ErrNotOurs) {
			t.Errorf("cut after %d: %v", length, err)
		}
	}
	other := newBox(t, base64.StdEncoding.EncodeToString([]byte(strings.Repeat("o", 32))))
	if _, err := other.Open(sealed); !errors.Is(err, ErrNotOurs) {
		t.Errorf("another key: %v", err)
	}
}

func TestWrongKeys(t *testing.T) {
	for _, key := range []string{"", "not base64!", base64.StdEncoding.EncodeToString(make([]byte, 16)), base64.StdEncoding.EncodeToString(make([]byte, 33))} {
		if _, err := NewBox(key); err == nil {
			t.Errorf("%q was accepted", key)
		}
	}
}
