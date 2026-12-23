// Package sealed encrypts and opens the copies of the settings that lie outside our memory: in Redis and on disk.
//
// The method, AES-256-GCM, also proves that nobody has changed the content. Without that, whoever can write to Redis
// could give themselves a key. The control plane seals with platform/services/control_plane/.../domain/sealing.py.
package sealed

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"encoding/base64"
	"errors"
)

const (
	format   = "tomato-settings-1" // comes first, so that a later format can be told apart
	keyBytes = 32
)

// ErrNotOurs means that the content was changed, was sealed with another key, or is something else.
var ErrNotOurs = errors.New("this was not sealed with our key, or somebody has changed it")

// Box seals and opens with one key.
type Box struct {
	method cipher.AEAD
}

// NewBox takes the key as base64, the way it stands in the environment.
func NewBox(keyAsBase64 string) (*Box, error) {
	key, err := base64.StdEncoding.DecodeString(keyAsBase64)
	if err != nil || len(key) != keyBytes {
		return nil, errors.New("the encryption key must be 32 bytes, written as base64")
	}
	// Both can only fail for a key of the wrong length.
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	method, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	return &Box{method: method}, nil
}

// Seal returns: format, nonce, encrypted content. The nonce is random, so the same content looks different every time.
func (box *Box) Seal(content []byte) []byte {
	nonce := make([]byte, box.method.NonceSize())
	_, _ = rand.Read(nonce) // never fails, as Go promises
	begin := append([]byte(format), nonce...)
	return box.method.Seal(begin, nonce, content, []byte(format)) // adds to begin
}

// Open is the way back.
func (box *Box) Open(sealed []byte) ([]byte, error) {
	begin := len(format) + box.method.NonceSize()
	if len(sealed) < begin || string(sealed[:len(format)]) != format {
		return nil, ErrNotOurs
	}
	content, err := box.method.Open(nil, sealed[len(format):begin], sealed[begin:], []byte(format))
	if err != nil {
		return nil, ErrNotOurs
	}
	return content, nil
}
