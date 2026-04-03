#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from kb_common import (
    INGEST_EXTENSIONS,
    classify_extension,
    ensure_kb_structure,
    iter_input_files,
    load_json,
    relative_path,
    sha256_file,
    slugify,
    sniff_title,
    utcnow_iso,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ingest files into a markdown knowledge base raw/ directory."
    )
    parser.add_argument("kb_root", help="Path to the knowledge base root.")
    parser.add_argument("inputs", nargs="+", help="Files or directories to ingest.")
    args = parser.parse_args()

    kb_root = ensure_kb_structure(Path(args.kb_root).expanduser().resolve())
    manifest_path = kb_root / "state" / "raw_manifest.json"
    manifest = load_json(manifest_path, [])
    manifest_by_hash = {entry["sha256"]: entry for entry in manifest if "sha256" in entry}

    copied = 0
    skipped_duplicates = 0
    unsupported = 0
    discovered = 0

    for source_path in iter_input_files(args.inputs):
        discovered += 1
        extension = source_path.suffix.lower()
        if extension not in INGEST_EXTENSIONS:
            unsupported += 1
            continue

        source_hash = sha256_file(source_path)
        if source_hash in manifest_by_hash:
            skipped_duplicates += 1
            continue

        title = sniff_title(source_path)
        target_name = f"{slugify(source_path.stem)}-{source_hash[:8]}{extension}"
        target_path = kb_root / "raw" / target_name

        if source_path.resolve() != target_path.resolve():
            shutil.copy2(source_path, target_path)

        entry = {
            "extension": extension,
            "id": f"raw-{slugify(source_path.stem)}-{source_hash[:8]}",
            "ingested_at": utcnow_iso(),
            "original_path": str(source_path),
            "raw_path": relative_path(target_path, kb_root),
            "sha256": source_hash,
            "source_type": classify_extension(source_path),
            "title": title,
        }
        manifest.append(entry)
        manifest_by_hash[source_hash] = entry
        copied += 1

    manifest.sort(key=lambda item: item["raw_path"])
    write_json(manifest_path, manifest)

    print(f"Knowledge base root: {kb_root}")
    print(f"Files discovered: {discovered}")
    print(f"Files ingested: {copied}")
    print(f"Duplicate files skipped: {skipped_duplicates}")
    print(f"Unsupported files skipped: {unsupported}")
    print(f"Manifest updated: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
