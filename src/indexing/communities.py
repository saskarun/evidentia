"""Step 4 (level 2): hierarchical community detection (Louvain, fine -> coarse) over the entity
graph, with each community summarised by Sonnet. Also computes graph centrality (PageRank)."""
from __future__ import annotations

import hashlib
import json

import networkx as nx
from pydantic import BaseModel

from src.config import get_settings
from src.llm import get_llm, structured

SUMMARY_PROMPT = """You write compact community summaries for a healthcare knowledge graph.
Given the member entities and the relations among them, write 3-5 sentences describing what this
cluster is about and which relations matter (interactions, policies, requirements, contraindications).
Use only the provided facts. Do not give medical advice."""


class Summary(BaseModel):
    title: str
    summary: str


def build_nx(entities: list[dict], edges: list[dict]) -> nx.Graph:
    g = nx.Graph()
    for e in entities:
        g.add_node(e["id"])
    for e in edges:
        w = e["weight"]
        if g.has_edge(e["head"], e["tail"]):
            g[e["head"]][e["tail"]]["weight"] += w
        else:
            g.add_edge(e["head"], e["tail"], weight=w)
    return g


def centrality(g: nx.Graph) -> dict[str, float]:
    return nx.pagerank(g, weight="weight") if g.number_of_edges() else {n: 0.0 for n in g}


def detect(g: nx.Graph, seed: int = 42) -> list[list[set[str]]]:
    """Hierarchy of partitions, fine -> coarse (identical levels collapsed, max 2 kept)."""
    levels: list[list[set[str]]] = []
    comps = [c for c in nx.connected_components(g) if len(c) > 1]
    sub = g.subgraph(set().union(*comps)) if comps else nx.Graph()
    for part in nx.community.louvain_partitions(sub, weight="weight", seed=seed):
        part = [set(p) for p in part if len(p) > 1]
        if not levels or sorted(map(sorted, part)) != sorted(map(sorted, levels[-1])):
            levels.append(part)
    if len(levels) > 2:
        levels = [levels[0], levels[-1]]
    return levels


def summarise(members: list[dict], edges: list[dict]) -> Summary:
    names = {m["id"]: m["name"] for m in members}
    facts = [f"{names[e['head']]} --{e['relation']}--> {names[e['tail']]}" for e in edges
             if e["head"] in names and e["tail"] in names][:60]
    user = "Entities:\n" + "\n".join(f"- {m['name']} ({m['type']}): {m['description']}" for m in members) + "\n\nRelations:\n" + "\n".join(facts)
    s = get_settings()
    key = hashlib.sha256(f"v1|{s.llm_model}|{user}".encode()).hexdigest()[:24]
    p = s.cache_dir / "community" / f"{key}.json"
    if p.exists():
        return Summary(**json.loads(p.read_text()))
    llm = structured(get_llm(s.synthesis_temperature, max_tokens=600), Summary)
    out: Summary = llm.invoke([{"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": user}])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(out.model_dump_json())
    return out
