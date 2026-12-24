package guardrails

import (
	"slices"
	"strings"
	"testing"
)

// describe returns what was found, as "PHONE 98765 43210".
func describe(text string) []string {
	var found []string
	for _, finding := range findPersonalData(text) {
		found = append(found, string(finding.kind)+" "+text[finding.start:finding.end])
	}
	return found
}

// All numbers and names here are invented.
func TestPersonalDataIsFound(t *testing.T) {
	cases := []struct{ name, text, expected string }{
		{"mobile", "call 9876543210 now", "PHONE 9876543210"},
		{"mobile, lowest first digit", "6000000000", "PHONE 6000000000"},
		{"mobile in two groups", "98765 43210", "PHONE 98765 43210"},
		{"mobile with a dash", "98765-43210", "PHONE 98765-43210"},
		{"mobile in three groups", "987-654-3210", "PHONE 987-654-3210"},
		{"mobile, 4 3 3", "9876 543 210", "PHONE 9876 543 210"},
		{"mobile, 4 6", "9876-543210", "PHONE 9876-543210"},
		{"mobile with 0", "09876543210", "PHONE 09876543210"},
		{"mobile with 91", "919876543210", "PHONE 919876543210"},
		{"mobile with 91 and dash", "91-9876543210", "PHONE 91-9876543210"},
		{"with +91", "+919876543210", "PHONE +919876543210"},
		{"with +91 and spaces", "+91 98765 43210", "PHONE +91 98765 43210"},
		{"with +91 in unusual groups", "+91 98 76 54 32 10", "PHONE +91 98 76 54 32 10"},
		{"with +91 in brackets", "+91 (98765) 43210", "PHONE +91 (98765) 43210"},
		{"with +91, a count behind it", "+91 9876543210 2 times", "PHONE +91 9876543210"},
		{"with 0091", "0091 9876543210", "PHONE 0091 9876543210"},
		{"spelled out", "9 8 7 6 5 4 3 2 1 0", "PHONE 9 8 7 6 5 4 3 2 1 0"},
		{"landline", "022-23456789", "PHONE 022-23456789"},
		{"landline in groups", "080 2345 6789", "PHONE 080 2345 6789"},
		{"landline of a smaller town", "0522-2345678", "PHONE 0522-2345678"},
		{"another country", "+1 (415) 555-2671", "PHONE +1 (415) 555-2671"},
		{"another country, no groups", "+447911123456", "PHONE +447911123456"},
		{"the shortest number of another country", "+290 12345", "PHONE +290 12345"},
		{"North America", "(415) 555-2671", "PHONE (415) 555-2671"},
		{"North America with dots", "415.555.2671", "PHONE 415.555.2671"},
		{"invented, with a word before", "my phone number is 1234567890", "PHONE 1234567890"},
		{"invented, with a word behind", "1234567890 is my mobile", "PHONE 1234567890"},
		{"invented, in JSON", `{"phone_number": "1234567890"}`, "PHONE 1234567890"},
		{"invented, in Hindi", "मेरा फोन 12345 67890", "PHONE 12345 67890"},
		{"right after a word", "mob9876543210", "PHONE 9876543210"},
		{"after another number", "1 98765 43210", "PHONE 98765 43210"},
		{"at the end of a sentence", "It is 9876543210.", "PHONE 9876543210"},
		{"Hindi digits", "फोन ९८७६५ ४३२१०", "PHONE ९८७६५ ४३२१०"},
		{"wide digits", "９８７６５４３２１０", "PHONE ９８７６５４３２１０"},
		{"an invisible sign inside", "98765\u200b43210", "PHONE 98765\u200b43210"},
		{"a long dash inside", "98765–43210", "PHONE 98765–43210"},
		{"a space that does not break", "98765\u00a043210", "PHONE 98765\u00a043210"},
		{"Hindi text right behind", "9876543210पर", "PHONE 9876543210"},

		{"email", "write to asha@example.com.", "EMAIL asha@example.com"},
		{"email with everything", "a.b+c_d%e-f@mail.example.co.in", "EMAIL a.b+c_d%e-f@mail.example.co.in"},
		{"two emails", "a@b.in, c@d.in", "EMAIL a@b.in|EMAIL c@d.in"},
		{"a phone number right behind an email", "a@b.in+919876543210", "EMAIL a@b.in|PHONE +919876543210"},
		{"two phone numbers without a space", "9876543210+919876543210", "PHONE 9876543210|PHONE +919876543210"},
		{"after a point that belongs to nothing", ".9876543210", "PHONE 9876543210"},
		{"email in quotes", `{"to":"asha@example.com"}`, "EMAIL asha@example.com"},
		{"email in Hindi", "आशा@उदाहरण.भारत", "EMAIL आशा@उदाहरण.भारत"},
		{"email with a phone number in it", "9876543210@example.com", "EMAIL 9876543210@example.com"},

		{"Aadhaar in groups, wrong check digit", "1234 5678 9012", "AADHAAR 1234 5678 9012"},
		{"Aadhaar with dashes", "9999-8888-7777", "AADHAAR 9999-8888-7777"},
		{"Aadhaar, right check digit", "id 999941057058", "AADHAAR 999941057058"},
		{"Aadhaar, wrong check digit, a word before", "Aadhaar: 123456789012", "AADHAAR 123456789012"},
		{"Aadhaar, wrong check digit, a word behind", "123456789012 is my aadhar", "AADHAAR 123456789012"},
		{"Aadhaar, another word", "UID 123456789012", "AADHAAR 123456789012"},
		{"Aadhaar in Hindi", "आधार १२३४५६७८९०१२", "AADHAAR १२३४५६७८९०१२"},
		{"Aadhaar with a year behind", "1234 5678 9012 2024", "AADHAAR 1234 5678 9012"},
		{"Aadhaar that looks like years, with a word", "Aadhaar 2021 2022 2023", "AADHAAR 2021 2022 2023"},

		{"PAN", "PAN ABCDE1234F", "PAN ABCDE1234F"},
		{"PAN in small letters", "abcde1234f", "PAN abcde1234f"},
		{"PAN in groups", "ABCDE 1234 F", "PAN ABCDE 1234 F"},
		{"PAN in wide letters", "ＡＢＣＤＥ1234Ｆ", "PAN ＡＢＣＤＥ1234Ｆ"},

		{"all together", "Asha, 9876543210, asha@example.com, 1234 5678 9012, ABCDE1234F",
			"PHONE 9876543210|EMAIL asha@example.com|AADHAAR 1234 5678 9012|PAN ABCDE1234F"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if found := strings.Join(describe(testCase.text), "|"); found != testCase.expected {
				t.Errorf("found %q, not %q", found, testCase.expected)
			}
		})
	}
}

func TestOrdinaryNumbersStay(t *testing.T) {
	cases := []struct{ name, text string }{
		{"empty", ""},
		{"an amount", "₹1,23,45,678.50"},
		{"numbers to add", "add 75 82 59 12 53"},
		{"measurements", "7.5 8.25 9.125 33"},
		{"a time in seconds", "1766620800"},
		{"a time in milliseconds", "1766620800000"},
		{"an order", "order 1042"},
		{"an order of ten digits", "order 1234567890"},
		{"an order of twelve digits", "order 123456789012"},
		{"eleven digits", "98765432101"},
		{"nine digits", "987654321"},
		{"inside a code", "3f9876543210"},
		{"the beginning of a code", "9876543210ab"},
		{"after a point", "0.9876543210"},
		{"before a point", "9876543210.50"},
		{"three years", "compare 2021 2022 2023"},
		{"a date and time", "2026-12-24 10:30:00"},
		{"an address in a network", "192.168.100.200"},
		{"a free number", "1800-123-4567"},
		{"tell is no word for a phone", "tell me about 1234567890"},
		{"fluid is no word for Aadhaar", "fluid 123456789012"},
		{"a name without a point", "asha@okbank"},
		{"code", "@decorator and a @ b"},
		{"a longer word", "XABCDE1234F and ABCDE1234FG"},
		{"small letters in groups", "table 2024 a"},
		{"too few digits of a landline", "022-234-5678"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if found := describe(testCase.text); len(found) != 0 {
				t.Errorf("found %q", found)
			}
		})
	}
}

// Every single wrong digit must be noticed. That is what the check digit is for, and it proves all of both tables.
func TestTheCheckDigit(t *testing.T) {
	right := []string{"2363", "999941057058", "9999 4105 7058", "0"}
	for _, number := range right {
		if !hasRightCheckDigit(number) {
			t.Errorf("%s was refused", number)
		}
	}
	number := []byte("999941057058")
	for position, original := range number {
		for digit := byte('0'); digit <= '9'; digit++ {
			number[position] = digit
			if hasRightCheckDigit(string(number)) != (digit == original) {
				t.Errorf("%s was judged wrongly", number)
			}
		}
		number[position] = original
	}
}

func TestWhichSignsMayTouchANumber(t *testing.T) {
	for sign := byte(' '); sign <= '~'; sign++ {
		isPartOfCode := sign >= '0' && sign <= '9' || sign >= 'a' && sign <= 'z' || sign >= 'A' && sign <= 'Z' || sign == '_'
		if isFound := len(describe("9876543210"+string(sign))) == 1; isFound == isPartOfCode {
			t.Errorf("with %c behind it: found is %t", sign, isFound)
		}
	}
}

func TestSignsBecomeTheUsualOnes(t *testing.T) {
	for sign, expected := range map[rune]string{
		'！': "!", '～': "~", 'Ａ': "A", '\u00a0': " ", '\u3000': " ", '—': "-", '\u200b': "", '\ufeff': "",
		'\uff00': "\uff00", '｟': "｟", 'क': "क", '₹': "₹", 'é': "é",
	} {
		if plain := makePlain(string(sign)); plain.text != expected {
			t.Errorf("%q became %q, not %q", sign, plain.text, expected)
		}
	}
}

func TestEveryKindOfDigitHasItsValue(t *testing.T) {
	zeros := []rune{'०', '০', '੦', '૦', '௦', '౦', '೦', '൦', '٠', '０', '𝟎', '𝟘', '𝟶'} // Hindi, Bengali, …, three mathematical ones
	for _, zero := range zeros {
		for value := range rune(10) {
			if usual, isKnown := usualSign(zero + value); !isKnown || usual != byte('0'+value) {
				t.Errorf("%c became %q", zero+value, usual)
			}
		}
	}
}

func TestAWordCountsOnlyNearTheNumber(t *testing.T) {
	near := "phone" + strings.Repeat(" ", 42) + " 1234567890"
	far := "phone" + strings.Repeat(" ", 48) + " 1234567890"
	if len(describe(near)) != 1 || len(describe(far)) != 0 {
		t.Errorf("near: %q, far: %q", describe(near), describe(far))
	}
}

func TestFindingsAreInTheOrderOfTheText(t *testing.T) {
	found := describe("1234 5678 9012 9876543210 a@b.in")
	if !slices.Equal(found, []string{"AADHAAR 1234 5678 9012", "PHONE 9876543210", "EMAIL a@b.in"}) {
		t.Errorf("found %q", found)
	}
}

func BenchmarkATextWithoutPersonalData(b *testing.B) {
	text := strings.Repeat("The order 1042 of 24 December arrived 35 minutes late and cost ₹740. ", 150) // 10 KB
	b.SetBytes(int64(len(text)))
	for b.Loop() {
		findPersonalData(text)
	}
}
