# Changelog

All notable changes to Personal Memory Engine are documented here.

The format is based on Keep a Changelog principles.

## [0.2.0a1] - 2026-12-10

### Added

- GitHub Actions CI for Windows and Ubuntu on Python 3.12.
- Added distribution build and wheel-install verification to CI.
- Added a manual release-candidate workflow that uploads artifacts without publishing a release.
- Added the `build` development dependency and a documented release process.
- Added a current 185-test report while preserving the historical 0.1.0 report.
- Added public Evolution user, architecture, and testing documentation for the experimental subsystem.
- Documented the separate Evolution database, nine Agent-safe MCP tools, explicit migration, and local approval-only execution boundary.
- Terminal MCP demonstration transcript and GIF recording guide.
- Explicit real-versus-mock test evidence in the public test report.
- User data isolation guidance in security and privacy documentation.

### Changed

- Aligned package and documentation version metadata with the published `v0.1.0` tag.
- Improved English and Chinese README navigation, cross-session scenarios and limitations.
- Removed release-artifact placeholder text without inventing a legal copyright holder.

### Planned

- Real-provider integration validation.
- Optional local embedding adapter.
- Encryption-at-rest evaluation.
- Additional MCP-compatible client testing.
- Improved conflict-review workflows.

## [0.1.0] - 2026-12-05

### Added

- Local SQLite memory storage with FTS5.
- Markdown memory projection.
- CRUD, history, audit, backup, restore, and export.
- MCP stdio server and DeepSeek-compatible extraction adapter.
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
