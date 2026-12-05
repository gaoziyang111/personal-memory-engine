# Changelog

All notable changes to Personal Memory Engine are documented here.

The format is based on Keep a Changelog principles.

## [Unreleased]

### Planned

- Real-provider integration validation.
- Optional local embedding adapter.
- Encryption-at-rest evaluation.
- Additional MCP-compatible client testing.
- Improved conflict-review workflows.

## [0.2.0] - 2026-12-05

### Added

- Deterministic automatic-memory quality gate.
- User fact, preference, plan, state, event, and model-inference classification.
- Long-term, current, transient, and unknown stability metadata.
- Source references, observation timestamps, conversation hashes, and provenance.
- Paraphrase-aware claim normalization and deduplication.
- Current learning-progress update handling.
- Fictional memory-quality evaluation dataset.
- English and Chinese release documentation.
- Apache-2.0 release metadata, LICENSE, NOTICE, and third-party notices.

### Changed

- Episodic events with the same subject now coexist instead of superseding each other.
- Superseded records can no longer be reactivated by ordinary updates.
- Merge history preserves before and after snapshots.
- Markdown and backup operations remain projections or snapshots; SQLite remains authoritative.

### Security

- Expanded secret rejection and release-oriented ignore rules.
- Removed local paths and internal identifiers from public reports.
- Kept internal audit materials outside the default public release set.

## [0.1.0] - 2026-12-05

### Added

- Local SQLite memory storage with FTS5.
- Markdown memory projection.
- Basic CRUD, history, audit, backup, restore, and export.
- MCP stdio server.
- DeepSeek-compatible extraction adapter and local fallback.
- Hybrid retrieval foundation and initial test suite.
