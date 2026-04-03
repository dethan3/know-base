# Concept Synthesis

## Goal

Turn recurring concepts from `sources/*.md` into grounded `concepts/*.md` notes.

## Workflow

1. Run `scripts/concept_synthesis.py queue <kb-root>`.
2. Inspect `state/concept_synthesis_queue.json`.
3. For one concept, run either:
   - `scripts/concept_synthesis.py context <kb-root> <concept>`
   - `scripts/concept_synthesis.py prompt <kb-root> <concept>`
4. To auto-draft concept notes, run:
   - `scripts/concept_synthesis.py synthesize <kb-root>`
5. Rebuild indexes with `scripts/rebuild_indexes.py`.
6. Validate with `scripts/lint_kb.py`.

## Candidate Rules

- Prefer concepts that appear in at least two source notes.
- Reuse an existing concept note when the slug already exists.
- Merge alias spellings into one concept instead of creating near-duplicates.

## Rewrite Standard

- Keep the concept definition cross-source and evidence-backed.
- Keep `related_sources` relative to the concept note location.
- Use `aliases` only for labels already present in source notes.
- Avoid writing a concept note that is just a copy of one source summary.
