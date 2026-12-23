package config

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json/v2"
	"errors"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/sealed"
)

// copiesFor makes copies whose Redis holds the given content. nil means that Redis is down.
func copiesFor(t *testing.T, inRedis []byte) Copies {
	t.Helper()
	box, err := sealed.NewBox(base64.StdEncoding.EncodeToString([]byte(strings.Repeat("k", 32))))
	if err != nil {
		t.Fatal(err)
	}
	fromRedis := func(context.Context) ([]byte, error) {
		if inRedis == nil {
			return nil, errors.New("no connection to redis")
		}
		return inRedis, nil
	}
	return Copies{Box: box, FromRedis: fromRedis, File: filepath.Join(t.TempDir(), "state", "settings.sealed")}
}

func seal(t *testing.T, copies Copies, version string) []byte {
	t.Helper()
	document := readExample(t)
	document.Version = version
	text, err := json.Marshal(document)
	if err != nil {
		t.Fatal(err)
	}
	return copies.Box.Seal(text)
}

func saveOnDisk(t *testing.T, copies Copies, content []byte) {
	t.Helper()
	if err := replaceFile(copies.File, content); err != nil {
		t.Fatal(err)
	}
}

func versionOf(store *Store) string {
	if settings := store.Current(); settings != nil {
		return settings.Version
	}
	return "none"
}

// logOf returns what was logged while work ran.
func logOf(work func()) string {
	before := slog.Default()
	defer slog.SetDefault(before)
	log := &bytes.Buffer{}
	slog.SetDefault(slog.New(slog.NewJSONHandler(log, nil)))
	work()
	return log.String()
}

func TestWhichCopyIsUsed(t *testing.T) {
	box := copiesFor(t, nil)
	good := func(version string) []byte { return seal(t, box, version) }
	for name, testCase := range map[string]struct {
		redis, disk []byte
		expected    string
	}{
		"both":                         {good("redis"), good("disk"), "redis"},
		"redis is down":                {nil, good("disk"), "disk"},
		"somebody changed redis":       {[]byte("tomato-settings-1 and nonsense"), good("disk"), "disk"},
		"sealed, but not settings":     {box.Box.Seal([]byte("{}")), good("disk"), "disk"},
		"sealed, but without versions": {good(""), good("disk"), "disk"},
		"no disk":                      {good("redis"), nil, "redis"},
		"nothing":                      {nil, nil, "none"},
		"both are broken":              {[]byte("x"), []byte("x"), "none"},
	} {
		copies := copiesFor(t, testCase.redis)
		if testCase.disk != nil {
			saveOnDisk(t, copies, testCase.disk)
		}
		store, _ := newExampleStore(t)
		store.AddCopies(copies)
		log := logOf(func() { store.startWithCopy(t.Context()) })
		if versionOf(store) != testCase.expected {
			t.Errorf("%s: the settings come from %q", name, versionOf(store))
		}

		// Whoever is on duty must see that the settings are not fresh, and from where they are.
		said := `"place":"` + testCase.expected + `"`
		if testCase.expected == "none" {
			said = "there is no usable copy"
		}
		if !strings.Contains(log, said) || strings.Count(log, "\n") != 1 {
			t.Errorf("%s: the log says %s", name, log)
		}
	}
}

func TestACopyThatDoesNotFitTogetherIsRefused(t *testing.T) {
	copies := copiesFor(t, nil)
	document := readExample(t)
	document.Keys[0].TeamID = "a team that does not exist"
	text, err := json.Marshal(document)
	if err != nil {
		t.Fatal(err)
	}
	saveOnDisk(t, copies, copies.Box.Seal(text))
	store, _ := newExampleStore(t)
	store.AddCopies(copies)
	store.startWithCopy(t.Context())
	if store.Current() != nil {
		t.Error("it is in use")
	}
}

func TestNewSettingsAreSavedOnDisk(t *testing.T) {
	copies := copiesFor(t, nil)
	first, _ := newExampleStore(t)
	first.AddCopies(copies)
	log := logOf(func() {
		if err := first.Refresh(t.Context()); err != nil {
			t.Fatal(err)
		}
	})
	if strings.Contains(log, "could not be copied") {
		t.Errorf("the log says %s", log)
	}
	onDisk, err := os.ReadFile(copies.File)
	if err != nil || strings.Contains(string(onDisk), realKey) {
		t.Fatalf("the file is missing or can be read by anybody: %v", err)
	}
	if left, _ := filepath.Glob(filepath.Join(filepath.Dir(copies.File), "*")); len(left) != 1 {
		t.Errorf("unfinished files stay behind: %v", left)
	}

	// The next gateway starts while everything else is down.
	second, _ := newExampleStore(t)
	second.AddCopies(copies)
	second.startWithCopy(t.Context())
	if versionOf(second) != versionOf(first) || second.Current().FindKey(realKey) == nil {
		t.Errorf("the second gateway has version %s", versionOf(second))
	}
}

func TestAFullDiskIsNoReasonToStop(t *testing.T) {
	copies := copiesFor(t, nil)
	copies.File = filepath.Join(t.TempDir(), "file", "settings.sealed")
	if err := os.WriteFile(filepath.Dir(copies.File), nil, 0o600); err != nil { // a file where the folder should be
		t.Fatal(err)
	}
	store, _ := newExampleStore(t)
	store.AddCopies(copies)
	log := logOf(func() {
		if err := store.Refresh(t.Context()); err != nil || store.Current() == nil {
			t.Errorf("got %v", err)
		}
	})
	if !strings.Contains(log, "could not be copied") {
		t.Errorf("the log says %s", log)
	}
}

func TestACopyIsOnlyForAGatewayWithoutSettings(t *testing.T) {
	copies := copiesFor(t, nil)
	store, _ := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	before := versionOf(store)
	saveOnDisk(t, copies, seal(t, copies, "old"))
	store.AddCopies(copies)
	store.startWithCopy(t.Context())
	if versionOf(store) != before {
		t.Error("an old copy replaced newer settings")
	}
}

func TestAStartWithoutTheControlPlane(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store, source := newExampleStore(t)
		source.err = errors.New("no connection")
		copies := copiesFor(t, nil)
		saveOnDisk(t, copies, seal(t, copies, "copy"))
		store.AddCopies(copies)

		ctx, stop := context.WithCancel(t.Context())
		defer stop()
		go store.KeepCurrent(ctx, nil)
		synctest.Wait()
		if versionOf(store) != "copy" {
			t.Fatalf("it started with %s", versionOf(store))
		}

		// It takes the real ones as soon as it can. A key that only the control plane may know is no wrong key until then.
		if _, _, err := store.FindKey(ctx, "unknown"); err == nil {
			t.Error("an unknown key was judged by a copy")
		}
		source.change(func() { source.err = nil })
		time.Sleep(askEvery)
		synctest.Wait()
		if versionOf(store) != source.document.Version {
			t.Errorf("it stays with %s", versionOf(store))
		}
	})
}

func TestRedisThatDoesNotAnswerDelaysTheStartBriefly(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		copies := copiesFor(t, nil)
		copies.FromRedis = func(ctx context.Context) ([]byte, error) {
			<-ctx.Done()
			return nil, ctx.Err()
		}
		saveOnDisk(t, copies, seal(t, copies, "disk"))
		store, _ := newExampleStore(t)
		store.AddCopies(copies)
		begin := time.Now()
		store.startWithCopy(t.Context())
		if versionOf(store) != "disk" || time.Since(begin) != 2*time.Second {
			t.Errorf("version %s after %s", versionOf(store), time.Since(begin))
		}
	})
}
