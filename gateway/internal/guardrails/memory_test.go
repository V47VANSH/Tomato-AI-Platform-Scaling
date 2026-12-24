package guardrails

// Schemas and long texts can ask for more memory than a computer has. If one of our limits breaks, this ends the tests.
import _ "tomato-ai-platform/gateway/internal/memoryguard"
