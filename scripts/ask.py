"""Ask the query graph: python scripts/ask.py <tenant> "question" [--no-cache] [--mode inproc]"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.graph.query_graph import QueryEngine
from src.mcp_servers.hub import McpHub


async def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tenant, q = args[0], args[1]
    mode = "inproc" if "--inproc" in sys.argv else "stdio"
    async with McpHub(mode) as hub:
        eng = QueryEngine(hub)
        async for ev in eng.stream(tenant, q, use_cache="--no-cache" not in sys.argv):
            if ev["type"] == "stage":
                print("  stage", {k: v for k, v in ev.items() if k not in ("type", "stats")}, file=sys.stderr)
            elif ev["type"] == "final":
                r = ev["result"]
                print("\n" + r["answer"] + "\n")
                print(json.dumps({k: r[k] for k in ("flags", "hops", "seeds", "tokens", "verification", "model", "cache", "total_ms")}, indent=1, default=str))
                print("timings", r["timings"])


asyncio.run(main())
