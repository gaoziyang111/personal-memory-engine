# Automatic Memory Quality

This document describes the automatic-memory quality layer added to Personal Memory Engine.

## 1. What makes information worth remembering?

Every model proposal passes a deterministic local quality gate before entering the pending candidate queue. The gate evaluates:

- **Evidence**: an exact quote must exist in the original conversation.
- **User voice**: the quote must be first-person or occur on an explicit `User:` line.
- **Durability**: stable preference/fact/plan, current state, or transient activity.
- **Specificity**: concrete, self-contained statements score higher than vague statements.
- **Model confidence and importance**: used as secondary signals, never as the final authority.
- **Safety**: credential-like content is rejected.
- **Duplicate status**: exact and paraphrase-level duplicates are suppressed.

The quality score is stored on each candidate. A low score does not override an explicit user statement automatically; it causes the item to remain pending or be discarded when it is clearly transient, hypothetical, a question, or assistant speculation.

## 2. User facts, preferences, plans, state and model inference

The model must label each proposal as one of:

| Assertion type | Meaning | Example |
|---|---|---|
| `user_fact` | Explicit stable user fact/background | "I have five years of Python experience." |
| `user_preference` | Explicit preference or style | "I prefer concise explanations." |
| `user_plan` | Explicit goal or intended future action | "My goal is to become an AI architect." |
| `user_state` | Current, mutable state/progress | "I am currently learning Rust." |
| `episodic_event` | Past event, decision, conclusion or lesson | "We decided Atlas will use SQLite." |
| `model_inference` | Assistant inference or speculation | "You probably want to become a researcher." |

Local code reclassifies inconsistent model labels. `model_inference` and evidence from an assistant/model line are discarded and never become candidates.

The **stability** field distinguishes:

- `long_term`
- `current`
- `transient`
- `unknown`

Current learning progress is stored as `state/current`, not as a profile fact. A one-off study session is normally discarded as transient. A concrete milestone may be stored as current state and later superseded by newer progress.

## 3. Same fact expressed differently

`memory_engine.text.claim_terms()` performs local canonicalization of common paraphrases:

- prefer / like / love / favorite
- goal / objective / aim
- learn / study
- brief / short / concise
- answer / explanation
- common Chinese equivalents

Candidate deduplication uses:

1. normalized exact hash;
2. canonical claim-token signature;
3. category + subject similarity;
4. higher similarity thresholds for state/plan/event updates so genuine progress changes are not mistaken for duplicates.

An explicit goal-change phrase such as "I changed my goal" bypasses paraphrase deduplication.

## 4. Goal changes

Goals use a stable subject. When a user explicitly replaces a current goal:

1. the new candidate is created;
2. after user confirmation, the old goal becomes `superseded`;
3. the new goal becomes `active`;
4. a history entry records both snapshots and `superseded_by`;
5. old goals remain available for audit but are excluded from normal retrieval.

Different categories never overwrite each other.

## 5. Short-term learning progress

Learning state extraction is guarded in three ways:

- current learning statements are forced to `state/current`;
- one-off "studied for two hours today" activity is discarded as transient;
- new progress with the same learning subject supersedes the previous current state instead of creating a duplicate or polluting profile memory.

## 6. Source and time provenance

Accepted memories preserve:

- `source`
- `source_ref`
- `observed_at`
- `created_at`
- `updated_at`
- `last_accessed_at`
- `assertion_type`
- `stability`
- `quality_score`
- `metadata.provenance.conversation_hash`
- `metadata.provenance.evidence_quote`
- `metadata.provenance.extractor`
- `metadata.provenance.extractor_model`

The source ref defaults to a conversation-hash identifier when the caller does not provide one.

## 7. Preventing pollution

The formal memory table is never written directly by extraction. All extraction results are pending candidates.

Additional safeguards:

- credentials and secrets are rejected;
- exact user evidence is required;
- assistant speculation is discarded;
- hypothetical/future conditionals are discarded;
- one-off activities are discarded unless they contain a durable decision or lesson;
- uncertain explicit statements are retained as pending candidates with reduced confidence;
- candidate acceptance requires `user_confirmed=true`;
- duplicate/conflict rules run again during acceptance;
- every create/discard/accept/reject action is audited.

## 8. Quality dataset and evaluation

Dataset: `docs/memory-quality-dataset.json`

It contains realistic simulated bilingual-style conversations covering:

- durable preference;
- background fact;
- long-term goal;
- current learning and learning milestone;
- one-off study;
- ephemeral question;
- assistant speculation;
- uncertain plan;
- project decision;
- hypothetical statement;
- fabricated evidence;
- credential content;
- paraphrase deduplication;
- goal replacement;
- learning-progress replacement.

Run:

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
```

Report: `docs/memory-quality-report.md`.

Current result on the checked-in dataset:

- extraction precision: 1.000
- extraction recall: 1.000
- classification accuracy: 1.000
- provenance completeness: 1.000
- transient/speculative rejection rate: 1.000
- all extracted items remained pending: true
- paraphrase deduplication: passed
- goal-change supersession: passed
- current learning-progress update: passed

These figures use deterministic mock LLM responses. The quality gate, evidence checks, deduplication, SQLite updates and history path are real.
