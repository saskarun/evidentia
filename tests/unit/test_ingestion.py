import pytest

from src.config import get_settings, update_hyperparameters
from src.ingestion.chunker import chunk_document, parse_blocks
from src.ingestion.models import Document
from src.ingestion.resolver import get_resolver
from src.ingestion.tokenizer import count_tokens


def test_resolver_canonicalises_brand_generic_icd_and_abbrev():
    r = get_resolver()
    assert r.resolve("Mounjaro") == r.resolve("tirzepatide") == r.resolve("Zepbound") == "DRUG:tirzepatide"
    assert r.resolve("E11.9") == "COND:t2dm" and r.resolve("T2DM") == "COND:t2dm"
    assert r.resolve("9000101") == "DRUG:tirzepatide"  # synthetic RxNorm code
    assert r.resolve("Mounjaroo") == "DRUG:tirzepatide"  # fuzzy
    assert r.resolve("nonexistent drugname") is None


def test_find_mentions_longest_match_and_case_rules():
    r = get_resolver()
    ids = r.find_mentions("Patients on Verzenio with CYP3A4 inhibitors; documented metformin trial; ra and RA")
    assert "DRUG:abemaciclib" in ids and "ENZ:cyp3a4" in ids
    assert "REQ:metformin_trial" in ids and "DRUG:metformin" not in ids  # longest match wins
    assert ids.count("COND:ra") == 1


def _doc(text):
    return Document("T-DOC", "hospital_a", "Doc", "x", "markdown", text)


def test_table_stays_atomic_with_warning():
    text = ("# Doc\n\n## Drug A\n\n### Dose\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
            "**Contraindications and warnings:** Do not use in X.\n")
    blocks = parse_blocks(_doc(text))
    assert any(b.kind == "table+warning" for b in blocks)
    chunks = chunk_document(_doc(text))
    assert len(chunks) == 1 and "| 1 | 2 |" in chunks[0].text and "Do not use in X" in chunks[0].text


def test_chunk_size_overlap_and_headers():
    sent = "Tirzepatide requires prior authorization under policy PA-ENDO-01 for adults. "
    text = "# Doc\n\n## Sec\n\n" + "\n\n".join(sent * 6 for _ in range(30))
    chunks = chunk_document(_doc(text), chunk_size=200, overlap=30)
    assert len(chunks) > 3
    assert all(c.token_count <= 200 + 30 for c in chunks)  # budget + carried overlap
    assert all(c.section_path.startswith("Doc") and c.text.startswith("[Doc") for c in chunks)
    assert "(...)" in chunks[1].text  # overlap carried into following chunk
    assert chunks[0].entity_ids and "DRUG:tirzepatide" in chunks[0].entity_ids


def test_h2_boundary_starts_new_chunk():
    text = "# Doc\n\n## Abemaciclib\n\nabemaciclib text.\n\n## Selpercatinib\n\nselpercatinib text.\n"
    chunks = chunk_document(_doc(text))
    assert len(chunks) == 2


def test_hyperparameter_validation():
    s = update_hyperparameters(max_hops=1)
    assert s.max_hops == 1
    with pytest.raises(Exception):
        update_hyperparameters(max_hops=7)
    with pytest.raises(ValueError):
        update_hyperparameters(llm_model="x")
    update_hyperparameters(max_hops=2)
    assert get_settings().chunk_size == 500 and get_settings().chunk_overlap == 50
    assert get_settings().rrf_k == 60 and get_settings().top_k_edges == 15 and get_settings().cache_threshold == 0.94
    assert get_settings().synthesis_temperature == 0.0 and get_settings().extraction_temperature == 0.1
