from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Document:
    doc_id: str
    tenant: str
    title: str
    source_path: str
    kind: str  # pdf | docx | fhir | markdown
    text: str  # markdown-like text with '#' headings and '|' tables


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    tenant: str
    section_path: str
    text: str
    token_count: int  # tiktoken tokens (context budgeting)
    bge_tokens: int  # bge sub-word tokens (embedding window)
    entity_ids: list[str] = field(default_factory=list)  # chunk -> entity pointers

    def to_dict(self):
        return asdict(self)


@dataclass
class Triple:
    head: str  # canonical entity id
    relation: str
    tail: str  # canonical entity id
    provenance: str  # chunk_id
    doc_id: str
    tenant: str
    evidence: str = ""

    def to_dict(self):
        return asdict(self)
