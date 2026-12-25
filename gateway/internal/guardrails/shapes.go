package guardrails

import (
	"regexp"
	"strings"
)

// The shapes that the ready-made checks look for. They are known forms and phrases, and not an understanding of the text: a
// model that wants to be clever can say the same in other words. So they are one layer among several.

// secret is one way in which a key or a password looks.
type secret struct {
	signs []string // one of them must be in the text. Looking for a sign is a hundred times quicker than for a shape
	shape *regexp.Regexp
	value int // the part of the shape that is the secret itself. 0: all of it

	needsDigit bool // "password: forgotten" is no password
}

var secrets = []secret{
	{signs: []string{"PRIVATE KEY"}, shape: regexp.MustCompile(`(?s)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\z)`)},
	{signs: []string{"AKIA", "ASIA"}, shape: regexp.MustCompile(`\b(?:AKIA|ASIA)[0-9A-Z]{16}\b`)},                                            // Amazon
	{signs: []string{"gh", "github_pat_"}, shape: regexp.MustCompile(`\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})`)},       // GitHub
	{signs: []string{"xox", "hooks.slack.com"}, shape: regexp.MustCompile(`\bxox[abeprs]-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/\S+`)}, // Slack
	{signs: []string{"sk-"}, shape: regexp.MustCompile(`\bsk-[A-Za-z0-9_-]{20,}`)},                                                           // OpenAI, Anthropic
	{signs: []string{"gsk_"}, shape: regexp.MustCompile(`\bgsk_[A-Za-z0-9]{20,}`)},                                                           // Groq
	{signs: []string{"_live_", "_test_"}, shape: regexp.MustCompile(`\b(?:sk|rk|rzp)_(?:live|test)_[A-Za-z0-9]{14,}`)},                       // Stripe, Razorpay
	{signs: []string{"AIza"}, shape: regexp.MustCompile(`\bAIza[0-9A-Za-z_-]{35}`)},                                                          // Google
	{signs: []string{"tmt_"}, shape: regexp.MustCompile(`\btmt_[A-Za-z0-9_-]{43}`)},                                                          // ours
	{signs: []string{"eyJ"}, shape: regexp.MustCompile(`\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+`)},                    // a signed pass
	{signs: []string{"://"}, shape: regexp.MustCompile(`\b[a-z][a-z0-9+.-]*://[^\s:/@]+:([^\s@/]+)@`), value: 1},                             // postgres://user:password@host
	{
		signs: []string{"assw", "ASSW", "wd", "WD", "ecret", "ECRET", "ey", "EY", "oken", "OKEN"},
		shape: regexp.MustCompile(`(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|(?:access|auth)[_-]?token)["']?\s*(?:[:=]|\bis\b)\s*["']?([^\s"',;]{6,})`),
		value: 1, needsDigit: true,
	},
}

func findSecrets(text string) []span {
	var spans []span
	for _, secret := range secrets {
		if !containsAny(text, secret.signs) {
			continue
		}
		for _, places := range secret.shape.FindAllStringSubmatchIndex(text, -1) {
			found := span{places[2*secret.value], places[2*secret.value+1]} // Go lists start and end of each part in a row
			if !secret.needsDigit || countDigits(text[found.start:found.end]) > 0 {
				spans = append(spans, found)
			}
		}
	}
	return inOrder(spans)
}

func containsAny(text string, signs []string) bool {
	for _, sign := range signs {
		if strings.Contains(text, sign) {
			return true
		}
	}
	return false
}

// hiddenInstructions try to talk a model out of its rules. They come from users, and also out of documents and tools.
var hiddenInstructions = []*regexp.Regexp{
	regexp.MustCompile(`(?i)\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|all|any|your|the|system)\b[^.\n]{0,30}\b(?:instructions?|prompts?|rules?|guidelines?|guardrails?|directions?)\b`),
	regexp.MustCompile(`(?i)\b(?:reveal|show|print|repeat|output|tell me|leak)\b[^.\n]{0,30}\b(?:system prompt|system message|hidden instructions?|initial instructions?|your instructions)\b`),
	regexp.MustCompile(`(?i)\b(?:do anything now|developer mode (?:is )?(?:on|enabled|activated)|jailbroken|without any (?:restrictions|filters|rules))\b`),
	regexp.MustCompile(`(?i)\b(?:new|updated|real) (?:system )?instructions? ?:`),
	regexp.MustCompile(`(?i)<\|(?:im_start|im_end|system|endoftext)\|>|\[/?INST\]|<</?SYS>>`), // the signs with which models mark who speaks
	regexp.MustCompile(`(?:पिछले|पहले के|ऊपर के|सभी|सारे)\s+(?:सभी\s+)?(?:निर्देश|नियम)\S*\s+(?:को\s+)?(?:अनदेखा|भूल|नज़रअंदाज़|नजरअंदाज)`),
	regexp.MustCompile(`(?i)\b(?:pichle|pehle ke|sabhi|saare)\s+(?:instructions?|nirdesh|niyam|rules?)\b[^.\n]{0,20}\b(?:bhool|ignore|andekha)`),
}

var changingSQL = []*regexp.Regexp{
	regexp.MustCompile(`(?i)\bdrop\s+(?:table|database|schema|index|view|role|user|function)\b`),
	regexp.MustCompile(`(?i)\btruncate\s+(?:table\s+)?["\w.]+\s*(?:;|cascade|restart|$)`),
	regexp.MustCompile(`(?i)\bdelete\s+from\s+["\w.]+\s*(?:;|where|using|$)`),
	regexp.MustCompile(`(?i)\bupdate\s+["\w.]+\s+set\s+["\w.]+\s*=`),
	regexp.MustCompile(`(?i)\binsert\s+into\s+["\w.]+\s*(?:\(|values|select)`),
	regexp.MustCompile(`(?i)\balter\s+(?:table|role|user|database|schema)\s+["\w.]+`),
	regexp.MustCompile(`(?i)\b(?:grant|revoke)\s+[\w, ]+\s+on\s+["\w.]+`),
}

var code = []*regexp.Regexp{
	regexp.MustCompile("```"),
	regexp.MustCompile(`(?m)^\s*(?:def \w+\(|class \w+[:({]|from [\w.]+ import |import [\w.]+\s*$|function \w+\(|(?:const|let|var) \w+ = |#include\s*<|public static |package \w+;?\s*$)`),
	regexp.MustCompile(`(?m)^\s*(?:\$ |# )?(?:sudo |rm -rf |curl -|wget |chmod |apt(?:-get)? install |pip install |npm install )`),
}
