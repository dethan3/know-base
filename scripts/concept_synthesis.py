#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from kb_common import (
    ensure_kb_structure,
    extract_section_bullets,
    normalize_concept_label,
    parse_frontmatter,
    read_text,
    rel_link,
    render_frontmatter,
    split_sentences,
    utcnow_iso,
    write_json,
)

GENERIC_CONCEPTS = {
    "Authors",
    "Clippings",
    "Data",
    "IDE",
    "Metadata",
    "Output",
    "Overview",
    "Source",
    "Tags",
    "Thread",
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Queue, inspect, and draft concept notes from synthesized source notes."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    queue_parser = subparsers.add_parser("queue", help="Build the concept synthesis queue.")
    queue_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    queue_parser.add_argument("--min-sources", type=int, default=2, help="Minimum supporting source count.")
    queue_parser.add_argument("--limit", type=int, default=0, help="Optional max number of concepts to keep.")
    queue_parser.add_argument("--json", action="store_true", help="Print the generated queue as JSON.")

    context_parser = subparsers.add_parser("context", help="Emit a context bundle for one concept candidate.")
    context_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    context_parser.add_argument("concept", help="Concept label or concept note path.")
    context_parser.add_argument("--min-sources", type=int, default=2)
    context_parser.add_argument("--json", action="store_true", help="Print JSON instead of markdown.")

    prompt_parser = subparsers.add_parser("prompt", help="Emit an AI prompt for one concept candidate.")
    prompt_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    prompt_parser.add_argument("concept", help="Concept label or concept note path.")
    prompt_parser.add_argument("--min-sources", type=int, default=2)

    synthesize_parser = subparsers.add_parser("synthesize", help="Auto-draft concept notes.")
    synthesize_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    synthesize_parser.add_argument("concepts", nargs="*", help="Optional concept labels to synthesize.")
    synthesize_parser.add_argument("--min-sources", type=int, default=2)
    synthesize_parser.add_argument("--limit", type=int, default=0)
    synthesize_parser.add_argument("--stdout", action="store_true", help="Print drafted markdown instead of writing files.")
    synthesize_parser.add_argument("--force", action="store_true", help="Overwrite concept notes that are already marked fresh.")

    args = parser.parse_args()

    if args.command == "queue":
        return _queue_command(args)
    if args.command == "context":
        return _context_command(args)
    if args.command == "prompt":
        return _prompt_command(args)
    if args.command == "synthesize":
        return _synthesize_command(args)
    parser.error(f"Unknown command: {args.command}")
    return 2


def _queue_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    payload = _build_queue_payload(kb_root, args.min_sources, args.limit)
    queue_path = kb_root / "state" / "concept_synthesis_queue.json"
    write_json(queue_path, payload)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Knowledge base root: {kb_root}")
        print(f"Queued concepts: {payload['item_count']}")
        print(f"Queue written: {queue_path}")
    return 0


def _context_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    queue_payload = _build_queue_payload(kb_root, args.min_sources, 0)
    item = _resolve_queue_item(queue_payload["items"], args.concept)
    bundle = _build_context_bundle(kb_root, item)
    if args.json:
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
    else:
        print(_render_context_markdown(bundle))
    return 0


def _prompt_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    queue_payload = _build_queue_payload(kb_root, args.min_sources, 0)
    item = _resolve_queue_item(queue_payload["items"], args.concept)
    bundle = _build_context_bundle(kb_root, item)
    print(_render_prompt(bundle))
    return 0


def _synthesize_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    queue_payload = _build_queue_payload(kb_root, args.min_sources, args.limit if not args.concepts else 0)
    items = queue_payload["items"]
    if args.concepts:
        items = [_resolve_queue_item(items, concept) for concept in args.concepts]

    drafted = []
    skipped = 0
    for item in items:
        concept_path = kb_root / "concepts" / f"{item['slug']}.md"
        if not args.force and concept_path.exists():
            existing_frontmatter, _ = parse_frontmatter(read_text(concept_path))
            if str(existing_frontmatter.get("status") or "") == "fresh":
                skipped += 1
                continue
        bundle = _build_context_bundle(kb_root, item)
        drafted_text = _draft_concept_note(kb_root, concept_path, bundle)
        drafted.append(concept_path.relative_to(kb_root).as_posix())
        if args.stdout:
            print(f"<!-- {concept_path.relative_to(kb_root).as_posix()} -->")
            print(drafted_text)
            print()
        else:
            concept_path.write_text(drafted_text, encoding="utf-8")

    write_json(
        kb_root / "state" / "concept_synthesis_report.json",
        {
            "generated_at": utcnow_iso(),
            "item_count": len(drafted),
            "items": drafted,
        },
    )

    if not args.stdout:
        print(f"Knowledge base root: {kb_root}")
        print(f"Concept notes synthesized: {len(drafted)}")
        print(f"Concept notes skipped (already fresh): {skipped}")
        print(f"Report written: {kb_root / 'state' / 'concept_synthesis_report.json'}")
    return 0


def _build_queue_payload(kb_root: Path, min_sources: int, limit: int) -> dict:
    groups = _group_concepts(kb_root)
    items = []
    for slug, group in groups.items():
        if len(group["sources"]) < min_sources and not group["existing_note"]:
            continue
        items.append(
            {
                "aliases": sorted(group["aliases"]),
                "existing_note": group["existing_note"],
                "priority": len(group["sources"]) * 10 + len(group["aliases"]),
                "slug": slug,
                "source_count": len(group["sources"]),
                "sources": sorted(group["sources"]),
                "title": group["title"],
            }
        )
    items.sort(key=lambda item: (-item["priority"], item["title"].lower()))
    if limit > 0:
        items = items[:limit]
    return {
        "generated_at": utcnow_iso(),
        "item_count": len(items),
        "items": items,
        "min_sources": min_sources,
    }


def _group_concepts(kb_root: Path) -> dict[str, dict]:
    groups: dict[str, dict] = {}
    for path in sorted((kb_root / "sources").glob("*.md")):
        frontmatter, body = parse_frontmatter(read_text(path))
        raw_candidates = extract_section_bullets(body, "Concepts")
        candidates = [_normalize_candidate(candidate) for candidate in raw_candidates]
        if not candidates:
            candidates = [normalize_concept_label(tag) for tag in frontmatter.get("tags", []) if str(tag).strip()]
        for label in candidates:
            if not label or label in GENERIC_CONCEPTS:
                continue
            slug = _slugify(label)
            group = groups.setdefault(
                slug,
                {
                    "aliases": set(),
                    "existing_note": "",
                    "sources": set(),
                    "title": label,
                },
            )
            group["aliases"].add(label)
            group["sources"].add(path.relative_to(kb_root).as_posix())
            if not group["title"] or len(label) > len(group["title"]):
                group["title"] = label

    for concept_path in sorted((kb_root / "concepts").glob("*.md")):
        frontmatter, _ = parse_frontmatter(read_text(concept_path))
        title = str(frontmatter.get("title") or concept_path.stem)
        slug = _slugify(title)
        group = groups.setdefault(
            slug,
            {
                "aliases": set(),
                "existing_note": concept_path.relative_to(kb_root).as_posix(),
                "sources": set(),
                "title": title,
            },
        )
        group["aliases"].add(title)
        group["existing_note"] = concept_path.relative_to(kb_root).as_posix()
        for alias in frontmatter.get("aliases", []):
            if str(alias).strip():
                group["aliases"].add(str(alias).strip())
        for related in frontmatter.get("related_sources", []):
            if str(related).strip():
                related_path = (concept_path.parent / str(related)).resolve()
                if related_path.exists():
                    group["sources"].add(related_path.relative_to(kb_root).as_posix())

    return groups


def _resolve_queue_item(items: list[dict], concept_ref: str) -> dict:
    ref_slug = _slugify(concept_ref)
    for item in items:
        if item["slug"] == ref_slug or item["title"].lower() == concept_ref.lower():
            return item
        if any(alias.lower() == concept_ref.lower() for alias in item.get("aliases", [])):
            return item
    raise SystemExit(f"Unable to resolve concept candidate: {concept_ref}")


def _build_context_bundle(kb_root: Path, item: dict) -> dict:
    supporting_sources = []
    for source_rel in item["sources"]:
        path = kb_root / source_rel
        frontmatter, body = parse_frontmatter(read_text(path))
        supporting_sources.append(
            {
                "concepts": [_normalize_candidate(candidate) for candidate in extract_section_bullets(body, "Concepts")],
                "evidence": extract_section_bullets(body, "Evidence")[:4],
                "key_points": extract_section_bullets(body, "Key Points")[:5],
                "path": source_rel,
                "summary": extract_section_bullets(body, "Summary")[:4],
                "tags": [str(tag) for tag in frontmatter.get("tags", []) if str(tag).strip()],
                "title": str(frontmatter.get("title") or path.stem),
            }
        )
    existing_path = kb_root / item["existing_note"] if item.get("existing_note") else None
    existing_note = ""
    if existing_path and existing_path.exists():
        existing_note = read_text(existing_path)
    return {
        "concept": item,
        "existing_note": existing_note,
        "generated_at": utcnow_iso(),
        "kb_root": str(kb_root),
        "supporting_sources": supporting_sources,
    }


def _draft_concept_note(kb_root: Path, concept_path: Path, bundle: dict) -> str:
    concept = bundle["concept"]
    title = concept["title"]
    existing_frontmatter = {}
    if concept_path.exists():
        existing_frontmatter, _ = parse_frontmatter(read_text(concept_path))

    related_sources = [rel_link(concept_path, kb_root / source_rel) for source_rel in concept["sources"]]
    aliases = [alias for alias in concept["aliases"] if alias != title]
    tags = _concept_tags(bundle["supporting_sources"])
    related_concepts = _related_concepts(bundle["supporting_sources"], title)

    frontmatter = {
        "id": str(existing_frontmatter.get("id") or f"concept-{concept['slug']}"),
        "title": title,
        "status": "fresh",
        "created_at": str(existing_frontmatter.get("created_at") or utcnow_iso()),
        "updated_at": utcnow_iso(),
        "tags": tags,
        "related_sources": related_sources,
        "aliases": aliases,
    }

    definition = _build_definition(title, bundle["supporting_sources"])
    why_it_matters = _build_why_it_matters(bundle["supporting_sources"])
    tensions = _build_tensions(bundle["supporting_sources"])
    open_questions = _build_open_questions(title, bundle["supporting_sources"])

    lines = [
        f"# {title}",
        "",
        "## Definition",
        "",
        definition,
        "",
        "## Why It Matters",
        "",
    ]
    lines.extend([f"- {item}" for item in why_it_matters])
    lines.extend(["", "## Supporting Sources", ""])
    for source in bundle["supporting_sources"]:
        link = rel_link(concept_path, kb_root / source["path"])
        lines.append(f"- [{source['title']}]({link})")
    lines.extend(["", "## Variants And Tensions", ""])
    lines.extend([f"- {item}" for item in tensions])
    lines.extend(["", "## Open Questions", ""])
    lines.extend([f"- {item}" for item in open_questions])
    lines.extend(["", "## Related Concepts", ""])
    if related_concepts:
        lines.extend([f"- {item}" for item in related_concepts])
    else:
        lines.append("- None yet.")

    return f"{render_frontmatter(frontmatter)}\n\n" + "\n".join(lines).rstrip() + "\n"


def _render_context_markdown(bundle: dict) -> str:
    lines = [
        f"# Concept Synthesis Context: {bundle['concept']['title']}",
        "",
        "## Concept Metadata",
        "",
        "```json",
        json.dumps(bundle["concept"], indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    if bundle["existing_note"]:
        lines.extend(["## Existing Concept Note", "", "```md", bundle["existing_note"], "```", ""])
    lines.extend(["## Supporting Sources", ""])
    for source in bundle["supporting_sources"]:
        lines.append(f"### {source['title']}")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(source, indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def _render_prompt(bundle: dict) -> str:
    lines = [
        "You are writing one concept note inside a local markdown knowledge base.",
        "",
        "Task:",
        f"- Write or update the concept note for `{bundle['concept']['title']}`.",
        "- Use only the supporting source notes supplied below.",
        "- Keep the output as a full markdown file with YAML frontmatter.",
        "- Preserve the existing concept id if one already exists.",
        "- Make the definition cross-source and grounded. Do not invent claims or citations.",
        "- Keep `related_sources` accurate and relative to the concept note location.",
        "- Use `aliases` only for real naming variants already present in the source notes.",
        "- Set `status` to `fresh` when the note is grounded and complete.",
        "",
        "Output:",
        "- Return the full updated markdown file only.",
        "",
        "Concept metadata:",
        "```json",
        json.dumps(bundle["concept"], indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    if bundle["existing_note"]:
        lines.extend(["Existing concept note:", "```md", bundle["existing_note"], "```", ""])
    lines.extend(["Supporting sources:", "```json", json.dumps(bundle["supporting_sources"], indent=2, ensure_ascii=False), "```"])
    return "\n".join(lines)


def _normalize_candidate(value: str) -> str:
    stripped = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value).strip()
    stripped = re.sub(r"^(candidate:|potential:)\s*", "", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"^\W+|\W+$", "", stripped)
    return normalize_concept_label(stripped)


def _slugify(value: str) -> str:
    raw_tokens = [token for token in re.split(r"[^a-z0-9]+", value.strip().lower()) if token]
    normalized_tokens = [_singularize_token(token) for token in raw_tokens]
    return "-".join(normalized_tokens) or "concept"


def _concept_tags(sources: list[dict]) -> list[str]:
    scores: dict[str, int] = defaultdict(int)
    for source in sources:
        for tag in source["tags"]:
            cleaned = str(tag).strip()
            if cleaned:
                scores[cleaned] += 1
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0].lower()))
    return [tag for tag, _ in ranked[:6]]


def _build_definition(title: str, sources: list[dict]) -> str:
    snippets = []
    for source in sources[:3]:
        summary = source["summary"][0] if source["summary"] else ""
        key_point = source["key_points"][0] if source["key_points"] else ""
        snippet = summary or key_point
        if snippet:
            snippets.append(snippet)
    if snippets:
        joined = " ".join(snippets[:2])
        return f"In this knowledge base, {title} is a recurring theme across {len(sources)} source notes. {joined}"
    return f"In this knowledge base, {title} is a recurring theme that still needs tighter source grounding."


def _build_why_it_matters(sources: list[dict]) -> list[str]:
    bullets: list[str] = []
    for source in sources:
        for item in source["key_points"][:2]:
            cleaned = _clean_bullet(item)
            if cleaned and cleaned not in bullets:
                bullets.append(cleaned)
            if len(bullets) >= 5:
                return bullets
    return bullets or ["The current corpus still needs stronger supporting detail for this concept."]


def _build_tensions(sources: list[dict]) -> list[str]:
    lead_sentences = []
    for source in sources:
        summary = source["summary"][0] if source["summary"] else ""
        if summary:
            lead_sentences.append(_clean_bullet(summary))
    unique = []
    for sentence in lead_sentences:
        if sentence and sentence not in unique:
            unique.append(sentence)
    if len(unique) >= 2:
        return unique[:3]
    return ["The current supporting notes mostly reinforce each other; look for additional sources to expose edge cases or disagreements."]


def _build_open_questions(title: str, sources: list[dict]) -> list[str]:
    questions = []
    for source in sources:
        for item in source["evidence"][:2]:
            if "future" in item.lower() or "question" in item.lower():
                questions.append(_clean_bullet(item))
    if not questions:
        questions.append(f"What would sharpen the working definition of {title} across the current source set?")
    if len(sources) < 3:
        questions.append(f"Which additional sources would broaden or challenge the current view of {title}?")
    return questions[:3]


def _related_concepts(sources: list[dict], current_title: str) -> list[str]:
    counts: dict[str, int] = defaultdict(int)
    current_slug = _slugify(current_title)
    for source in sources:
        for concept in source["concepts"]:
            label = _normalize_candidate(concept)
            if not label or label in GENERIC_CONCEPTS or _slugify(label) == current_slug:
                continue
            counts[label] += 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))
    return [label for label, _ in ranked[:5]]


def _clean_bullet(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = re.sub(r"^\W+|\W+$", "", cleaned)
    if len(cleaned) > 220:
        cleaned = cleaned[:217].rstrip() + "..."
    return cleaned


def _singularize_token(token: str) -> str:
    if len(token) <= 4:
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith("ses"):
        return token[:-2]
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


if __name__ == "__main__":
    raise SystemExit(main())
