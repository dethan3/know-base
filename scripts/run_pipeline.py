#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent

STEP_NAMES = [
    "ingest",
    "compile",
    "source-synthesize",
    "concept-synthesize",
    "rebuild-indexes",
    "lint",
]


def _run_step(name: str, cmd: list[str]) -> bool:
    print(f"\n=== {name} ===")
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print(f"ERROR: step '{name}' failed with exit code {result.returncode}")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the full know-base pipeline: ingest, compile, synthesize, index, lint."
    )
    parser.add_argument("kb_root", help="Path to the knowledge base root.")
    parser.add_argument(
        "--inputs",
        nargs="*",
        metavar="INPUT",
        help="Files or directories to ingest before compiling.",
    )
    parser.add_argument(
        "--from-step",
        choices=STEP_NAMES,
        default=None,
        metavar="STEP",
        help=f"Resume pipeline from this step. Choices: {', '.join(STEP_NAMES)}.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional synthesis limit passed to source-synthesize and concept-synthesize.",
    )
    parser.add_argument(
        "--force-concepts",
        action="store_true",
        help="Pass --force to concept-synthesize, overwriting already-fresh concept notes.",
    )
    args = parser.parse_args()

    kb_root = str(Path(args.kb_root).expanduser().resolve())
    python = sys.executable
    limit_args = ["--limit", str(args.limit)] if args.limit > 0 else []

    steps: list[tuple[str, list[str] | None]] = [
        (
            "ingest",
            [python, str(SCRIPTS_DIR / "ingest_sources.py"), kb_root] + (args.inputs or [])
            if args.inputs
            else None,
        ),
        ("compile", [python, str(SCRIPTS_DIR / "compile_kb.py"), kb_root]),
        (
            "source-synthesize",
            [python, str(SCRIPTS_DIR / "source_synthesis.py"), "synthesize", kb_root] + limit_args,
        ),
        (
            "concept-synthesize",
            [python, str(SCRIPTS_DIR / "concept_synthesis.py"), "synthesize", kb_root]
            + limit_args
            + (["--force"] if args.force_concepts else []),
        ),
        ("rebuild-indexes", [python, str(SCRIPTS_DIR / "rebuild_indexes.py"), kb_root]),
        ("lint", [python, str(SCRIPTS_DIR / "lint_kb.py"), kb_root]),
    ]

    active = args.from_step is None

    for step_name, cmd in steps:
        if not active:
            if step_name == args.from_step:
                active = True
            else:
                print(f"Skipping: {step_name}")
                continue
        if cmd is None:
            print(f"Skipping: {step_name} (no --inputs provided)")
            continue
        if not _run_step(step_name, cmd):
            return 1

    print("\nPipeline complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
