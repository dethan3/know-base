#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from kb_common import (
    CONCEPT_REQUIRED_KEYS,
    KB_DIRS,
    SOURCE_REQUIRED_KEYS,
    count_todo_markers,
    ensure_kb_structure,
    extract_links,
    load_json,
    markdown_files,
    normalize_list,
    parse_frontmatter,
    read_text,
    sha256_file,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a markdown knowledge base for broken links and schema issues."
    )
    parser.add_argument("kb_root", help="Path to the knowledge base root.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    args = parser.parse_args()

    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    errors: list[str] = []
    warnings: list[str] = []

    _check_directories(kb_root, errors)
    manifest = load_json(kb_root / "state" / "raw_manifest.json", [])
    manifest_by_path = {entry.get("raw_path"): entry for entry in manifest if entry.get("raw_path")}

    note_id_map: dict[str, Path] = {}
    all_note_paths = markdown_files(kb_root)
    wikilink_map = _build_wikilink_map(all_note_paths)
    stale_source_paths: set[str] = set()

    for path in sorted((kb_root / "sources").glob("*.md")):
        _lint_source_note(path, kb_root, manifest_by_path, note_id_map, errors, warnings, stale_source_paths)

    for path in sorted((kb_root / "concepts").glob("*.md")):
        _lint_concept_note(path, kb_root, note_id_map, errors, warnings, stale_source_paths)

    for path in all_note_paths:
        _lint_links(path, kb_root, wikilink_map, errors, warnings)

    payload = {"errors": errors, "warnings": warnings}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Knowledge base root: {kb_root}")
        print(f"Errors: {len(errors)}")
        for message in errors:
            print(f"ERROR: {message}")
        print(f"Warnings: {len(warnings)}")
        for message in warnings:
            print(f"WARNING: {message}")

    return 1 if errors else 0


def _check_directories(kb_root: Path, errors: list[str]) -> None:
    for dirname in KB_DIRS:
        if not (kb_root / dirname).exists():
            errors.append(f"Missing directory: {dirname}/")


def _lint_source_note(
    path: Path,
    kb_root: Path,
    manifest_by_path: dict,
    note_id_map: dict[str, Path],
    errors: list[str],
    warnings: list[str],
    stale_source_paths: set[str] | None = None,
) -> None:
    frontmatter, _ = parse_frontmatter(read_text(path))
    missing = [key for key in SOURCE_REQUIRED_KEYS if key not in frontmatter]
    if missing:
        errors.append(f"{path.relative_to(kb_root)} missing frontmatter keys: {', '.join(missing)}")
        return

    _check_duplicate_id(path, frontmatter.get("id"), note_id_map, kb_root, errors)

    source_path = frontmatter.get("source_path")
    if not isinstance(source_path, str):
        errors.append(f"{path.relative_to(kb_root)} has invalid source_path")
        return

    raw_file = kb_root / source_path
    if not raw_file.exists():
        errors.append(f"{path.relative_to(kb_root)} points to missing raw file: {source_path}")
    else:
        actual_hash = sha256_file(raw_file)
        if frontmatter.get("source_hash") != actual_hash:
            errors.append(f"{path.relative_to(kb_root)} has stale source_hash for {source_path}")
            if stale_source_paths is not None:
                stale_source_paths.add(path.relative_to(kb_root).as_posix())

    if source_path not in manifest_by_path:
        warnings.append(f"{path.relative_to(kb_root)} references raw file not present in raw_manifest.json: {source_path}")

    todo_count = count_todo_markers(read_text(path))
    status = str(frontmatter.get("status") or "")
    if todo_count and status in {"fresh", "reviewed"}:
        errors.append(f"{path.relative_to(kb_root)} is marked {status} but still contains TODO markers")
    elif todo_count:
        warnings.append(f"{path.relative_to(kb_root)} still contains TODO markers ({todo_count})")


def _lint_concept_note(
    path: Path,
    kb_root: Path,
    note_id_map: dict[str, Path],
    errors: list[str],
    warnings: list[str],
    stale_source_paths: set[str] | None = None,
) -> None:
    frontmatter, _ = parse_frontmatter(read_text(path))
    missing = [key for key in CONCEPT_REQUIRED_KEYS if key not in frontmatter]
    if missing:
        errors.append(f"{path.relative_to(kb_root)} missing frontmatter keys: {', '.join(missing)}")
        return

    _check_duplicate_id(path, frontmatter.get("id"), note_id_map, kb_root, errors)

    related_sources = normalize_list(frontmatter.get("related_sources"))
    if not related_sources:
        warnings.append(f"{path.relative_to(kb_root)} has no related_sources entries")
    for target in related_sources:
        related = (path.parent / target).resolve()
        if not related.exists():
            errors.append(f"{path.relative_to(kb_root)} has missing related source link: {target}")
        elif stale_source_paths:
            try:
                related_rel = related.relative_to(kb_root).as_posix()
                if related_rel in stale_source_paths:
                    warnings.append(f"{path.relative_to(kb_root)} references stale source: {target}")
            except ValueError:
                pass

    todo_count = count_todo_markers(read_text(path))
    status = str(frontmatter.get("status") or "")
    if todo_count and status in {"fresh", "reviewed"}:
        errors.append(f"{path.relative_to(kb_root)} is marked {status} but still contains TODO markers")
    elif todo_count:
        warnings.append(f"{path.relative_to(kb_root)} still contains TODO markers ({todo_count})")


def _check_duplicate_id(
    path: Path,
    note_id: str | None,
    note_id_map: dict[str, Path],
    kb_root: Path,
    errors: list[str],
) -> None:
    if not isinstance(note_id, str) or not note_id.strip():
        errors.append(f"{path.relative_to(kb_root)} has an empty or invalid id")
        return
    if note_id in note_id_map:
        errors.append(
            f"Duplicate id '{note_id}' in {path.relative_to(kb_root)} and {note_id_map[note_id].relative_to(kb_root)}"
        )
        return
    note_id_map[note_id] = path


def _lint_links(
    path: Path,
    kb_root: Path,
    wikilink_map: dict[str, list[Path]],
    errors: list[str],
    warnings: list[str],
) -> None:
    text = read_text(path)
    for link_type, target in extract_links(text):
        if link_type == "markdown":
            if _is_external_link(target):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            candidate = (path.parent / target_path).resolve()
            if candidate.exists():
                continue
            if candidate.suffix == "" and candidate.with_suffix(".md").exists():
                continue
            errors.append(f"{path.relative_to(kb_root)} has broken link: {target}")
            continue

        candidates = wikilink_map.get(target, [])
        if not candidates:
            errors.append(f"{path.relative_to(kb_root)} has unresolved wikilink: [[{target}]]")
        elif len(candidates) > 1:
            warnings.append(f"{path.relative_to(kb_root)} has ambiguous wikilink: [[{target}]]")


def _is_external_link(target: str) -> bool:
    return target.startswith(("http://", "https://", "mailto:", "tel:", "data:", "#"))


def _build_wikilink_map(paths: list[Path]) -> dict[str, list[Path]]:
    mapping: dict[str, list[Path]] = {}
    for path in paths:
        mapping.setdefault(path.stem, []).append(path)
        mapping.setdefault(path.name, []).append(path)
    return mapping


if __name__ == "__main__":
    raise SystemExit(main())
