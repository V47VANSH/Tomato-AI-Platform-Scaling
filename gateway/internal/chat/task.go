package chat

// Task is what a request asks for if it is not a chat: one question, one whole answer, and no conversation. The names are
// those of the kinds of models that can do it.
type Task string

// The tasks.
const (
	Embedding  Task = "embedding"  // turn texts into numbers, so that similar texts can be found
	Rerank     Task = "rerank"     // say which of several texts fit a question best
	Moderation Task = "moderation" // say whether a text is harmful
	Service    Task = "service"    // pass a call on to a web service that is no model
)
