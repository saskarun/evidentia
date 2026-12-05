"""Step 2: entity-aware semantic chunking.

* ~chunk_size tokens (default 500) with chunk_overlap (default 50) carried between chunks of
  the same section;
* every chunk starts with its section breadcrumb (medical section headers are preserved);
* a hard boundary is placed at H1/H2 changes (a new drug / policy starts a new chunk);
* tables are atomic; a table followed by a Contraindications/Warning paragraph is glued so a
  dosage table is never separated from its warning; oversize tables split by row with the
  header row repeated;
* each chunk records the canonical entity ids it mentions (chunk -> entity pointer); the
  entity -> chunk pointers are materialised in the graph (MENTIONS edges).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.config import get_settings
from src.ingestion.models import Chunk, Document
from src.ingestion.resolver import get_resolver
from src.ingestion.tokenizer import bge_token_count, count_tokens, tail_tokens

_HEAD = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


@dataclass
class Block:
    path: tuple[str, ...]
    kind: str  # para | table
    text: str
    h2: str  # identifies the H1/H2 section for hard boundaries


def parse_blocks(doc: Document) -> list[Block]:
    stack: dict[int, str] = {}
    blocks: list[Block] = []
    buf: list[str] = []
    kind = "para"

    def path():
        return tuple(stack[k] for k in sorted(stack))

    def h2key():
        return "|".join(stack[k] for k in sorted(stack) if k <= 2)

    def flush():
        nonlocal kind
        if buf:
            txt = "\n".join(buf).strip()
            if txt:
                blocks.append(Block(path(), kind, txt, h2key()))
        buf.clear()
        kind = "para"

    for line in doc.text.splitlines():
        if line.startswith("> SYNTHETIC"):
            continue
        m = _HEAD.match(line)
        if m:
            flush()
            lvl = len(m.group(1))
            for k in [k for k in stack if k >= lvl]:
                del stack[k]
            stack[lvl] = m.group(2)
            continue
        if not line.strip():
            flush()
            continue
        is_table = line.lstrip().startswith("|")
        if buf and (is_table != (kind == "table")):
            flush()
        kind = "table" if is_table else "para"
        buf.append(line)
    flush()
    # glue table + following warning paragraph so dosage tables stay with contraindications
    merged: list[Block] = []
    for b in blocks:
        if (merged and merged[-1].kind == "table" and b.kind == "para"
                and re.match(r"\*\*(contraindication|warning)", b.text, re.I) and merged[-1].h2 == b.h2):
            prev = merged.pop()
            merged.append(Block(prev.path, "table+warning", prev.text + "\n\n" + b.text, prev.h2))
        else:
            merged.append(b)
    return merged


def _split_table(text: str, budget: int) -> list[str]:
    lines = text.splitlines()
    head, rows = lines[:2], lines[2:]
    parts, cur = [], []
    for r in rows:
        if cur and count_tokens("\n".join(head + cur + [r])) > budget:
            parts.append("\n".join(head + cur))
            cur = []
        cur.append(r)
    if cur:
        parts.append("\n".join(head + cur))
    return parts


def _split_sentences(text: str, budget: int) -> list[str]:
    sents = re.split(r"(?<=[.!?])\s+", text)
    parts, cur = [], ""
    for s in sents:
        if cur and count_tokens(cur + " " + s) > budget:
            parts.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        parts.append(cur)
    return parts


def chunk_document(doc: Document, chunk_size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    s = get_settings()
    size = chunk_size or s.chunk_size
    ov = s.chunk_overlap if overlap is None else overlap
    resolver = get_resolver()
    blocks = parse_blocks(doc)

    out: list[Chunk] = []
    cur_blocks: list[str] = []
    cur_path: tuple[str, ...] = ()
    cur_h2 = None
    carry = ""  # overlap text carried from the previous chunk of the same section

    def crumb(p):
        return " > ".join((doc.title,) + tuple(x for x in p if x != doc.title))

    def emit():
        nonlocal cur_blocks, carry
        if not cur_blocks:
            return
        body = "\n\n".join(cur_blocks)
        text = f"[{crumb(cur_path)}]\n\n" + (f"(...) {carry}\n\n" if carry else "") + body
        n = len(out)
        out.append(Chunk(
            chunk_id=f"{doc.doc_id}#c{n:03d}", doc_id=doc.doc_id, tenant=doc.tenant,
            section_path=crumb(cur_path), text=text, token_count=count_tokens(text),
            bge_tokens=bge_token_count(text), entity_ids=resolver.find_mentions(text),
        ))
        carry = tail_tokens(body, ov) if ov else ""
        cur_blocks = []

    for b in blocks:
        if cur_h2 is not None and b.h2 != cur_h2:
            emit()
            carry = ""
        cur_h2 = b.h2
        budget = size - count_tokens(crumb(b.path)) - ov - 8
        pieces = [b.text]
        if count_tokens(b.text) > budget:
            pieces = _split_table(b.text, budget) if b.kind.startswith("table") else _split_sentences(b.text, budget)
        for piece in pieces:
            used = count_tokens("\n\n".join(cur_blocks)) if cur_blocks else 0
            if cur_blocks and (used + count_tokens(piece) > budget or b.path != cur_path and used > budget * 0.6):
                emit()
            if not cur_blocks:
                cur_path = b.path
            cur_blocks.append(piece)
    emit()
    return out
