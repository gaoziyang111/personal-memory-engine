# DeepSeek Configuration

DeepSeek exposes an OpenAI-compatible Chat Completions interface. Personal Memory Engine keeps provider-specific settings outside the storage and retrieval modules.

```powershell
$env:DEEPSEEK_API_KEY="<YOUR_LOCAL_KEY>"
$env:PME_LLM_BASE_URL="https://api.deepseek.com"
$env:PME_LLM_MODEL="deepseek-flash"
$env:PME_LLM_JSON_MODE="true"
```

If your account or provider uses another available model name, set `PME_LLM_MODEL` accordingly.

## What the model is used for

- extracting candidate memories
- deriving reasons, tags, subjects and confidence proposals
- optional future consolidation assistance

The model is **not** the authority for:

- writing confirmed memory
- conflict resolution
- duplicate detection
- evidence validation
- secret filtering
- retrieval or persistence

## JSON mode

The client sends:

```json
{"response_format": {"type": "json_object"}}
```

If a compatible provider rejects that parameter, the client retries without it and validates the returned JSON with Pydantic.

## Failure behavior

If the provider is missing, unavailable, returns invalid JSON, or times out:

- existing memory remains readable;
- retrieval remains local;
- extraction falls back to deterministic explicit-statement rules;
- no automatic write to confirmed memory occurs.

## Embeddings

The DeepSeek chat endpoint documented here is not an embedding endpoint. Semantic retrieval requires a separate OpenAI-compatible embedding provider. When embeddings are disabled or unavailable, keyword retrieval is used.

## Security

- Never commit API keys.
- Prefer an OS-level environment variable or secret manager.
- Do not put production keys in test fixtures.
- Rotate a key immediately if it is exposed.
