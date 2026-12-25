package config

import (
	"encoding/json/jsontext"
	"log/slog"
	"slices"
	"time"
)

// ToolServer is a server with tools that somebody has approved (docs/decisions/0053).
type ToolServer struct {
	ID         string
	Name       string
	Address    string
	Secrets    Secrets
	IsPersonal bool      // everybody signs in there themselves (docs/decisions/0055)
	DataLevel  DataLevel // the most sensitive data that may be sent there

	IsKnowledge bool      // our own documents, and no server (docs/decisions/0057)
	ResultLevel DataLevel // of what its tools say. Empty: nobody has said it
}

// Tool is something that a model can ask for.
type Tool struct {
	ID            string
	Name          string // as its server calls it
	Server        *ToolServer
	Description   string         // what the model reads
	InputSchema   jsontext.Value // JSON Schema of the arguments
	Effect        ToolEffect
	NeedsApproval bool         // a person looks at each call
	Call          *ServiceCall // nil: its server speaks MCP and knows the tool by its name
}

// ServiceCall says how an ordinary web service is asked for a tool. It is also how that travels.
type ServiceCall struct {
	Method string   `json:"method"`
	Path   string   `json:"path"`  // with the names of values in it: "/orders/{order_id}"
	Query  []string `json:"query"` // the values that stand behind the "?"
}

// FullName is how people and traces write it: "github/list_issues".
func (tool *Tool) FullName() string { return tool.Server.Name + "/" + tool.Name }

// ToolEffect is what a call does to the world.
type ToolEffect string

// The effects. A tool about which nobody knows it is treated as the worst.
const (
	Reads         ToolEffect = "read"
	Writes        ToolEffect = "write"
	Destroys      ToolEffect = "destroy"
	UnknownEffect ToolEffect = "unknown"
)

// OfferedTool is a tool under the name that it has at one address. In a virtual server it can have another name.
type OfferedTool struct {
	Name string
	*Tool

	endsAt *time.Time // when the team of the virtual server loses the tool. nil: never
}

// ToolDoor is one address with tools: a server, or a virtual one.
type ToolDoor struct {
	ID          string
	Name        string
	Description string
	IsVirtual   bool
	Tools       []OfferedTool // all of them, whoever asks
}

// MayGet says whether data of this level may be sent to this server.
func (server *ToolServer) MayGet(level DataLevel) bool {
	return level.IsKnown() && slices.Index(dataLevels, level) <= slices.Index(dataLevels, server.DataLevel)
}

// What a role needs, for people and for applications.
const (
	useTools     = "tools.use"
	useKnowledge = "knowledge.use"
)

func (server *ToolServer) neededRight() string {
	if server.IsKnowledge {
		return useKnowledge
	}
	return useTools
}

// FindDoor returns the door with this name, and the tools behind it that the caller may use now. isKnown is false if the
// caller's team knows nothing there. That can also be a name of another team.
//
// An agent that works for a person gets only what both of them may use. Otherwise somebody could do through an agent what they
// may not do themselves.
func (settings *Settings) FindDoor(key *Key, name string, now time.Time) (door *ToolDoor, tools []OfferedTool, isKnown bool) {
	door, tools, isKnown = settings.findDoorOf(key, name, now)
	if door == nil || key.OnBehalfOf == nil {
		return door, tools, isKnown
	}
	_, ofPerson, _ := settings.findDoorOf(key.OnBehalfOf, name, now)
	var ofBoth []OfferedTool
	for _, tool := range tools {
		isHere := slices.ContainsFunc(ofPerson, func(other OfferedTool) bool { return other.Tool == tool.Tool })
		if isHere || key.OnBehalfOf.mayUseTool(tool.Tool, now) { // at this address, or at that of the tool's own server
			ofBoth = append(ofBoth, tool)
		}
	}
	return door, ofBoth, isKnown
}

func (key *Key) mayUseTool(tool *Tool, now time.Time) bool {
	permit, _ := key.Access.findTool(tool.ID)
	return permit.IsValid(now) && key.Allows(tool.Server.neededRight())
}

func (settings *Settings) findDoorOf(key *Key, name string, now time.Time) (door *ToolDoor, tools []OfferedTool, isKnown bool) {
	door = settings.toolDoors[name]
	if door == nil {
		return nil, nil, false
	}
	if door.IsVirtual { // whoever may use the door gets all that its team still has
		permit, isKnown := key.Access.findTool(door.ID)
		if !isKnown || !permit.IsValid(now) || !key.Allows(useTools) {
			return door, nil, isKnown
		}
		for _, tool := range door.Tools {
			if !isOver(tool.endsAt, now) {
				tools = append(tools, tool)
			}
		}
		return door, tools, true
	}
	for _, tool := range door.Tools {
		_, isKnownTool := key.Access.findTool(tool.ID)
		isKnown = isKnown || isKnownTool
		if key.mayUseTool(tool.Tool, now) {
			tools = append(tools, tool)
		}
	}
	return door, tools, isKnown
}

// findTool returns what the lists say about a tool, or about a virtual server.
func (access *Access) findTool(id string) (Permit, bool) {
	if permit, isOwn := access.ownTools[id]; isOwn {
		return permit, true
	}
	permit, isKnown := access.toolsOfAll[id]
	return permit, isKnown
}

// The kinds of names in the access lists that belong to tools.
const (
	kindTool       = "tool"
	kindToolServer = "tool_server"
)

const signInOfPerson = "person"

func (name NameDocument) isAboutTools() bool {
	return name.Kind == kindTool || name.Kind == kindToolServer
}

func (work *preparation) addTools(document Document, credentials Credentials) {
	tools, highest := map[string]*Tool{}, UsualDataLevel // of what they say
	for _, description := range document.ToolServers {
		if !DataLevel(description.DataLevel).IsKnown() {
			work.refuse("tool server %s has the unknown data level %q", description.Name, description.DataLevel)
		}
		var resultLevel DataLevel
		if description.ResultLevel != nil {
			resultLevel = *description.ResultLevel
			if !resultLevel.IsKnown() {
				work.refuse("the results of tool server %s have the unknown data level %q", description.Name, resultLevel)
			}
			highest = highest.AtLeast(resultLevel)
		}
		secrets, err := credentials.Open(description.CredentialSealed, description.HeadersSealed, description.URL)
		if err != nil { // all others go on, as with providers
			slog.Error("the key of a tool server cannot be opened, so it is switched off", "server", description.Name, "error", err)
			continue
		}
		server := &ToolServer{
			ID: description.ID, Name: description.Name, Address: description.URL, Secrets: secrets,
			IsPersonal: description.SignIn == signInOfPerson, DataLevel: DataLevel(description.DataLevel),
			IsKnowledge: description.IsKnowledge, ResultLevel: resultLevel,
		}
		door := &ToolDoor{ID: description.ID, Name: description.Name, Description: description.Description}
		for _, one := range description.Tools {
			tool := &Tool{
				ID: one.ID, Name: one.Name, Server: server, Description: one.Description, InputSchema: one.InputSchema,
				Effect: ToolEffect(one.Effect), NeedsApproval: one.NeedsApproval, Call: one.Call,
			}
			tools[tool.ID] = tool
			door.Tools = append(door.Tools, OfferedTool{Name: tool.Name, Tool: tool})
		}
		work.addDoor(door)
	}
	for _, team := range work.teams {
		team.ToolsSayUpTo = highest
	}
	for _, description := range document.VirtualServers {
		door := &ToolDoor{ID: description.ID, Name: description.Name, Description: description.Description, IsVirtual: true}
		for _, chosen := range description.Tools {
			if tool := tools[chosen.ToolID]; tool != nil { // otherwise its server is switched off
				door.Tools = append(door.Tools, OfferedTool{Name: chosen.Name, Tool: tool, endsAt: chosen.EndsAt})
			}
		}
		work.addDoor(door)
	}
}

func (work *preparation) addDoor(door *ToolDoor) {
	if work.settings.toolDoors[door.Name] != nil {
		work.refuse("two tool servers have the name %s", door.Name)
	}
	work.settings.toolDoors[door.Name] = door
}

// Open reads what somebody typed into the console. It opens only together with the address that it was typed in for.
func (credentials Credentials) Open(key, headers *string, address string) (secrets Secrets, err error) {
	return credentials.open(ProviderDocument{CredentialSealed: key, HeadersSealed: headers, BaseURL: address})
}

// ToolServerDocument is a server with its tools, as it travels.
type ToolServerDocument struct {
	ID               string         `json:"id"`
	Name             string         `json:"name"`
	Description      string         `json:"description"`
	URL              string         `json:"url"`
	CredentialSealed *string        `json:"credential_sealed"`
	HeadersSealed    *string        `json:"headers_sealed"`
	SignIn           string         `json:"sign_in"` // "key" or "person"
	DataLevel        string         `json:"data_level"`
	IsKnowledge      bool           `json:"is_knowledge"`
	ResultLevel      *DataLevel     `json:"result_level"` // null: nobody has said it
	Tools            []ToolDocument `json:"tools"`
}

type ToolDocument struct {
	ID            string         `json:"id"`
	Name          string         `json:"name"`
	Description   string         `json:"description"`
	InputSchema   jsontext.Value `json:"input_schema"`
	Call          *ServiceCall   `json:"call"`
	Effect        string         `json:"effect"`
	NeedsApproval bool           `json:"needs_approval"`
}

// VirtualServerDocument is a team's own choice of tools.
type VirtualServerDocument struct {
	ID          string                `json:"id"`
	Name        string                `json:"name"`
	Description string                `json:"description"`
	Tools       []VirtualToolDocument `json:"tools"`
}

type VirtualToolDocument struct {
	Name   string     `json:"name"`
	ToolID string     `json:"tool_id"`
	EndsAt *time.Time `json:"ends_at"`
}
