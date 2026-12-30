"""Load curated Markdown, enforce ACL boundaries, and split heading-aware chunks."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence, Union

import yaml

from rag_platform.models import Chunk, DocumentMeta

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
REQUIRED_META_FIELDS = ("id", "title", "source_url", "updated_at", "owner")
SKIP_FILENAMES = {"attribution.md"}
PUBLIC_ACCESS = "public"

MetaValue = Union[str, list[str]]


class IngestError(ValueError):
    """Raised when a corpus document cannot be parsed."""


@dataclass
class IngestResult:
    documents: list[DocumentMeta]
    chunks: list[Chunk]
    skipped_restricted: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    skipped_missing_acl: list[str] = field(default_factory=list)


def default_corpus_dir() -> Path:
    env_dir = os.environ.get("RAG_CORPUS_DIR")
    if env_dir:
        return Path(env_dir)
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / "corpus",
        here.parents[2] / "corpus",
        Path("/app/corpus"),
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return Path.cwd() / "corpus"


def _normalize_acl(raw_acl: object) -> list[str]:
    if raw_acl is None:
        return []
    if isinstance(raw_acl, str):
        value = raw_acl.strip()
        return [value] if value else []
    if isinstance(raw_acl, (list, tuple)):
        roles: list[str] = []
        for item in raw_acl:
            if item is None:
                continue
            role = str(item).strip()
            if role:
                roles.append(role)
        return roles
    return []


def parse_frontmatter(raw: str) -> tuple[dict[str, MetaValue], str]:
    match = FRONTMATTER_RE.match(raw)
    if not match:
        raise IngestError("document is missing YAML frontmatter delimited by ---")
    loaded = yaml.safe_load(match.group(1)) or {}
    if not isinstance(loaded, dict):
        raise IngestError("frontmatter must be a YAML mapping")
    meta: dict[str, MetaValue] = {}
    for key in REQUIRED_META_FIELDS:
        if key not in loaded or loaded[key] is None or str(loaded[key]).strip() == "":
            raise IngestError("frontmatter missing required field: {}".format(key))
        meta[key] = str(loaded[key]).strip()
    access_raw = loaded.get("access")
    if access_raw is None or str(access_raw).strip() == "":
        meta["access"] = ""
    else:
        meta["access"] = str(access_raw).strip()
    meta["acl"] = _normalize_acl(loaded.get("acl"))
    body = match.group(2).strip()
    return meta, body


def parse_markdown_file(path: Path) -> tuple[DocumentMeta, str]:
    raw = path.read_text(encoding="utf-8")
    meta_map, body = parse_frontmatter(raw)
    acl_value = meta_map["acl"]
    acl = list(acl_value) if isinstance(acl_value, list) else []
    return (
        DocumentMeta(
            id=str(meta_map["id"]),
            title=str(meta_map["title"]),
            source_url=str(meta_map["source_url"]),
            updated_at=str(meta_map["updated_at"]),
            owner=str(meta_map["owner"]),
            access=str(meta_map["access"]),
            acl=acl,
        ),
        body,
    )


def is_public_document(meta: DocumentMeta) -> bool:
    return meta.access == PUBLIC_ACCESS or "public" in meta.acl


def document_has_acl(meta: DocumentMeta) -> bool:
    return bool(meta.acl)


def _split_sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_title = "Introduction"
    current_lines: list[str] = []

    def flush() -> None:
        text = "\n".join(current_lines).strip()
        if text:
            sections.append((current_title, text))

    for line in body.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            flush()
            current_title = heading.group(2).strip()
            current_lines = [line]
        else:
            current_lines.append(line)
    flush()
    return sections


def split_text_windows(text: str, max_chars: int, overlap: int) -> list[str]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap < 0:
        raise ValueError("overlap must be non-negative")
    if overlap >= max_chars:
        raise ValueError("overlap must be smaller than max_chars")
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    windows: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            newline = cleaned.rfind("\n", start, end)
            space = cleaned.rfind(" ", start, end)
            break_at = newline if newline > start else space
            if break_at > start:
                end = break_at
        piece = cleaned[start:end].strip()
        if piece:
            windows.append(piece)
        if end >= length:
            break
        next_start = end - overlap
        if next_start <= start:
            next_start = start + 1
        start = next_start
    return windows


def chunk_document(
    meta: DocumentMeta,
    body: str,
    max_chars: int = 1200,
    overlap: int = 150,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    sections = _split_sections(body)
    chunk_index = 0
    for section_title, section_text in sections:
        for window in split_text_windows(section_text, max_chars=max_chars, overlap=overlap):
            chunk_index += 1
            chunks.append(
                Chunk(
                    chunk_id="{}:{:03d}".format(meta.id, chunk_index),
                    doc_id=meta.id,
                    title=meta.title,
                    section=section_title,
                    text=window,
                    source_url=meta.source_url,
                    updated_at=meta.updated_at,
                    owner=meta.owner,
                    access=meta.access or PUBLIC_ACCESS,
                    acl=list(meta.acl),
                )
            )
    return chunks


def iter_markdown_files(corpus_dir: Path) -> Iterable[Path]:
    if not corpus_dir.is_dir():
        raise IngestError("corpus directory does not exist: {}".format(corpus_dir))
    for path in sorted(corpus_dir.glob("*.md")):
        if path.name.lower() in SKIP_FILENAMES:
            continue
        yield path


def load_corpus(
    corpus_dir: Optional[Path] = None,
    access_mode: str = PUBLIC_ACCESS,
    max_chars: int = 1200,
    overlap: int = 150,
) -> IngestResult:
    # access_mode is kept for call-site compatibility. Indexing is ACL-based:
    # documents with a non-empty ACL are indexed, and query-time policy filters them.
    _ = access_mode
    root = Path(corpus_dir) if corpus_dir is not None else default_corpus_dir()
    documents: list[DocumentMeta] = []
    chunks: list[Chunk] = []
    skipped_restricted: list[str] = []
    skipped_files: list[str] = []
    skipped_missing_acl: list[str] = []

    for path in iter_markdown_files(root):
        try:
            meta, body = parse_markdown_file(path)
        except IngestError as exc:
            raise IngestError("{}: {}".format(path.name, exc)) from exc
        if not document_has_acl(meta):
            skipped_missing_acl.append(meta.id)
            continue
        documents.append(meta)
        chunks.extend(chunk_document(meta, body, max_chars=max_chars, overlap=overlap))

    documents.sort(key=lambda item: item.id)
    return IngestResult(
        documents=documents,
        chunks=chunks,
        skipped_restricted=sorted(skipped_restricted),
        skipped_files=skipped_files,
        skipped_missing_acl=sorted(skipped_missing_acl),
    )


def indexed_doc_ids(chunks: Sequence[Chunk]) -> list[str]:
    return sorted({chunk.doc_id for chunk in chunks})
