"""Step 1: load clinical PDFs, DOCX SOPs and FHIR/JSON into markdown-like Documents."""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.config import get_settings
from src.ingestion.models import Document

SHORT = {"hospital_a": "HA", "hospital_b": "HB"}


def _doc_id(tenant: str, path: Path) -> str:
    return f"{SHORT.get(tenant, tenant)}-{path.stem.upper()}"


def load_markdown(path: Path, tenant: str) -> Document:
    text = path.read_text(encoding="utf-8")
    title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), path.stem)
    return Document(_doc_id(tenant, path), tenant, title, str(path), "markdown", text)


def load_docx(path: Path, tenant: str) -> Document:
    from docx import Document as Docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = Docx(str(path))
    out: list[str] = []
    title = path.stem
    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            if not p.text.strip():
                continue
            m = re.match(r"Heading (\d)", p.style.name or "")
            if m:
                lvl = int(m.group(1))
                if lvl == 1:
                    title = p.text.strip()
                out.append(f"{'#' * lvl} {p.text.strip()}\n")
            else:
                out.append(p.text.strip() + "\n")
        elif tag == "tbl":
            t = Table(el, d)
            rows = [[c.text.strip().replace("|", "/") for c in r.cells] for r in t.rows]
            if rows:
                out.append("| " + " | ".join(rows[0]) + " |")
                out.append("|" + "---|" * len(rows[0]))
                out.extend("| " + " | ".join(r) + " |" for r in rows[1:])
                out.append("")
    return Document(_doc_id(tenant, path), tenant, title, str(path), "docx", "\n".join(out))


_HEAD = re.compile(r"^\d+(\.\d+)*\s+[A-Z][A-Z0-9 ,&/-]+$")


def load_pdf(path: Path, tenant: str) -> Document:
    from pypdf import PdfReader

    lines: list[str] = []
    for page in PdfReader(str(path)).pages:
        lines.extend((page.extract_text() or "").splitlines())
    out: list[str] = []
    buf: list[str] = []

    def flush():
        if buf:
            out.append(" ".join(buf) + "\n")
            buf.clear()

    title = path.stem
    for i, ln in enumerate(l.strip() for l in lines):
        if not ln:
            flush()
        elif _HEAD.match(ln):
            flush()
            out.append(f"## {ln}\n")
        elif i == 0:
            title = ln
            out.append(f"# {ln}\n")
        else:
            buf.append(ln)
    flush()
    return Document(_doc_id(tenant, path), tenant, title, str(path), "pdf", "\n".join(out))


def load_fhir(path: Path, tenant: str) -> Document:
    """Flatten FHIR MedicationKnowledge resources into readable sections (one per resource)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out = [f"# FHIR MedicationKnowledge bundle {data.get('id', path.stem)}\n"]
    for entry in data.get("entry", []):
        r = entry["resource"]
        coding = (r.get("code", {}).get("coding") or [{}])[0]
        out.append(f"## MedicationKnowledge: {coding.get('display', r.get('id'))}\n")
        lines = [f"Code {coding.get('code')} ({coding.get('system')}). Synonyms: {', '.join(r.get('synonym', [])) or 'none'}."]
        if r.get("doseForm", {}).get("text"):
            lines.append(r["doseForm"]["text"])
        for g in r.get("indicationGuideline", []):
            for ind in g.get("indication", []):
                c = ind["concept"]
                code = (c.get("coding") or [{}])[0].get("code", "")
                lines.append(f"Indication: {c['text']} (ICD-10 {code}).")
        for ci in r.get("contraindication", []):
            lines.append(f"Contraindication: {ci['text']}.")
        for ex in r.get("extension", []):
            lines.append(f"{ex['url']}: {ex['valueString']}.")
        out.append("\n".join(lines) + "\n")
    return Document(_doc_id(tenant, path), tenant, out[0][2:].strip(), str(path), "fhir", "\n".join(out))


LOADERS = {".md": load_markdown, ".docx": load_docx, ".pdf": load_pdf, ".json": load_fhir}


def load_tenant_documents(tenant: str, raw_dir: Path | None = None) -> list[Document]:
    raw = (raw_dir or get_settings().raw_dir) / tenant
    docs = []
    for p in sorted(raw.iterdir()):
        loader = LOADERS.get(p.suffix.lower())
        if loader:
            docs.append(loader(p, tenant))
    return docs
