// Package sealed encrypts and opens what lies outside our memory and must not be read or changed there: the copies of the
// settings in Redis and on disk, and the keys of custom models.
//
// The method, AES-256-GCM, also proves that nobody has changed the content. Without that, whoever can write to Redis
// could give themselves a key. The control plane does the same in platform/services/control_plane/.../domain/sealing.py.
package sealed

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
)

const (
	format           = "tomato-settings-1"   // comes first, so that a later format can be told apart
	credentialFormat = "tomato-credential-1" // the same for the key of a custom model
	keyBytes         = 32
)

// ErrNotOurs means that the content was changed, was sealed with another key, or is something else.
var ErrNotOurs = errors.New("this was not sealed with our key, or somebody has changed it")

// Box seals with its first key and opens with all of them. So a key can be replaced while everything runs.
type Box struct {
	keys []key
}

type key struct {
	name            string // the beginning of its hash. It says which key is needed, and nothing about the key
	method          cipher.AEAD
	forFingerprints []byte // made from it, so that one key does not do two things
}

// NewBox takes the keys as base64 with commas between them, the way they stand in the environment.
func NewBox(keysAsBase64 string) (*Box, error) {
	box := &Box{}
	for text := range strings.SplitSeq(keysAsBase64, ",") {
		secret, err := base64.StdEncoding.DecodeString(strings.TrimSpace(text))
		if err != nil || len(secret) != keyBytes {
			return nil, errors.New("the encryption key must be 32 bytes, written as base64")
		}
		// Both can only fail for a key of the wrong length.
		block, err := aes.NewCipher(secret)
		if err != nil {
			return nil, err
		}
		method, err := cipher.NewGCM(block)
		if err != nil {
			return nil, err
		}
		digest := sha256.Sum256(secret)
		box.keys = append(box.keys, key{name: hex.EncodeToString(digest[:4]), method: method, forFingerprints: makeKey(secret, "tomato-fingerprint-1")})
	}
	return box, nil
}

// Seal returns: format, nonce, encrypted content. The nonce is random, so the same content looks different every time.
func (box *Box) Seal(content []byte) []byte {
	method := box.keys[0].method
	nonce := make([]byte, method.NonceSize())
	_, _ = rand.Read(nonce) // never fails, as Go promises
	begin := append([]byte(format), nonce...)
	return method.Seal(begin, nonce, content, []byte(format)) // adds to begin
}

// Open is the way back.
func (box *Box) Open(sealed []byte) ([]byte, error) {
	encrypted, isOurs := strings.CutPrefix(string(sealed), format)
	if !isOurs {
		return nil, ErrNotOurs
	}
	for _, key := range box.keys {
		if content, err := key.open([]byte(encrypted), format); err == nil {
			return content, nil
		}
	}
	return nil, ErrNotOurs
}

// SealCredential seals a secret for one address only. OpenCredential opens it again, and so does the control plane.
func (box *Box) SealCredential(content, address string) string {
	key := box.keys[0]
	nonce := make([]byte, key.method.NonceSize())
	_, _ = rand.Read(nonce) // never fails, as Go promises
	sealed := key.method.Seal(nonce, nonce, []byte(content), []byte(credentialFormat+"\n"+address))
	return key.name + "." + base64.StdEncoding.EncodeToString(sealed)
}

// OpenCredential opens the key of a custom model, as the control plane has sealed it:  name of our key . base64
//
// It opens only together with the address it was entered for. Whoever can write to the database can then still not make us
// send the key to an address of their own.
func (box *Box) OpenCredential(sealed, address string) (string, error) {
	name, text, _ := strings.Cut(sealed, ".")
	encrypted, err := base64.StdEncoding.DecodeString(text)
	if err != nil {
		return "", ErrNotOurs
	}
	for _, key := range box.keys {
		if key.name == name {
			content, err := key.open(encrypted, credentialFormat+"\n"+address)
			return string(content), err
		}
	}
	return "", fmt.Errorf("it was sealed with the key %q, which we do not have", name)
}

// open takes the nonce and the encrypted content. belongsTo must be the same as when it was sealed.
func (key key) open(sealed []byte, belongsTo string) ([]byte, error) {
	size := key.method.NonceSize()
	if len(sealed) < size {
		return nil, ErrNotOurs
	}
	content, err := key.method.Open(nil, sealed[:size], sealed[size:], []byte(belongsTo))
	if err != nil {
		return nil, ErrNotOurs
	}
	return content, nil
}

func makeKey(secret []byte, purpose string) []byte {
	mac := hmac.New(sha256.New, secret)
	mac.Write([]byte(purpose))
	return mac.Sum(nil)
}

// Fingerprint returns the same for the same text. Without our key nobody can find out the text by trying many of them, which a
// plain hash would allow for something as short as an amount. After a change of the first key it is another one.
func (box *Box) Fingerprint(text string) string {
	mac := hmac.New(sha256.New, box.keys[0].forFingerprints)
	mac.Write([]byte(text))
	return hex.EncodeToString(mac.Sum(nil))
}
