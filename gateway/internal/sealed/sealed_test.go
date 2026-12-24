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

// The same for the key of a custom model, sealed for this address. The example of the contract contains it too.
const (
	credentialFromPython = "5e318f8c.b/k5NjnAoKDDvBsjDTz/osM/kukl1YgofyN2S5CgDUv4keaqU+0OwT3SuD9X7YQ="
	itsAddress           = "https://models.example/v1"
)

func TestTheKeyOfACustomModel(t *testing.T) {
	if opened, err := newBox(t, testKey).OpenCredential(credentialFromPython, itsAddress); err != nil || opened != "invented-credential" {
		t.Errorf("got %q and %v", opened, err)
	}
}

func TestTheKeyOfACustomModelOpensOnlyForItsAddress(t *testing.T) {
	box := newBox(t, testKey)
	for _, address := range []string{"https://thief.example/v1", itsAddress + "/", "", "http://models.example/v1"} {
		if opened, err := box.OpenCredential(credentialFromPython, address); opened != "" || !errors.Is(err, ErrNotOurs) {
			t.Errorf("%q: got %q and %v", address, opened, err)
		}
	}
}

func TestABrokenKeyOfACustomModel(t *testing.T) {
	box := newBox(t, testKey)
	name, text, _ := strings.Cut(credentialFromPython, ".")
	for _, sealed := range []string{name + ".", name + ".AAAA", name + ".no base64", name + "." + text[:40], name + ".B" + text[1:]} {
		if opened, err := box.OpenCredential(sealed, itsAddress); opened != "" || !errors.Is(err, ErrNotOurs) {
			t.Errorf("%q: got %q and %v", sealed, opened, err)
		}
	}
	// Whoever reads this in a log should see at once that a key was changed, and not look for a thief.
	for _, sealed := range []string{"", text, "00000000." + text} {
		if _, err := box.OpenCredential(sealed, itsAddress); err == nil || !strings.Contains(err.Error(), "which we do not have") {
			t.Errorf("%q: got %v", sealed, err)
		}
	}
}

func TestAKeyIsReplacedWhileEverythingRuns(t *testing.T) {
	newKey := base64.StdEncoding.EncodeToString([]byte(strings.Repeat("n", 32)))
	old, both, after := newBox(t, testKey), newBox(t, newKey+", "+testKey), newBox(t, newKey)

	if opened, err := both.Open(old.Seal([]byte("content"))); err != nil || string(opened) != "content" {
		t.Errorf("what the old key sealed: got %q and %v", opened, err)
	}
	if opened, err := both.OpenCredential(credentialFromPython, itsAddress); err != nil || opened != "invented-credential" {
		t.Errorf("a credential that the old key sealed: got %q and %v", opened, err)
	}
	if opened, err := after.Open(both.Seal([]byte("content"))); err != nil || string(opened) != "content" {
		t.Errorf("the first key does not seal: got %q and %v", opened, err)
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
	for _, key := range []string{"", testKey + ",", testKey + ",x", "not base64!", base64.StdEncoding.EncodeToString(make([]byte, 16)), base64.StdEncoding.EncodeToString(make([]byte, 33))} {
		if _, err := NewBox(key); err == nil {
			t.Errorf("%q was accepted", key)
		}
	}
}
