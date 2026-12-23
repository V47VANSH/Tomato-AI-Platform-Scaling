package pipeline

import (
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// ReadChaos reads the header "X-Tomato-Chaos: fail-provider=groq", with which tests let a provider fail. It returns the
// provider's name. A name that we do not know is no mistake: then nobody fails.
func ReadChaos(header string) (provider string, problem *chat.Error) {
	if header == "" {
		return "", nil
	}
	provider, isRight := strings.CutPrefix(strings.TrimSpace(header), "fail-provider=")
	if !isRight || provider == "" {
		return "", chat.InvalidRequest("X-Tomato-Chaos", `The header "X-Tomato-Chaos" must look like "fail-provider=<name>".`)
	}
	return provider, nil
}
