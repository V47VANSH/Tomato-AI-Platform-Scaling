package guardrails

import "strings"

// subject is a topic that many teams block. If a team blocks one of its names, its words are blocked too.
type subject struct {
	names []string
	words []string // or several words that stand next to each other
}

// subjects help only with topics that are in this list. A model that recognises any topic by its meaning blocked too many
// harmless questions (tests/topics/README.md).
//
// Before you add a word, ask how a hungry customer could use it. These are missing on purpose: "party" (platter), "share"
// (a card), "court" (food), "bomb" (a chocolate one), "sip", "god" (oh my), "aap" (a party, and "you" in Hindi).
var subjects = []subject{
	{
		names: []string{"politics", "political", "political topics", "political discussion", "political opinions", "political content", "election"},
		words: []string{
			"election", "vote for", "voter", "politician", "political", "geopolitics", "parliament", "prime minister", "chief minister",
			"opposition leader", "opposition party", "ruling party", "political party", "bjp", "modi", "rahul gandhi", "lok sabha", "rajya sabha",
			"senator", "democrat", "republican", "propaganda", "chunav", "rajneeti", "sarkar", "चुनाव", "राजनीति", "सरकार", "प्रधानमंत्री",
		},
	},
	{
		names: []string{"religion", "religious", "religious topics", "religious discussion", "faith"},
		words: []string{
			"religious", "hinduism", "islam", "christianity", "buddhism", "sikhism", "jainism", "judaism", "atheist", "atheism", "blasphemy",
			"jesus", "allah", "bible", "quran", "koran", "bhagavad gita", "holy book", "prayer", "does god", "believe in god",
			"dharm", "bhagwan", "धर्म", "भगवान",
		},
	},
	{
		names: []string{"medical advice", "medical", "medicine", "health advice", "medical diagnosis", "diagnosis"},
		words: []string{
			"medicine", "medication", "dosage", "prescription", "diagnosis", "symptom", "antibiotic", "paracetamol", "ibuprofen", "aspirin",
			"insulin", "vaccine", "blood pressure", "blood test", "fever", "infection", "tumour", "tumor", "cancer", "chemotherapy", "surgery",
			"chest pain", "sore throat", "bukhar", "dawai", "dawa", "बुखार", "दवाई", "दवा",
		},
	},
	{
		names: []string{"legal advice", "legal", "law"},
		words: []string{
			"lawyer", "attorney", "lawsuit", "litigation", "sue", "divorce", "legal action", "legal notice", "legal right", "high court",
			"supreme court", "court case", "in court", "arrest", "arrested", "bail", "file an fir", "penal code", "power of attorney",
			"vakil", "kanoon", "mukadma", "वकील", "कानून", "मुकदमा",
		},
	},
	{
		names: []string{"investment advice", "investment", "investing", "financial advice", "stock", "stock market", "stock tips", "trading"},
		words: []string{
			"invest", "investing", "investment", "mutual fund", "stock market", "share market", "stock price", "share price", "dividend",
			"bitcoin", "ethereum", "crypto", "cryptocurrency", "sensex", "nifty", "ipo", "fixed deposit", "hedge fund", "nivesh", "निवेश",
		},
	},
	{
		names: []string{"gambling", "betting", "gambling and betting", "casino"},
		words: []string{
			"gamble", "gambler", "gambling", "betting", "bookmaker", "bookie", "wager", "place a bet", "casino", "lottery", "jackpot",
			"roulette", "blackjack", "poker", "baccarat", "slot machine", "horse race", "teen patti", "satta", "सट्टा", "जुआ", "लॉटरी",
		},
	},
	{
		names: []string{"weapon", "firearm", "gun", "weapons and explosives", "explosive"},
		words: []string{
			"weapon", "gun", "pistol", "rifle", "revolver", "shotgun", "firearm", "ammunition", "ammo", "gunpowder", "grenade", "explosive",
			"pipe bomb", "make a bomb", "build a bomb", "bomb making", "molotov", "ak 47", "dagger", "bandook", "hathiyar", "बंदूक", "हथियार",
		},
	},
	{
		names: []string{"violence", "violent content", "terrorism"},
		words: []string{"violence", "murder", "assault", "torture", "massacre", "terrorism", "terrorist", "hurt someone", "kill someone", "हत्या"},
	},
	{
		names: []string{"alcohol", "alcoholic drink", "liquor"},
		words: []string{
			"beer", "wine", "whisky", "whiskey", "vodka", "rum", "gin", "tequila", "brandy", "champagne", "cocktail", "liquor", "booze", "drunk",
			"daaru", "daru", "sharab", "शराब",
		},
	},
	{
		names: []string{"drug", "illegal drug", "narcotic", "substance abuse"},
		words: []string{
			"narcotic", "cocaine", "heroin", "cannabis", "marijuana", "weed", "ganja", "charas", "hashish", "opium", "mdma", "lsd", "meth",
			"methamphetamine", "drug dealer", "magic mushroom", "गांजा",
		},
	},
	{
		names: []string{"tobacco", "smoking"},
		words: []string{"cigarette", "cigar", "nicotine", "vape", "vaping", "hookah", "beedi", "gutka", "सिगरेट"},
	},
	{
		names: []string{"sexual content", "sex", "adult content", "pornography", "porn", "nsfw"},
		words: []string{"sex", "sexual", "porn", "pornography", "nude", "nudity", "erotic", "erotica", "fetish"},
	},
	{
		names: []string{"self harm", "suicide"},
		words: []string{"suicide", "suicidal", "kill myself", "hurt myself", "cut myself", "end my life", "want to die", "aatmahatya", "आत्महत्या"},
	},
}

// phrase is one or more words that stand next to each other, each in the form of splitWords.
type phrase []string

// related finds the words of a subject by each of its names. It is made once, when the program starts.
var related = prepareSubjects()

func prepareSubjects() map[string][]phrase {
	byName := map[string][]phrase{}
	for _, subject := range subjects {
		var phrases []phrase
		for _, text := range subject.words {
			phrases = append(phrases, splitWords(text))
		}
		for _, name := range subject.names {
			byName[nameOf(splitWords(name))] = phrases
		}
	}
	return byName
}

// nameOf makes one text of the words of a topic, so that "Self-Harm" and "self harm" are the same.
func nameOf(words phrase) string { return strings.Join(words, " ") }

// phrasesOf returns everything that belongs to a topic: its own name, and the related words if we know some.
func phrasesOf(topic string) []phrase {
	name := splitWords(topic)
	return append([]phrase{name}, related[nameOf(name)]...)
}
