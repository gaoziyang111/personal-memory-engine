# Roadmap

## Phase 2.1 - Real-provider validation

- Run extraction against the configured DeepSeek model with a local API key.
- Calibrate confidence thresholds and JSON prompt against model outputs.
- Add recorded fixtures for provider regression tests.

## Phase 3.1 - Embeddings

- Add a local embedding adapter (for example, ONNX/GGUF model) that preserves fully local operation.
- Backfill and version embeddings per model.
- Add reciprocal-rank fusion tuning and semantic quality evaluation.

## Phase 3.2 - Consolidation assistance

- Use an LLM only to propose duplicate/conflict groupings.
- Keep deterministic local validation as the final write authority.
- Add a user-resolution workflow for uncertain conflicts.

## Phase 3.3 - Agent integration

- Add project-level agent instructions and task hooks where the client supports them.
- Expose a compact "start task" and "end task" workflow.
- Add an optional prompt-context injection helper without bypassing client capabilities.

## Phase 4.1 - Durability

- Encrypted SQLite option (SQLCipher or application-level envelope encryption).
- Backup rotation and off-device synchronization.
- Crash/fault-injection tests and concurrent-agent tests.

## Phase 4.2 - Productization

- Desktop UI for candidate review and conflict resolution.
- Multi-user/multi-agent namespace isolation.
- Import from ChatGPT/Claude memory exports.
- Package as a standalone executable to avoid Python setup friction.
