package api

import (
	"fmt"
	"regexp"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

const labelsHeader = "X-Tomato-Labels"

// mostLabels and the lengths below keep a label what it is: a word to sort by, and no place for content.
const mostLabels = 10

var (
	labelName  = regexp.MustCompile(`^[a-z0-9][a-z0-9_.-]{0,39}$`)
	labelValue = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9 _.:/-]{0,99}$`)
)

// readLabels turns "region=south, tier=gold" into a map.
func readLabels(header string) (map[string]string, *chat.Error) {
	if header == "" {
		return nil, nil
	}
	labels := map[string]string{}
	for pair := range strings.SplitSeq(header, ",") {
		name, value, _ := strings.Cut(strings.TrimSpace(pair), "=")
		if !labelName.MatchString(name) || !labelValue.MatchString(value) {
			return nil, chat.InvalidRequest(labelsHeader, `Labels look like this: region=south, tier=gold. Small letters in the name, and only plain letters, numbers and - _ . : / in the value.`)
		}
		if _, isDouble := labels[name]; isDouble {
			return nil, chat.InvalidRequest(labelsHeader, fmt.Sprintf("The label %q is there twice.", name))
		}
		labels[name] = value
	}
	if len(labels) > mostLabels {
		return nil, chat.InvalidRequest(labelsHeader, fmt.Sprintf("A request has at most %d labels.", mostLabels))
	}
	return labels, nil
}
