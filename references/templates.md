# Templates

## Source Note Template

```md
---
id: "src-example"
title: "Example Source Title"
source_path: "raw/example-source.md"
source_hash: "abc123..."
source_type: "markdown"
status: "draft"
created_at: "2026-04-03T00:00:00Z"
updated_at: "2026-04-03T00:00:00Z"
source_date: "2026-04-02"
description: "One-sentence source description."
tags:
  - "topic"
authors:
  - "Unknown"
related_concepts:
  - "../concepts/example-concept.md"
---

# Example Source Title

## Source

- Raw file: [raw/example-source.md](../raw/example-source.md)
- Original source type: `markdown`
- Source date: `2026-04-02`

## Summary

- Summarize the source in 3 to 6 grounded bullets.

## Key Points

- Capture concrete findings, claims, or mechanisms.

## Concepts

- Link reusable concepts that belong in `concepts/`.

## Evidence

- Cite passages, figures, or sections that justify the summary.

## Open Questions

- Record ambiguity, missing metadata, or follow-up work.

## Related Sources

- Link adjacent source notes when overlap matters.
```

## Concept Note Template

```md
---
id: "concept-example"
title: "Example Concept"
status: "draft"
created_at: "2026-04-03T00:00:00Z"
updated_at: "2026-04-03T00:00:00Z"
tags:
  - "topic"
related_sources:
  - "../sources/example-source.md"
aliases:
  - "Alternate Name"
---

# Example Concept

## Definition

State the concept plainly.

## Why It Matters

Explain the operational or research importance.

## Supporting Sources

- [Example Source Title](../sources/example-source.md)

## Variants And Tensions

- Record disagreements, edge cases, or competing definitions.

## Open Questions

- Note unresolved issues worth researching next.

## Related Concepts

- Link nearby concept pages when useful.
```

## Output Note Template

```md
# Briefing Title

## Question

State the query that produced this artifact.

## Answer

Provide a concise answer grounded in source or concept links.

## Evidence Trail

- [Example Source Title](../sources/example-source.md)
- [Example Concept](../concepts/example-concept.md)

## Follow-Ups

- List the next questions worth asking.
```
