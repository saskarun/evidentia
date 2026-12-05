"""Run the ingestion LangGraph for all tenants: python scripts/run_ingest.py [tenant ...]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import TENANTS
from src.graph.ingestion_graph import ingest_tenant

for t in (sys.argv[1:] or list(TENANTS)):
    print(json.dumps(ingest_tenant(t), indent=2))
