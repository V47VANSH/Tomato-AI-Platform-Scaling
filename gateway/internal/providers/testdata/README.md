# Recorded answers of real providers

Exact answers to invented questions, one folder for each model. The provider adapter is tested against them, so a provider's habits are caught without
using its quota.

| File | Holds |
|---|---|
| `plain.json`, `streamed.txt` | An answer in words |
| `tool_call.json`, `streamed_tool_call.txt` | A call of the tool `lookup_order` |
| `error_<status>.json` | An error, if one happened while recording |
| `streamed_broken.txt` | A stream that broke in the middle, if one happened while recording |
| `refused_key.json`, `refused_model.json`, `refused_request.json` | The answer to a wrong key, an unknown model and a wrong role, asked on purpose |
| `about.json` | The model, the headers worth reading, and the status of each refusal |

`python scripts/record_provider_answers.py` records what is missing. Delete a file to record it again. Never edit one by hand: then it would no longer
be what the provider sent.

## What they show

All of them call their format OpenAI-compatible. These are the differences the adapter must hide:

| Seen at | Difference | What goes wrong without care |
|---|---|---|
| Gemini, streamed tool call | Ends with `finish_reason: "stop"` instead of `"tool_calls"` | An agent believes the answer is finished and never runs the tool |
| Gemini, streamed tool call | The call has no `index` | An SDK that joins the pieces by index fails |
| Gemini, tool call | Carries a `thought_signature` in `extra_content` | Lost, if we keep only the fields we know. Google may ask for it in the next turn |
| Gemini, streamed | Every chunk repeats the token count so far | Adding them up counts tokens several times |
| Groq, streamed | The final token count comes twice | Same |
| OpenRouter, streamed | `finish_reason` comes twice | The end is handled twice |
| OpenRouter, plain | Blank lines before the JSON, which keep the connection open | None for a JSON reader; a check of the first character fails |
| Gemma | Its reasoning stands in the answer, between `<thought>` and `</thought>` | Customers read it |
| Gemma | Reasoning is counted only in `total_tokens` | The cost is too low if we add prompt and answer |
| Groq and OpenRouter | Reasoning is in a field of its own, `reasoning` | Lost, if we keep only the fields we know |
| Gemini, broken stream | Status 200, some words, then a bare JSON error: no `data: ` before it and no `[DONE]` after it | Half an answer looks like a whole one |
| Gemini, wrong key | Status 400 "bad request", not 401 | The caller is blamed for our key, and no other provider is tried |
| OpenRouter, unknown model | Status 400, not 404 | Same |
| OpenRouter, error | Holds the id of our account. The recorder hides it | A caller learns it, if we pass errors on whole |
| Gemini, error | The error is inside a list: `[{"error": …}]` | The message is not found |
