from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Iterable

KB_DIRS = ("raw", "sources", "concepts", "indexes", "outputs", "assets", "state")
TEXT_EXTENSIONS = {".md", ".markdown", ".txt", ".html", ".htm", ".json", ".csv", ".yaml", ".yml"}
INGEST_EXTENSIONS = TEXT_EXTENSIONS
SOURCE_REQUIRED_KEYS = ("id", "title", "source_path", "source_hash", "status")
CONCEPT_REQUIRED_KEYS = ("id", "title", "status", "related_sources")
TODO_RE = re.compile(r"\b(?:TODO|TBD)\b", re.IGNORECASE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"\'])")
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9+\-_/]*")
SECTION_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /&()+\-]{0,78}:$")
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "how",
    "i",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "me",
    "more",
    "my",
    "of",
    "on",
    "or",
    "our",
    "out",
    "so",
    "that",
    "the",
    "their",
    "them",
    "there",
    "these",
    "this",
    "to",
    "up",
    "use",
    "using",
    "very",
    "we",
    "what",
    "when",
    "where",
    "which",
    "with",
    "you",
    "your",
}
DOMAIN_KEYWORDS = {
    "agent",
    "agents",
    "artifact",
    "artifacts",
    "automation",
    "automations",
    "backlinks",
    "clipper",
    "concept",
    "concepts",
    "context",
    "curation",
    "data",
    "documentation",
    "finetuning",
    "index",
    "indexing",
    "insight",
    "insights",
    "interactive",
    "knowledge",
    "knowledge-base",
    "llm",
    "markdown",
    "mcp",
    "obsidian",
    "orchestrator",
    "orchestration",
    "output",
    "outputs",
    "paper",
    "papers",
    "q&a",
    "rag",
    "research",
    "retrieval",
    "search",
    "semantic",
    "slides",
    "summary",
    "summaries",
    "tool",
    "tools",
    "vault",
    "visual",
    "visualization",
    "visualizations",
    "wiki",
    "wikification",
}

MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")


def utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "item"


def ensure_kb_structure(root: Path) -> Path:
    root = Path(root)
    for dirname in KB_DIRS:
        (root / dirname).mkdir(parents=True, exist_ok=True)
    return root


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def iter_input_files(inputs: Iterable[str]) -> list[Path]:
    files: list[Path] = []
    for raw_input in inputs:
        candidate = Path(raw_input).expanduser().resolve()
        if candidate.is_dir():
            for path in sorted(candidate.rglob("*")):
                if path.is_file():
                    files.append(path)
        elif candidate.is_file():
            files.append(candidate)
    return files


def classify_extension(path: Path) -> str:
    extension = path.suffix.lower()
    if extension in {".md", ".markdown"}:
        return "markdown"
    if extension in {".txt"}:
        return "text"
    if extension in {".html", ".htm"}:
        return "html"
    return "data"


def read_text(path: Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text

    marker = "\n---\n"
    end_index = text.find(marker, 4)
    if end_index == -1:
        if text.rstrip().endswith("\n---"):
            end_index = len(text.rstrip()) - 4
        else:
            return {}, text

    raw_frontmatter = text[4:end_index]
    body_start = end_index + len(marker)
    body = text[body_start:]

    data: dict = {}
    current_key: str | None = None
    for raw_line in raw_frontmatter.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("- ") and current_key:
            item = stripped[2:].strip()
            data.setdefault(current_key, []).append(_strip_yaml_scalar(item))
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        current_key = key.strip()
        scalar = value.strip()
        if scalar:
            data[current_key] = _strip_yaml_scalar(scalar)
        else:
            data[current_key] = []
    return data, body


def render_frontmatter(mapping: dict) -> str:
    lines = ["---"]
    for key, value in mapping.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f'  - "{_escape_yaml_string(str(item))}"')
            continue
        if value is None:
            lines.append(f"{key}:")
            continue
        lines.append(f'{key}: "{_escape_yaml_string(str(value))}"')
    lines.append("---")
    return "\n".join(lines)


def sniff_title(path: Path) -> str:
    if path.suffix.lower() not in TEXT_EXTENSIONS:
        return path.stem.replace("-", " ").replace("_", " ").strip() or path.name

    text = read_text(path)
    frontmatter, body = parse_frontmatter(text)
    title = frontmatter.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            if heading:
                return heading
        if line:
            return line[:120]
    return path.stem.replace("-", " ").replace("_", " ").strip() or path.name


def relative_path(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirname in ("sources", "concepts", "indexes", "outputs"):
        directory = root / dirname
        if not directory.exists():
            continue
        files.extend(sorted(directory.rglob("*.md")))
    return files


def extract_links(text: str) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    for match in MARKDOWN_LINK_RE.finditer(text):
        links.append(("markdown", match.group(1).strip()))
    for match in WIKILINK_RE.finditer(text):
        links.append(("wikilink", match.group(1).strip()))
    return links


def rel_link(from_path: Path, to_path: Path) -> str:
    return os.path.relpath(to_path, start=from_path.parent).replace(os.sep, "/")


def normalize_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(value)]


def _escape_yaml_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _strip_yaml_scalar(value: str) -> str:
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    return value


def note_has_todos(text: str) -> bool:
    return bool(TODO_RE.search(text))


def count_todo_markers(text: str) -> int:
    return len(TODO_RE.findall(text))


def extract_raw_metadata(path: Path) -> dict:
    metadata = {
        "authors": [],
        "description": "",
        "source_date": "",
        "tags": [],
        "title": sniff_title(path),
    }

    if path.suffix.lower() not in TEXT_EXTENSIONS:
        return metadata

    text = read_text(path)
    frontmatter, body = parse_frontmatter(text)
    metadata["title"] = str(frontmatter.get("title") or metadata["title"])
    metadata["authors"] = [_strip_wikilink_markup(item) for item in normalize_list(frontmatter.get("authors") or frontmatter.get("author"))]
    metadata["tags"] = [_strip_wikilink_markup(item) for item in normalize_list(frontmatter.get("tags"))]
    metadata["description"] = _coerce_scalar(frontmatter.get("description"))
    metadata["source_date"] = (
        _coerce_scalar(frontmatter.get("published"))
        or _coerce_scalar(frontmatter.get("date"))
        or _coerce_scalar(frontmatter.get("created"))
    )

    if not metadata["description"]:
        paragraphs = extract_candidate_lines(body, max_items=1, min_length=60)
        metadata["description"] = paragraphs[0] if paragraphs else ""

    return metadata


def build_raw_context(path: Path, max_excerpt_chars: int = 12000) -> dict:
    metadata = extract_raw_metadata(path)
    if path.suffix.lower() not in TEXT_EXTENSIONS:
        return {
            "excerpt": "",
            "metadata": metadata,
            "outline": [],
            "path": str(path),
            "source_type": classify_extension(path),
            "supporting_lines": [],
        }

    text = read_text(path)
    _, body = parse_frontmatter(text)
    content = body.strip() or text.strip()
    outline = extract_outline(content)
    sections = split_sections(content)
    supporting_lines = extract_candidate_lines(content, max_items=8, min_length=40)
    excerpt = content[:max_excerpt_chars]
    if len(content) > max_excerpt_chars:
        excerpt += "\n\n[TRUNCATED]"
    return {
        "excerpt": excerpt,
        "metadata": metadata,
        "outline": outline,
        "path": str(path),
        "sections": sections,
        "source_type": classify_extension(path),
        "supporting_lines": supporting_lines,
    }


def extract_outline(text: str, max_items: int = 20) -> list[str]:
    outline: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            heading = stripped[level:].strip()
            if not heading:
                continue
            outline.append(f"{'#' * level} {heading}")
        elif _looks_like_section_label(stripped):
            outline.append(f"## {stripped[:-1].strip()}")
        else:
            continue
        if len(outline) >= max_items:
            break
    return outline


def extract_candidate_lines(text: str, max_items: int = 8, min_length: int = 30) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped == "---":
            continue
        if stripped.startswith(("- ", "* ", "+ ")):
            candidate = stripped[2:].strip()
        else:
            candidate = re.sub(r"^\d+\.\s+", "", stripped)
        candidate = re.sub(r"\s+", " ", candidate).strip()
        if len(candidate) < min_length:
            continue
        lines.append(candidate[:300])
        if len(lines) >= max_items:
            break
    return lines


def split_sections(text: str) -> list[dict]:
    sections: list[dict] = []
    current_title = "Overview"
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_lines
        body = "\n".join(current_lines).strip()
        if body:
            sections.append({"title": current_title, "body": body})
        current_lines = []

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            flush()
            level = len(stripped) - len(stripped.lstrip("#"))
            heading = stripped[level:].strip()
            current_title = heading or current_title
            continue
        if _looks_like_section_label(stripped):
            flush()
            current_title = stripped[:-1].strip()
            continue
        current_lines.append(raw_line)

    flush()
    return sections


def split_sentences(text: str, max_sentences: int = 0) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    parts = [part.strip() for part in SENTENCE_SPLIT_RE.split(normalized) if part.strip()]
    if max_sentences > 0:
        return parts[:max_sentences]
    return parts


def load_domain_keywords(kb_root: Path) -> set[str]:
    path = Path(kb_root) / "state" / "domain_keywords.json"
    if not path.exists():
        return set()
    data = load_json(path, [])
    if isinstance(data, list):
        return {str(item).strip().lower() for item in data if str(item).strip()}
    return set()


def extract_key_phrases(text: str, max_items: int = 8, extra_keywords: set[str] | None = None) -> list[str]:
    sections = split_sections(text)
    scores: dict[str, int] = {}

    for section in sections:
        title = normalize_concept_label(section["title"])
        if _is_useful_phrase(title):
            scores[title] = scores.get(title, 0) + 5

    title_case_matches = re.findall(r"\b(?:[A-Z][a-z0-9+\-]+|[A-Z]{2,})(?:\s+(?:[A-Z][a-z0-9+\-]+|[A-Z]{2,})){0,3}\b", text)
    for phrase in title_case_matches:
        cleaned = normalize_concept_label(phrase)
        if _is_useful_phrase(cleaned):
            scores[cleaned] = scores.get(cleaned, 0) + 3

    effective_keywords = DOMAIN_KEYWORDS | extra_keywords if extra_keywords else DOMAIN_KEYWORDS
    tokens = [token.lower() for token in TOKEN_RE.findall(text)]
    for n in (3, 2, 1):
        for index in range(0, max(0, len(tokens) - n + 1)):
            window = tokens[index : index + n]
            if any(token in STOPWORDS for token in window):
                continue
            if not any(token in effective_keywords for token in window):
                continue
            phrase = normalize_concept_label(" ".join(window))
            if _is_useful_phrase(phrase):
                scores[phrase] = scores.get(phrase, 0) + 1

    ranked = sorted(scores.items(), key=lambda item: (-item[1], -len(item[0]), item[0].lower()))
    return [phrase for phrase, _ in ranked[:max_items]]


def normalize_concept_label(value: str) -> str:
    tokens = [token for token in re.split(r"\s+", value.strip()) if token]
    normalized: list[str] = []
    for token in tokens:
        bare = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", token)
        if not bare:
            continue
        lower = bare.lower()
        if lower in {"llm", "rag", "mcp", "q&a", "qa", "cli", "ide", "api", "pdf"}:
            normalized.append(lower.upper() if lower != "q&a" else "Q&A")
        elif lower == "obsidian":
            normalized.append("Obsidian")
        elif lower == "markdown":
            normalized.append("Markdown")
        else:
            normalized.append(lower.capitalize())
    return " ".join(normalized).strip()


def extract_section_bullets(text: str, section_title: str) -> list[str]:
    for section in split_sections(text):
        if section["title"].strip().lower() != section_title.strip().lower():
            continue
        bullets: list[str] = []
        for raw_line in section["body"].splitlines():
            stripped = raw_line.strip()
            if stripped.startswith(("- ", "* ", "+ ")):
                bullets.append(stripped[2:].strip())
        return bullets
    return []


def _coerce_scalar(value) -> str:
    if isinstance(value, list):
        return str(value[0]).strip() if value else ""
    if value is None:
        return ""
    return str(value).strip()


def _strip_wikilink_markup(value: str) -> str:
    stripped = value.strip()
    match = re.fullmatch(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]", stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _looks_like_section_label(value: str) -> bool:
    if not SECTION_LABEL_RE.match(value):
        return False
    if "http://" in value or "https://" in value:
        return False
    return True


def _is_useful_phrase(value: str) -> bool:
    if not value or len(value) < 3 or len(value) > 60:
        return False
    lower = value.lower()
    if lower in STOPWORDS:
        return False
    if all(token.lower() in STOPWORDS for token in value.split()):
        return False
    return True
