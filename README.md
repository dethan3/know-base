# Know-Base

Know-Base is a local-first knowledge-base compiler. It turns raw research material into a structured markdown knowledge system with deterministic filesystem operations, automated drafting, concept synthesis, derived indexes, and validation.

The project started from the workflow ideas in [LLM_Knowledge_Bases.md](../LLM_Knowledge_Bases.md) and [elvis.md](../elvis.md): treat raw material as source truth, compile it into a wiki-like corpus, and make knowledge organization feel more like an industrial pipeline than manual note taking.

## What It Does

- Ingests raw files into a stable `raw/` layer and records them in a manifest.
- Scaffolds one normalized source note per raw document.
- Auto-drafts source notes from the raw material.
- Groups recurring concepts across source notes and drafts concept pages.
- Rebuilds derived indexes for topics, authors, timelines, and glossary terms.
- Validates the knowledge base for stale hashes, broken links, duplicate ids, and unfinished notes.

## Project Layout

- [`SKILL.md`](./SKILL.md): Skill definition and workflow.
- [`scripts/`](./scripts): Python automation scripts.
- [`references/`](./references): Schema, templates, and synthesis references.
- [`agents/openai.yaml`](./agents/openai.yaml): UI-facing skill metadata.
- [`LLM_Knowledge_Bases.md`](../LLM_Knowledge_Bases.md): Source material used to shape the workflow.
- [`elvis.md`](../elvis.md): Companion source material used to shape the workflow.

## Core Workflow

1. Ingest raw material into `raw/`.
2. Compile missing or stale `sources/*.md`.
3. Synthesize grounded source notes.
4. Synthesize cross-source `concepts/*.md`.
5. Rebuild derived indexes.
6. Lint the knowledge base until it is clean.

## Quick Start

From the `know-base/` directory, create a knowledge base root anywhere on disk, then run the full pipeline in one command:

```bash
python3 scripts/run_pipeline.py /tmp/my-kb --inputs ./notes ./papers/article.md
```

Or run each step manually:

```bash
python3 scripts/ingest_sources.py /tmp/my-kb ./notes ./papers/article.md
python3 scripts/compile_kb.py /tmp/my-kb
python3 scripts/source_synthesis.py synthesize /tmp/my-kb
python3 scripts/concept_synthesis.py synthesize /tmp/my-kb
python3 scripts/rebuild_indexes.py /tmp/my-kb
python3 scripts/lint_kb.py /tmp/my-kb
```

To resume from a specific step after a failure:

```bash
python3 scripts/run_pipeline.py /tmp/my-kb --from-step concept-synthesize
```

## Generated Knowledge Base Structure

Know-Base manages these directories inside a target knowledge-base root:

- `raw/`: Immutable ingested source files.
- `sources/`: One normalized source note per raw file.
- `concepts/`: Cross-source concept pages.
- `indexes/`: Derived indexes regenerated from notes.
- `outputs/`: Query-specific artifacts such as briefings or reports.
- `assets/`: Local images and attachments.
- `state/`: Manifests, queues, reports, and compile metadata.

## Key Scripts

- [`run_pipeline.py`](./scripts/run_pipeline.py): Runs the full pipeline in order with optional `--from-step` resume and `--limit` controls.
- [`ingest_sources.py`](./scripts/ingest_sources.py): Imports files and updates `state/raw_manifest.json`.
- [`compile_kb.py`](./scripts/compile_kb.py): Builds source-note scaffolds and compile plans.
- [`source_synthesis.py`](./scripts/source_synthesis.py): Queues, inspects, prompts, and auto-drafts source notes.
- [`concept_synthesis.py`](./scripts/concept_synthesis.py): Queues, inspects, prompts, and auto-drafts concept notes. Skips already-fresh notes unless `--force` is passed.
- [`rebuild_indexes.py`](./scripts/rebuild_indexes.py): Rebuilds topics, authors, timeline, and glossary indexes.
- [`lint_kb.py`](./scripts/lint_kb.py): Checks integrity, broken links, stale hashes, and warns when concept notes reference stale sources.

## Skill Usage

The skill name is `$know-base`.

Typical invocation:

```text
Use $know-base to ingest these raw markdown exports and build a maintained markdown knowledge base.
```

## Current Status

Know-Base is functionally complete as a v2 pipeline:

- deterministic ingest, compile, rebuild, and lint steps are implemented
- source-note and concept-note synthesis steps are implemented
- `run_pipeline.py` orchestrates the full pipeline with `--from-step` resume support
- concept synthesis is incremental by default: already-fresh notes are skipped unless `--force` is passed
- lint propagates stale signals from source notes to concept notes that reference them
- concept extraction supports domain-specific keyword extension via `state/domain_keywords.json`
- the end-to-end workflow has been smoke-tested on the sample corpus in this repository
