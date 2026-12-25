package config

import "encoding/json/jsontext"

// PromptDocument is a text that callers use by its name, as it travels.
type PromptDocument struct {
	ID       string                  `json:"id"`
	Name     string                  `json:"name"`
	Labels   map[string]int          `json:"labels"` // "production" to 3
	Versions []PromptVersionDocument `json:"versions"`
}

// PromptVersionDocument is never changed. A better text is a new one.
type PromptVersionDocument struct {
	ID           string           `json:"id"`
	Number       int              `json:"number"`
	Messages     []PromptMessage  `json:"messages"`
	Variables    []PromptVariable `json:"variables"`
	Model        *string          `json:"model"` // for a caller who asks for "auto". nil: as usual
	Temperature  *float64         `json:"temperature"`
	MaxTokens    *int             `json:"max_tokens"`
	AnswerSchema jsontext.Value   `json:"answer_schema"` // JSON Schema. null: any text
}

// PromptMessage is one message, with "{{name}}" where a variable belongs.
type PromptMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

// PromptVariable is filled in with each request.
type PromptVariable struct {
	Name  string  `json:"name"`
	Usual *string `json:"usual"` // nil: the caller has to say it
}

// Prompt is ready for use.
type Prompt struct {
	Name     string
	Labels   map[string]int
	Versions map[int]*PromptVersion // by their number
}

// PromptVersion is one text, with the settings that belong to it.
type PromptVersion struct {
	ID           string
	Number       int
	Messages     []PromptMessage
	Variables    []PromptVariable
	Model        string // empty: as usual
	Temperature  *float64
	MaxTokens    *int
	AnswerSchema jsontext.Value // nil: any text
}

const kindPrompt = "prompt"

// FindPrompt returns false for a name that this caller cannot know.
func (access *Access) FindPrompt(name string) (Permit, bool) {
	if permit, isOwn := access.ownPrompts[name]; isOwn {
		return permit, true
	}
	permit, isKnown := access.promptsOfAll[name]
	return permit, isKnown
}

func (work *preparation) addPrompts(prompts []PromptDocument) {
	for _, document := range prompts {
		prompt := &Prompt{Name: document.Name, Labels: document.Labels, Versions: map[int]*PromptVersion{}}
		for _, version := range document.Versions {
			ready := &PromptVersion{
				ID: version.ID, Number: version.Number, Messages: version.Messages, Variables: version.Variables,
				Temperature: version.Temperature, MaxTokens: version.MaxTokens,
			}
			if version.Model != nil {
				ready.Model = *version.Model
			}
			if version.AnswerSchema.Kind() == '{' {
				ready.AnswerSchema = version.AnswerSchema
			}
			prompt.Versions[version.Number] = ready
		}
		for label, number := range document.Labels {
			if prompt.Versions[number] == nil {
				work.refuse("the label %s of the prompt %s stands for the unknown version %d", label, document.Name, number)
			}
		}
		work.prompts[document.ID] = prompt
	}
}

func (work *preparation) addPromptPermit(permits map[string]Permit, name NameDocument, permit Permit) {
	permit.Prompt = work.prompts[name.ID]
	if permit.Prompt == nil {
		work.refuse("an access list names the unknown prompt %s", name.Name)
	}
	permits[name.Name] = permit
}
