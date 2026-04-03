# Source Synthesis

## Goal

Turn each scaffolded `sources/*.md` file into a grounded source note backed by the corresponding file in `raw/`.

## Workflow

1. Run `scripts/source_synthesis.py queue <kb-root>`.
2. Inspect `state/source_synthesis_queue.json`.
3. For each queued note, run either:
   - `scripts/source_synthesis.py prompt <kb-root> <source-note>`
   - `scripts/source_synthesis.py context <kb-root> <source-note> --json`
   - `scripts/source_synthesis.py synthesize <kb-root>` for deterministic first-pass drafting
4. Rewrite the source note with the AI using the emitted prompt or context.
5. Run `scripts/rebuild_indexes.py`.
6. Run `scripts/lint_kb.py`.

## Rewrite Standard

- Preserve the file path and markdown structure.
- Preserve `id`, `source_path`, `source_hash`, and `source_type` unless they are clearly wrong.
- Update `title`, `authors`, `tags`, `description`, and `source_date` only from evidence in the raw source.
- Set `status` to `fresh` only when the note is grounded and contains no TODO markers.
- Leave `related_concepts` empty unless the relevant concept page already exists.
- Remove placeholder text when the source does not justify a claim.

## Section Expectations

`Summary`
- 3 to 6 grounded bullets.

`Key Points`
- Concrete claims, mechanisms, methods, or findings from the source.

`Concepts`
- Candidate reusable concepts or links to existing concept pages.

`Evidence`
- Quotes, passages, section references, or structural hints that justify the summary.

`Open Questions`
- Ambiguity, contradictions, or next-step questions that remain unresolved.

`Related Sources`
- Link only to nearby source notes that actually overlap.
