"""Requires ingestion to have run (data/kuzu, data/chroma populated)."""
import pytest

from src.config import TENANTS
from src.indexing.graph_store import GraphStore
from src.indexing.vector_store import VectorStore

pytestmark = pytest.mark.skipif(not (__import__("src.config", fromlist=["x"]).get_settings().kuzu_dir / "hospital_a").exists(),
                                reason="run scripts/run_ingest.py first")


def test_graph_has_typed_edges_and_bidirectional_pointers():
    g = GraphStore("hospital_a")
    c = g.counts()
    assert c["entities"] > 50 and c["edges"] > 80 and c["mentions"] > 100
    rows = g.cypher("MATCH (a:Entity {id:'DRUG:abemaciclib'})-[r:REL {rel:'METABOLIZED_BY'}]->(b:Entity) RETURN b.id")
    assert rows == [["ENZ:cyp3a4"]]
    # chunk -> entity and entity -> chunk pointers both exist
    assert g.entity_chunk_ids("DRUG:abemaciclib")
    assert g.chunks_for_entities(["DRUG:abemaciclib"])


def test_read_only_cypher():
    with pytest.raises(PermissionError):
        GraphStore("hospital_a").cypher("MATCH (a:Entity) DETACH DELETE a")


def test_tenant_partitioning_in_graph_and_vectors():
    a, b = GraphStore("hospital_a"), GraphStore("hospital_b")
    def req(g):
        return sorted(r[0] for r in g.cypher("MATCH (:Entity {id:'POL:pa_endo_01'})-[r:REL {rel:'POLICY_REQUIRES'}]->(b:Entity) RETURN b.id"))
    assert "REQ:metformin_trial" in req(a)
    assert "REQ:metformin_trial" not in req(b)  # hospital_b has no step therapy
    vs = VectorStore()
    for tenant in TENANTS:
        for level in ("entity", "community", "chunk"):
            hits = vs.search(level, "prior authorization requirements", tenant, k=5)
            assert hits and all(h["metadata"]["tenant"] == tenant for h in hits)


def test_three_embedding_levels_present():
    vs = VectorStore()
    for level in ("entity", "community", "chunk"):
        assert vs.count(level, "hospital_a") > 0


def test_semantic_entry_point_finds_entity():
    hits = VectorStore().search("entity", "Which drug is Mounjaro?", "hospital_a", k=3)
    assert any(h["metadata"]["entity_id"] == "DRUG:tirzepatide" for h in hits)
