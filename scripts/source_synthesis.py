#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from kb_common import (
    build_raw_context,
    count_todo_markers,
    ensure_kb_structure,
    extract_key_phrases,
    extract_section_bullets,
    load_domain_keywords,
    normalize_concept_label,
    load_json,
    parse_frontmatter,
    read_text,
    rel_link,
    render_frontmatter,
    split_sections,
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
        description="Plan and package AI-driven source-note synthesis work."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    queue_parser = subparsers.add_parser("queue", help="Build the source synthesis queue.")
    queue_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    queue_parser.add_argument("--limit", type=int, default=0, help="Optional max number of items to keep.")
    queue_parser.add_argument("--json", action="store_true", help="Print the generated queue as JSON.")

    context_parser = subparsers.add_parser("context", help="Emit a context bundle for one source note.")
    context_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    context_parser.add_argument("source_note", help="Source note path, relative path, or stem.")
    context_parser.add_argument("--max-excerpt-chars", type=int, default=12000)
    context_parser.add_argument("--json", action="store_true", help="Print JSON instead of markdown.")

    prompt_parser = subparsers.add_parser("prompt", help="Emit an AI prompt for one source note.")
    prompt_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    prompt_parser.add_argument("source_note", help="Source note path, relative path, or stem.")
    prompt_parser.add_argument("--max-excerpt-chars", type=int, default=12000)

    synthesize_parser = subparsers.add_parser(
        "synthesize", help="Auto-draft queued or selected source notes."
    )
    synthesize_parser.add_argument("kb_root", help="Path to the knowledge base root.")
    synthesize_parser.add_argument("source_notes", nargs="*", help="Optional source notes to synthesize.")
    synthesize_parser.add_argument("--limit", type=int, default=0, help="Optional limit when using the queue.")
    synthesize_parser.add_argument("--stdout", action="store_true", help="Print drafted markdown instead of writing files.")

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
    manifest = load_json(kb_root / "state" / "raw_manifest.json", [])
    compile_plan = load_json(kb_root / "state" / "compile_plan.json", [])
    plan_by_source = {item.get("source_note"): item for item in compile_plan if item.get("source_note")}
    raw_by_id = {item.get("id"): item for item in manifest if item.get("id")}

    items = []
    for source_path in sorted((kb_root / "sources").glob("*.md")):
        relative_source = source_path.relative_to(kb_root).as_posix()
        plan_item = plan_by_source.get(relative_source, {})
        frontmatter, body = parse_frontmatter(read_text(source_path))
        reasons: list[str] = []

        plan_state = str(plan_item.get("state") or "")
        if plan_state == "new":
            reasons.append("missing_source_note")
        elif plan_state == "stale":
            reasons.append("source_hash_changed")

        status = str(frontmatter.get("status") or "")
        if status in {"draft", "stale"}:
            reasons.append(f"status_{status}")

        full_text = read_text(source_path)
        todo_count = count_todo_markers(full_text)
        if todo_count:
            reasons.append("todo_markers")

        if not reasons:
            continue

        raw_id = plan_item.get("raw_id")
        raw_entry = raw_by_id.get(raw_id, {})
        priority = _priority_for(reasons, todo_count)
        items.append(
            {
                "priority": priority,
                "raw_id": raw_id,
                "raw_path": raw_entry.get("raw_path") or frontmatter.get("source_path"),
                "reasons": reasons,
                "source_note": relative_source,
                "status": status or "unknown",
                "title": str(frontmatter.get("title") or source_path.stem),
                "todo_count": todo_count,
            }
        )

    items.sort(key=lambda item: (-item["priority"], item["source_note"]))
    if args.limit > 0:
        items = items[: args.limit]

    payload = {
        "generated_at": utcnow_iso(),
        "item_count": len(items),
        "items": items,
    }
    queue_path = kb_root / "state" / "source_synthesis_queue.json"
    write_json(queue_path, payload)

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Knowledge base root: {kb_root}")
        print(f"Queued source notes: {len(items)}")
        print(f"Queue written: {queue_path}")
    return 0


def _context_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    source_path = _resolve_source_note(kb_root, args.source_note)
    bundle = _build_bundle(kb_root, source_path, args.max_excerpt_chars)
    if args.json:
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
    else:
        print(_render_context_markdown(bundle))
    return 0


def _prompt_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    source_path = _resolve_source_note(kb_root, args.source_note)
    bundle = _build_bundle(kb_root, source_path, args.max_excerpt_chars)
    print(_render_prompt(bundle))
    return 0


def _synthesize_command(args) -> int:
    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    targets = _resolve_synthesis_targets(kb_root, args.source_notes, args.limit)
    drafted = []
    for source_path in targets:
        bundle = _build_bundle(kb_root, source_path, 20000)
        drafted_text = _draft_source_note(kb_root, bundle)
        drafted.append(source_path.relative_to(kb_root).as_posix())
        if args.stdout:
            print(f"<!-- {source_path.relative_to(kb_root).as_posix()} -->")
            print(drafted_text)
            print()
        else:
            source_path.write_text(drafted_text, encoding="utf-8")

    write_json(
        kb_root / "state" / "source_synthesis_report.json",
        {
            "generated_at": utcnow_iso(),
            "item_count": len(drafted),
            "items": drafted,
        },
    )

    if not args.stdout:
        print(f"Knowledge base root: {kb_root}")
        print(f"Source notes synthesized: {len(drafted)}")
        print(f"Report written: {kb_root / 'state' / 'source_synthesis_report.json'}")
    return 0


def _build_bundle(kb_root: Path, source_path: Path, max_excerpt_chars: int) -> dict:
    source_text = read_text(source_path)
    source_frontmatter, source_body = parse_frontmatter(source_text)
    raw_relative = source_frontmatter.get("source_path")
    if not isinstance(raw_relative, str) or not raw_relative:
        raise SystemExit(f"Source note {source_path.relative_to(kb_root)} is missing source_path")

    raw_path = kb_root / raw_relative
    raw_context = build_raw_context(raw_path, max_excerpt_chars=max_excerpt_chars)
    return {
        "current_note": {
            "body": source_body,
            "frontmatter": source_frontmatter,
            "path": source_path.relative_to(kb_root).as_posix(),
            "raw_link": rel_link(source_path, raw_path),
            "text": source_text,
            "todo_count": count_todo_markers(source_text),
        },
        "raw": {
            "path": raw_relative,
            "context": raw_context,
        },
        "generated_at": utcnow_iso(),
        "kb_root": str(kb_root),
    }


def _priority_for(reasons: list[str], todo_count: int) -> int:
    priority = todo_count
    if "source_hash_changed" in reasons:
        priority += 100
    if "missing_source_note" in reasons:
        priority += 80
    if "status_stale" in reasons:
        priority += 40
    if "status_draft" in reasons:
        priority += 20
    return priority


def _resolve_source_note(kb_root: Path, note_ref: str) -> Path:
    candidates = []
    raw = Path(note_ref)
    if raw.is_absolute():
        candidates.append(raw)
    else:
        candidates.extend(
            [
                kb_root / note_ref,
                kb_root / "sources" / note_ref,
                kb_root / "sources" / f"{note_ref}.md",
            ]
        )

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate.resolve()

    raise SystemExit(f"Unable to resolve source note: {note_ref}")


def _resolve_synthesis_targets(kb_root: Path, source_notes: list[str], limit: int) -> list[Path]:
    if source_notes:
        return [_resolve_source_note(kb_root, note_ref) for note_ref in source_notes]

    queue_payload = load_json(kb_root / "state" / "source_synthesis_queue.json", {})
    queued_items = queue_payload.get("items", []) if isinstance(queue_payload, dict) else []
    if not queued_items:
        queued_items = _queue_items(kb_root)

    targets: list[Path] = []
    for item in queued_items:
        note_ref = item.get("source_note")
        if not isinstance(note_ref, str):
            continue
        targets.append(_resolve_source_note(kb_root, note_ref))
        if limit > 0 and len(targets) >= limit:
            break
    return targets


def _queue_items(kb_root: Path) -> list[dict]:
    manifest = load_json(kb_root / "state" / "raw_manifest.json", [])
    compile_plan = load_json(kb_root / "state" / "compile_plan.json", [])
    plan_by_source = {item.get("source_note"): item for item in compile_plan if item.get("source_note")}
    raw_by_id = {item.get("id"): item for item in manifest if item.get("id")}
    items = []
    for source_path in sorted((kb_root / "sources").glob("*.md")):
        relative_source = source_path.relative_to(kb_root).as_posix()
        plan_item = plan_by_source.get(relative_source, {})
        frontmatter, _ = parse_frontmatter(read_text(source_path))
        reasons: list[str] = []
        plan_state = str(plan_item.get("state") or "")
        if plan_state == "new":
            reasons.append("missing_source_note")
        elif plan_state == "stale":
            reasons.append("source_hash_changed")
        status = str(frontmatter.get("status") or "")
        if status in {"draft", "stale"}:
            reasons.append(f"status_{status}")
        full_text = read_text(source_path)
        todo_count = count_todo_markers(full_text)
        if todo_count:
            reasons.append("todo_markers")
        if not reasons:
            continue
        raw_id = plan_item.get("raw_id")
        raw_entry = raw_by_id.get(raw_id, {})
        items.append(
            {
                "priority": _priority_for(reasons, todo_count),
                "raw_id": raw_id,
                "raw_path": raw_entry.get("raw_path") or frontmatter.get("source_path"),
                "reasons": reasons,
                "source_note": relative_source,
                "status": status or "unknown",
                "title": str(frontmatter.get("title") or source_path.stem),
                "todo_count": todo_count,
            }
        )
    items.sort(key=lambda item: (-item["priority"], item["source_note"]))
    return items


def _draft_source_note(kb_root: Path, bundle: dict) -> str:
    note = bundle["current_note"]
    raw_context = bundle["raw"]["context"]
    raw_text = raw_context["excerpt"]
    sections = raw_context.get("sections") or split_sections(raw_text)
    metadata = raw_context["metadata"]
    current_frontmatter = dict(note["frontmatter"])
    title = metadata.get("title") or current_frontmatter.get("title") or Path(note["path"]).stem
    extra_keywords = load_domain_keywords(kb_root)
    concepts = _build_concepts(raw_context, current_frontmatter, extra_keywords)
    related_sources = _find_related_sources(kb_root, note["path"], metadata, concepts)

    frontmatter = dict(current_frontmatter)
    frontmatter["title"] = title
    frontmatter["authors"] = metadata.get("authors", [])
    frontmatter["tags"] = metadata.get("tags", [])
    frontmatter["description"] = metadata.get("description", "")
    frontmatter["source_date"] = metadata.get("source_date", "")
    frontmatter["related_concepts"] = _existing_concept_links(kb_root, concepts)
    frontmatter["updated_at"] = utcnow_iso()
    frontmatter["status"] = "fresh"

    summary = _build_summary(metadata, sections, raw_text)
    key_points = _build_key_points(sections, raw_text)
    evidence = _build_evidence(raw_context, sections)
    open_questions = _build_open_questions(raw_text, sections)

    body_lines = [
        f"# {title}",
        "",
        "## Source",
        "",
        f"- Raw file: [{bundle['raw']['path']}]({note['raw_link']})",
        f"- Source type: `{current_frontmatter.get('source_type', raw_context.get('source_type', 'unknown'))}`",
    ]
    original_path = _extract_original_path(note["body"])
    if original_path:
        body_lines.append(f"- Original path: `{original_path}`")
    if frontmatter.get("source_date"):
        body_lines.append(f"- Source date: `{frontmatter['source_date']}`")
    if frontmatter.get("authors"):
        body_lines.append(f"- Authors: {', '.join(frontmatter['authors'])}")
    if frontmatter.get("tags"):
        body_lines.append(f"- Tags: {', '.join(frontmatter['tags'])}")

    body_lines.extend(["", "## Summary", ""])
    body_lines.extend([f"- {item}" for item in summary])
    body_lines.extend(["", "## Key Points", ""])
    body_lines.extend([f"- {item}" for item in key_points])
    body_lines.extend(["", "## Concepts", ""])
    body_lines.extend([f"- {item}" for item in concepts])
    body_lines.extend(["", "## Evidence", ""])
    body_lines.extend([f"- {item}" for item in evidence])
    body_lines.extend(["", "## Open Questions", ""])
    body_lines.extend([f"- {item}" for item in open_questions])
    body_lines.extend(["", "## Related Sources", ""])
    if related_sources:
        body_lines.extend([f"- {item}" for item in related_sources])
    else:
        body_lines.append("- None yet.")

    return f"{render_frontmatter(frontmatter)}\n\n" + "\n".join(body_lines).rstrip() + "\n"


def _render_context_markdown(bundle: dict) -> str:
    raw_context = bundle["raw"]["context"]
    lines = [
        f"# Source Synthesis Context: {bundle['current_note']['path']}",
        "",
        "## Note Metadata",
        "",
        "```json",
        json.dumps(bundle["current_note"]["frontmatter"], indent=2, ensure_ascii=False),
        "```",
        "",
        "## Raw Metadata",
        "",
        "```json",
        json.dumps(raw_context["metadata"], indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    if raw_context["outline"]:
        lines.extend(["## Raw Outline", ""])
        for item in raw_context["outline"]:
            lines.append(f"- {item}")
        lines.append("")
    if raw_context["supporting_lines"]:
        lines.extend(["## Supporting Lines", ""])
        for item in raw_context["supporting_lines"]:
            lines.append(f"- {item}")
        lines.append("")
    lines.extend(
        [
            "## Raw Excerpt",
            "",
            "```text",
            raw_context["excerpt"],
            "```",
            "",
            "## Current Source Note",
            "",
            "```md",
            bundle["current_note"]["text"],
            "```",
        ]
    )
    return "\n".join(lines)


def _render_prompt(bundle: dict) -> str:
    note = bundle["current_note"]
    raw_context = bundle["raw"]["context"]
    frontmatter = note["frontmatter"]
    lines = [
        "You are updating one source note inside a local markdown knowledge base.",
        "",
        "Task:",
        f"- Rewrite `{note['path']}` as a grounded source note.",
        "- Use only the supplied raw source context.",
        "- Keep the file as valid markdown with YAML frontmatter followed by the same section structure.",
        "- Preserve `id`, `source_path`, `source_hash`, and `source_type` unless the existing values are clearly wrong.",
        "- Update `title`, `authors`, `tags`, `description`, and `source_date` when the raw source supports them.",
        "- Set `updated_at` to the current edit time and set `status` to `fresh` if the note is grounded and no TODO markers remain. Otherwise leave `status` as `draft`.",
        "- Replace placeholder TODOs with concrete content or remove the placeholder section text when evidence is insufficient.",
        "- Keep every non-trivial claim traceable to the raw source. Do not invent facts, quotes, or links.",
        "- Leave `related_concepts` empty unless a concept page already exists and clearly applies.",
        "",
        "Output:",
        "- Return the full updated markdown file only.",
        "",
        "Current frontmatter:",
        "```json",
        json.dumps(frontmatter, indent=2, ensure_ascii=False),
        "```",
        "",
        "Current source note:",
        "```md",
        note["text"],
        "```",
        "",
        "Raw metadata:",
        "```json",
        json.dumps(raw_context["metadata"], indent=2, ensure_ascii=False),
        "```",
        "",
    ]
    if raw_context["outline"]:
        lines.extend(["Raw outline:", ""])
        for item in raw_context["outline"]:
            lines.append(f"- {item}")
        lines.append("")
    if raw_context["supporting_lines"]:
        lines.extend(["Candidate evidence lines:", ""])
        for item in raw_context["supporting_lines"]:
            lines.append(f"- {item}")
        lines.append("")
    lines.extend(
        [
            "Raw excerpt:",
            "```text",
            raw_context["excerpt"],
            "```",
        ]
    )
    return "\n".join(lines)


def _build_summary(metadata: dict, sections: list[dict], raw_text: str) -> list[str]:
    bullets: list[str] = []
    description = str(metadata.get("description") or "").strip()
    if description:
        bullets.append(_clean_bullet(description))

    seen = set()
    for sentence in _content_sentences(raw_text, max_sentences=12):
        cleaned = _clean_bullet(sentence)
        if not cleaned or cleaned.lower() in seen:
            continue
        seen.add(cleaned.lower())
        if _is_meta_noise(cleaned):
            continue
        bullets.append(cleaned)
        if len(bullets) >= 4:
            break

    if len(bullets) < 3:
        for section in sections[:4]:
            sentence = _section_digest(section)
            cleaned = _clean_bullet(sentence)
            if cleaned and cleaned.lower() not in seen:
                bullets.append(cleaned)
                seen.add(cleaned.lower())
            if len(bullets) >= 4:
                break
    return bullets[:4] or ["The source needs manual review before a grounded summary can be generated."]


def _build_key_points(sections: list[dict], raw_text: str) -> list[str]:
    points: list[str] = []
    for section in sections[:8]:
        digest = _section_digest(section)
        cleaned = _clean_bullet(digest)
        if cleaned and cleaned not in points:
            points.append(cleaned)
        if len(points) >= 6:
            break
    if len(points) < 3:
        for sentence in _content_sentences(raw_text, max_sentences=20):
            cleaned = _clean_bullet(sentence)
            if cleaned and cleaned not in points and not _is_meta_noise(cleaned):
                points.append(cleaned)
            if len(points) >= 6:
                break
    return points[:6] or ["The source needs manual review before key points can be distilled."]


def _build_concepts(raw_context: dict, frontmatter: dict, extra_keywords: set[str] | None = None) -> list[str]:
    raw_text = raw_context["excerpt"]
    phrases = extract_key_phrases(raw_text, max_items=10, extra_keywords=extra_keywords)
    tags = [normalize_concept_label(tag) for tag in frontmatter.get("tags", []) if str(tag).strip()]
    merged: list[str] = []
    for item in phrases + tags:
        cleaned = item.strip()
        if not cleaned or cleaned in merged or cleaned in GENERIC_CONCEPTS:
            continue
        merged.append(cleaned)
        if len(merged) >= 6:
            break
    return merged or ["Knowledge Base"]


def _build_evidence(raw_context: dict, sections: list[dict]) -> list[str]:
    evidence: list[str] = []
    for section in sections[:6]:
        title = section["title"].strip()
        sentences = split_sentences(section["body"], max_sentences=1)
        if sentences:
            evidence.append(f"{title}: {_clean_bullet(sentences[0])}")
    for line in raw_context.get("supporting_lines", [])[:3]:
        cleaned = _clean_bullet(line)
        if cleaned and cleaned not in evidence:
            evidence.append(cleaned)
        if len(evidence) >= 6:
            break
    return evidence[:6] or ["Inspect the raw source directly for stronger evidence."]


def _build_open_questions(raw_text: str, sections: list[dict]) -> list[str]:
    questions: list[str] = []
    lowered = raw_text.lower()
    if "further explorations" in lowered or "future" in lowered:
        questions.append("What follow-on work does the source explicitly suggest for future iterations?")
    if "search" in lowered:
        questions.append("What retrieval or search bottlenecks does the source leave unresolved?")
    if "automation" in lowered or "automations" in lowered:
        questions.append("Which parts of the workflow are described as automated versus still manual?")
    if not questions:
        for section in sections[-2:]:
            title = section["title"].strip()
            if title:
                questions.append(f"What remains uncertain or incomplete in the source's {title} section?")
            if len(questions) >= 3:
                break
    return questions[:3] or ["What missing context would make the source note more complete?"]


def _find_related_sources(kb_root: Path, current_note_path: str, metadata: dict, concepts: list[str]) -> list[str]:
    current_tags = {str(tag).strip().lower() for tag in metadata.get("tags", []) if str(tag).strip()}
    current_concepts = {concept.lower() for concept in concepts}
    candidates: list[tuple[int, str]] = []
    for path in sorted((kb_root / "sources").glob("*.md")):
        relative_path = path.relative_to(kb_root).as_posix()
        if relative_path == current_note_path:
            continue
        frontmatter, text_body = parse_frontmatter(read_text(path))
        other_tags = {str(tag).strip().lower() for tag in frontmatter.get("tags", []) if str(tag).strip()}
        other_concepts = {
            normalize_concept_label(re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", bullet)).lower()
            for bullet in extract_section_bullets(text_body, "Concepts")
            if bullet.strip()
        }
        score = len(current_tags & other_tags) * 2 + len(current_concepts & other_concepts)
        if score <= 0:
            continue
        link = rel_link(kb_root / current_note_path, path)
        title = str(frontmatter.get("title") or path.stem)
        candidates.append((score, f"[{title}]({link})"))
    candidates.sort(key=lambda item: (-item[0], item[1].lower()))
    return [item[1] for item in candidates[:3]]


def _existing_concept_links(kb_root: Path, concepts: list[str]) -> list[str]:
    links: list[str] = []
    for concept in concepts:
        slug = _slug_from_label(concept)
        concept_path = kb_root / "concepts" / f"{slug}.md"
        if concept_path.exists():
            links.append(f"../concepts/{concept_path.name}")
    return links


def _slug_from_label(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-") or "concept"


def _extract_original_path(body: str) -> str:
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("- Original path: `") and stripped.endswith("`"):
            return stripped[len("- Original path: `") : -1]
    return ""


def _section_digest(section: dict) -> str:
    title = section["title"].strip()
    first_sentence = _content_sentences(section["body"], max_sentences=1)
    if first_sentence:
        return f"{title}: {first_sentence[0]}"
    return title


def _clean_bullet(text: str) -> str:
    cleaned = _strip_markdown_noise(text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^\W+|\W+$", "", cleaned)
    if len(cleaned) > 220:
        cleaned = cleaned[:217].rstrip() + "..."
    return cleaned


def _is_meta_noise(text: str) -> bool:
    lower = text.lower()
    return (
        lower.startswith(("title:", "source:", "tags:", "author:", "authors:"))
        or "http://" in lower
        or "https://" in lower
        or bool(re.match(r"^[a-z0-9 ._-]*@\w+\s+\d{4}-\d{2}-\d{2}", lower))
    )


def _content_sentences(text: str, max_sentences: int) -> list[str]:
    cleaned = _strip_markdown_noise(text)
    sentences = []
    for sentence in split_sentences(cleaned):
        normalized = _clean_bullet(sentence)
        if not normalized or _is_meta_noise(normalized):
            continue
        sentences.append(normalized)
        if max_sentences > 0 and len(sentences) >= max_sentences:
            break
    return sentences


def _strip_markdown_noise(text: str) -> str:
    cleaned = text
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[*_`>#]", " ", cleaned)
    cleaned = re.sub(r"@\w+\s+\[\d{4}-\d{2}-\d{2}\]", " ", cleaned)
    cleaned = re.sub(r"\b[A-Za-z][A-Za-z ._-]{0,40}\s+@\w+\s+\d{4}-\d{2}-\d{2}\b", " ", cleaned)
    cleaned = re.sub(r"\bThread by @[A-Za-z0-9_]+\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


if __name__ == "__main__":
    raise SystemExit(main())
