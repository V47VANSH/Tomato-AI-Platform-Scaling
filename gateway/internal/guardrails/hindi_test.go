package guardrails

import (
	"strings"
	"testing"
)

// Whole sentences, as people in India write them. The numbers are invented. Those that begin with 1 are no real phone numbers,
// so only the words around them say what they are.
func TestPersonalDataInHindi(t *testing.T) {
	cases := []struct{ name, text, expected string }{
		{"digits of Hindi", "मेरा नंबर ९८७६५४३२१० है।", "PHONE ९८७६५४३२१०"},
		{"both kinds of digits", "९८७६५ 43210 पर कॉल करें", "PHONE ९८७६५ 43210"},
		{"with the country", "+९१ ९८७६५ ४३२१० पर बात करें", "PHONE +९१ ९८७६५ ४३२१०"},
		{"a danda right behind", "मेरा नंबर ९८७६५४३२१०।", "PHONE ९८७६५४३२१०"},
		{"a letter right in front", "नंबर९८७६५४३२१० है", "PHONE ९८७६५४३२१०"},
		{"a landline", "दफ़्तर: ०२२-२३४५६७८९", "PHONE ०२२-२३४५६७८९"},

		{"a word far in front", "अगर कोई दिक्कत हो तो मोबाइल पर बात कीजिए, नंबर है 1234567890", "PHONE 1234567890"},
		{"a word far behind", "1234567890 यह नंबर मेरे भाई के पुराने फोन का है", "PHONE 1234567890"},
		{"phone with a dot, as one sign", "\u095eोन 1234567890", "PHONE 1234567890"},
		{"phone with a dot, as two signs", "फ\u093cोन 1234567890", "PHONE 1234567890"},
		{"mobile, another spelling", "मोबाईल नं. १२३४५६७८९०", "PHONE १२३४५६७८९०"},
		{"call", "मुझे 1234567890 पर कॉल करें", "PHONE 1234567890"},
		{"contact", "संपर्क करें: 1234567890", "PHONE 1234567890"},
		{"contact, another spelling", "सम्पर्क सूत्र 1234567890", "PHONE 1234567890"},
		{"WhatsApp", "व्हाट्सएप नंबर 1234567890", "PHONE 1234567890"},
		{"WhatsApp, another spelling", "वॉट्सऐप 1234567890", "PHONE 1234567890"},
		{"SMS", "1234567890 पर एसएमएस भेजें", "PHONE 1234567890"},
		{"the official word", "दूरभाष 1234567890", "PHONE 1234567890"},

		{"Aadhaar in groups", "आधार नंबर १२३४ ५६७८ ९०१२", "AADHAAR १२३४ ५६७८ ९०१२"},
		{"Aadhaar, a word far in front", "मेरे आधार कार्ड पर जो नंबर लिखा हुआ है वह 123456789012 है", "AADHAAR 123456789012"},
		{"Aadhaar, another word", "यूआईडी १२३४५६७८९०१२", "AADHAAR १२३४५६७८९०१२"},
		{"PAN", "मेरा पैन ABCDE१२३४F है", "PAN ABCDE१२३४F"},
		{"email", "मुझे asha@example.com पर लिखें।", "EMAIL asha@example.com"},
		{"Hindi in Latin letters", "mera phone number hai 1234567890", "PHONE 1234567890"},

		{"all together", "मैं आशा हूँ, फोन ९८७६५ ४३२१०, ईमेल asha@example.com, आधार १२३४ ५६७८ ९०१२, पैन ABCDE1234F",
			"PHONE ९८७६५ ४३२१०|EMAIL asha@example.com|AADHAAR १२३४ ५६७८ ९०१२|PAN ABCDE1234F"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if found := strings.Join(describe(testCase.text), "|"); found != testCase.expected {
				t.Errorf("found %q, not %q", found, testCase.expected)
			}
		})
	}
}

func TestOrdinaryNumbersInHindiStay(t *testing.T) {
	for name, text := range map[string]string{
		"an order":                        "मेरा ऑर्डर १०४२ कहाँ है?",
		"an order of ten digits":          "ऑर्डर १२३४५६७८९० अभी तक नहीं आया",
		"an order of twelve digits":       "ऑर्डर १२३४५६७८९०१२ अभी तक नहीं आया",
		"an amount":                       "₹१,२३,४५,६७८.५० वापस चाहिए",
		"a date":                          "२६-१२-२०२६ को १०:३० बजे",
		"protocol is no word for a call":  "प्रोटोकॉल १२३४५६७८९०",
		"a word that is really too far":   "फोन खराब हो गया था इसलिए मैंने कल शाम को दुकान पर जाकर नया सामान लिया, ऑर्डर १२३४५६७८९०",
		"three years, which are compared": "२०२१ २०२२ २०२३ की तुलना करो",
	} {
		t.Run(name, func(t *testing.T) {
			if found := describe(text); len(found) != 0 {
				t.Errorf("found %q", found)
			}
		})
	}
}

// The provider gets a placeholder in the middle of a Hindi sentence, and the caller gets back exactly what they wrote.
func TestAHindiNumberComesBackAsItWasWritten(t *testing.T) {
	clean, hidden := hide(t, userSays(`"मेरा नंबर ९८७६५ ४३२१० है।"`))
	if clean != userSays(`"मेरा नंबर [PHONE_1] है।"`) {
		t.Errorf("the provider gets %q", clean)
	}
	if answer := hidden.Restore("जी, [PHONE_1] पर कॉल करेंगे।"); answer != "जी, ९८७६५ ४३२१० पर कॉल करेंगे।" {
		t.Errorf("the caller gets %q", answer)
	}
}
