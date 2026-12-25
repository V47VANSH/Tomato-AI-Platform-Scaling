package config

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"math"
	"slices"
	"strconv"
	"strings"
)

// This file is about calls of tools that wait for a person, or that never happen (docs/decisions/0056).

// ToolRule makes calls of tools stricter. It can never allow something.
type ToolRule struct {
	Name    string
	Refuses bool         // it never happens. Otherwise a person decides
	tools   []string     // "orders-shop/cancel_order", or "orders-shop/*". None: all
	effects []ToolEffect // none: whatever it does
	demands []ArgumentDocument
	onlyFor []Condition
	except  []Condition
}

// ToolRuleDocument is how a rule travels.
type ToolRuleDocument struct {
	ID        string              `json:"id"`
	Name      string              `json:"name"`
	IsForAll  bool                `json:"is_for_all"`
	TeamIDs   []string            `json:"team_ids"`
	Outcome   string              `json:"outcome"` // "ask" or "refuse"
	Tools     []string            `json:"tools"`
	Effects   []string            `json:"effects"`
	Arguments []ArgumentDocument  `json:"arguments"`
	OnlyFor   []ConditionDocument `json:"only_for"`
	Except    []ConditionDocument `json:"except"`
}

// ArgumentDocument is a demand on one value of a call, such as "amount is over 500".
type ArgumentDocument struct {
	Name  string `json:"name"` // "amount", or "body.amount" inside of another
	Is    string `json:"is"`   // "over", "under", "equal" or "other"
	Value string `json:"value"`
}

// FindToolRules returns the rules that count for a call.
func (team *Team) FindToolRules(situation Situation, tool *Tool, arguments jsontext.Value) []*ToolRule {
	var found []*ToolRule
	for _, rule := range team.toolRules {
		if rule.isAbout(tool) && suits(situation, rule.onlyFor, rule.except) && rule.isAboutValues(arguments) {
			found = append(found, rule)
		}
	}
	return found
}

func (rule *ToolRule) isAbout(tool *Tool) bool {
	isNamed := len(rule.tools) == 0 || slices.Contains(rule.tools, tool.FullName()) || slices.Contains(rule.tools, tool.Server.Name+"/*")
	return isNamed && (len(rule.effects) == 0 || slices.Contains(rule.effects, tool.Effect))
}

func (rule *ToolRule) isAboutValues(arguments jsontext.Value) bool {
	for _, demand := range rule.demands {
		if !demand.holds(arguments) {
			return false
		}
	}
	return true
}

// holds is also true if the value is not there or cannot be compared: a rule that does not understand a call asks a person.
func (demand ArgumentDocument) holds(arguments jsontext.Value) bool {
	value, isThere := findValue(arguments, demand.Name)
	if !isThere {
		return true
	}
	isEqual := strings.TrimSpace(value) == demand.Value
	number, isNumber := readNumber(value)
	limit, isAboutNumber := readNumber(demand.Value)
	areNumbers := isNumber && isAboutNumber
	switch demand.Is {
	case "over":
		return !areNumbers || number > limit
	case "under":
		return !areNumbers || number < limit
	case "equal": // "IN" and "in" may mean the same to the tool
		return isEqual || strings.EqualFold(strings.TrimSpace(value), demand.Value) || (areNumbers && number == limit)
	default: // "other"
		return !isEqual && !(areNumbers && number == limit)
	}
}

// findValue follows a name such as "body.amount". Only a text, a number, true and false can be compared.
func findValue(arguments jsontext.Value, name string) (value string, isThere bool) {
	for part := range strings.SplitSeq(name, ".") {
		var object map[string]jsontext.Value
		if json.Unmarshal(arguments, &object) != nil {
			return "", false
		}
		if arguments, isThere = object[part]; !isThere {
			return "", false
		}
	}
	switch arguments.Kind() {
	case '"':
		err := json.Unmarshal(arguments, &value)
		return value, err == nil
	case '0', 't', 'f':
		return string(arguments), true
	}
	return "", false
}

func readNumber(text string) (float64, bool) {
	number, err := strconv.ParseFloat(strings.TrimSpace(text), 64)
	return number, err == nil && !math.IsNaN(number) && !math.IsInf(number, 0)
}

// addToolRules gives each team the rules that count for it.
func (work *preparation) addToolRules(rules []ToolRuleDocument) {
	for _, document := range rules {
		rule := work.readToolRule(document)
		work.forTeams("tool rule "+document.Name, document.IsForAll, document.TeamIDs, func(team *Team) {
			team.toolRules = append(team.toolRules, rule)
		})
	}
}

func (work *preparation) readToolRule(document ToolRuleDocument) *ToolRule {
	whose := "tool rule " + document.Name
	if document.Outcome != "ask" && document.Outcome != "refuse" {
		work.refuse("%s has the unknown outcome %q", whose, document.Outcome)
	}
	rule := &ToolRule{
		Name: document.Name, Refuses: document.Outcome == "refuse", tools: document.Tools, demands: document.Arguments,
		onlyFor: work.readConditions(whose, document.OnlyFor, subjectsOfPolicies),
		except:  work.readConditions(whose, document.Except, subjectsOfPolicies),
	}
	for _, effect := range document.Effects {
		rule.effects = append(rule.effects, ToolEffect(effect))
	}
	for _, demand := range document.Arguments {
		if !slices.Contains([]string{"over", "under", "equal", "other"}, demand.Is) {
			work.refuse("%s compares a value in the unknown way %q", whose, demand.Is)
		}
	}
	return rule
}
