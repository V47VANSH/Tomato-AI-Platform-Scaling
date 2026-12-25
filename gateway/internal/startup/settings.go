// Package startup reads the environment, connects the parts of the gateway, and stops them in the right order.
package startup

import (
	"cmp"
	"fmt"
	"path/filepath"
	"strconv"
	"time"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/cache"
)

// Settings are chosen when the gateway starts. What can change while it runs comes from the control plane instead.
type Settings struct {
	Address string // where callers reach us. 127.0.0.1 means: only from this computer

	ControlPlane string // its internal address
	Token        string // proves to it that we are the gateway

	Redis         string // its address
	TraceRedis    string // where traces wait for the ingester. Small installations use the same server
	TracesWaiting int    // how many of them at most
	StateFolder   string // on our own disk

	// EncryptionKeys seal and open the copies of the settings, and open the keys of custom models. Usually one. While it is
	// replaced there are two, with a comma between them and the new one first.
	EncryptionKeys string

	// AllowsPrivateURLs lets a custom model be on this computer or in its network. Only for development.
	AllowsPrivateURLs bool

	AgentRuntime string // searches in documents. Only the gateway for tools asks it

	// CacheDatabase has the answers that are kept for others, and Embedder our small models that compare questions. Without the
	// first one there is no cache.
	CacheDatabase string
	Embedder      string

	// LongestCacheSearch is how long a request waits for the cache at most. A slow processor needs more, or it finds only
	// questions in the same words.
	LongestCacheSearch time.Duration

	Ingester     string // compares our journal with the ledger
	JournalToken string // proves to it that we are a gateway

	Limits           api.Limits
	RequestsPerModel int
	Gateways         int   // how many copies of us run. While Redis is down, each takes its share of a limit
	TestAllowance    int64 // what all test teams together may spend in a day, in micro-rupees

	// HasTestHooks opens the two addresses of the evaluators, which need no key.
	HasTestHooks  bool
	TestRoute     string // the shared route of their teams
	IsBehindProxy bool   // every call comes through our own proxy, so its header with the caller's address can be trusted

	// PauseBeforeStopping is the time between "no new requests, please" and closing the door. The load balancer needs it
	// to notice.
	PauseBeforeStopping time.Duration
}

// On 2 cores, one gateway adds less than 50 ms to 500 streams at once, and more to 1,000 (tests/load/results.md).
// Whoever comes after the 500th is told at once to come back, which is better than making everybody slow.
const (
	defaultAddress          = "127.0.0.1:8090"
	defaultToolAddress      = "127.0.0.1:8100"
	defaultControlPlane     = "http://127.0.0.1:8001"
	defaultAgentRuntime     = "http://127.0.0.1:8200"
	defaultRedis            = "redis://127.0.0.1:6380/0"
	defaultTraceRedis       = "redis://127.0.0.1:6380/1"
	defaultTracesWaiting    = 5000 // at most 35 KB each, so 170 MB
	defaultStateFolder      = ".state"
	defaultEmbedder         = "http://127.0.0.1:8300"
	defaultIngester         = "http://127.0.0.1:8091"
	defaultRequests         = 500
	defaultRequestsPerTeam  = 300
	defaultRequestsPerModel = 400
	defaultBodyMegabytes    = 256
	defaultGateways         = 2
	defaultTestAllowance    = 1000 // rupees
	defaultPause            = 5 * time.Second
	defaultTestRoute        = "default"
)

const microRupeesPerRupee = 1_000_000

// ReadSettings reads the environment. It gets the function that reads one variable, so that a test can use its own.
func ReadSettings(getenv func(name string) string) (Settings, error) {
	read := reader{getenv: getenv}
	settings := Settings{
		Address:      read.text("GATEWAY_ADDRESS", defaultAddress),
		ControlPlane: read.text("GATEWAY_CONTROL_PLANE", defaultControlPlane),
		Token:        read.required("TOMATO_GATEWAY_TOKEN"),

		Redis:         read.text("REDIS_LIMITS_URL", defaultRedis),
		TraceRedis:    read.text("REDIS_QUEUE_URL", defaultTraceRedis),
		TracesWaiting: read.number("GATEWAY_TRACES_WAITING", defaultTracesWaiting),
		StateFolder:   read.text("TOMATO_STATE_DIR", defaultStateFolder),

		EncryptionKeys:    read.required("TOMATO_ENCRYPTION_KEY"),
		AllowsPrivateURLs: read.switchedOn("TOMATO_ALLOW_PRIVATE_URLS"),

		CacheDatabase: read.text("GATEWAY_CACHE_DATABASE_URL", ""),
		Embedder:      read.text("GATEWAY_EMBEDDER", defaultEmbedder),

		LongestCacheSearch: read.duration("GATEWAY_LONGEST_CACHE_SEARCH", cache.UsualLongestSearch),

		Ingester:     read.text("GATEWAY_INGESTER", defaultIngester),
		JournalToken: read.required("TOMATO_JOURNAL_TOKEN"),

		Limits: api.Limits{
			Requests:        read.number("GATEWAY_REQUESTS", defaultRequests),
			RequestsPerTeam: read.number("GATEWAY_REQUESTS_PER_TEAM", defaultRequestsPerTeam),
			BodyBytes:       int64(read.number("GATEWAY_BODY_MEGABYTES", defaultBodyMegabytes)) << 20,
		},
		RequestsPerModel:    read.number("GATEWAY_REQUESTS_PER_MODEL", defaultRequestsPerModel),
		Gateways:            read.number("GATEWAY_COPIES", defaultGateways),
		TestAllowance:       int64(read.number("TOMATO_EVAL_ALLOWANCE_INR", defaultTestAllowance)) * microRupeesPerRupee,
		HasTestHooks:        read.switchedOn("TOMATO_EVAL_HOOKS"),
		TestRoute:           read.text("TOMATO_EVAL_ROUTE", defaultTestRoute),
		IsBehindProxy:       read.switchedOn("GATEWAY_BEHIND_PROXY"),
		PauseBeforeStopping: read.duration("GATEWAY_PAUSE_BEFORE_STOPPING", defaultPause),
	}
	return settings, read.problem
}

// ReadToolSettings reads them for the gateway for tools. It understands the same variables, and has its own address. If both run
// on one computer without any variable, each still has a folder of its own.
func ReadToolSettings(getenv func(name string) string) (Settings, error) {
	settings, problem := ReadSettings(getenv)
	settings.Address = cmp.Or(getenv("TOOL_GATEWAY_ADDRESS"), defaultToolAddress)
	settings.AgentRuntime = cmp.Or(getenv("GATEWAY_AGENT_RUNTIME"), defaultAgentRuntime)
	settings.StateFolder = filepath.Join(settings.StateFolder, "tools")
	settings.CacheDatabase = "" // calls of tools are never kept
	return settings, problem
}

// reader remembers the first problem, so that the list above needs no check after each line.
type reader struct {
	getenv  func(name string) string
	problem error
}

func (read *reader) refuse(format string, values ...any) {
	if read.problem == nil {
		read.problem = fmt.Errorf(format, values...)
	}
}

func (read *reader) text(name, otherwise string) string {
	if text := read.getenv(name); text != "" {
		return text
	}
	return otherwise
}

func (read *reader) required(name string) string {
	text := read.getenv(name)
	if text == "" {
		read.refuse("%s is not set. Copy it from .env.example to .env", name)
	}
	return text
}

func (read *reader) number(name string, otherwise int) int {
	text := read.getenv(name)
	if text == "" {
		return otherwise
	}
	number, err := strconv.Atoi(text)
	if err != nil || number < 1 {
		read.refuse("%s must be a whole number above 0", name)
	}
	return number
}

// switchedOn accepts only 1 and 0. Whoever writes "no" must not switch something on by mistake.
func (read *reader) switchedOn(name string) bool {
	text := read.getenv(name)
	if text != "" && text != "0" && text != "1" {
		read.refuse("%s must be 1 or 0", name)
	}
	return text == "1"
}

func (read *reader) duration(name string, otherwise time.Duration) time.Duration {
	text := read.getenv(name)
	if text == "" {
		return otherwise
	}
	duration, err := time.ParseDuration(text)
	if err != nil || duration < 0 {
		read.refuse("%s must be a time such as 5s", name)
	}
	return duration
}
