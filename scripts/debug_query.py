"""Debug helper: run the query graph and print unsupported claims + final raw answer. python scripts/debug_query.py <tenant> "q" """
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.graph.query_graph import QueryEngine
from src.mcp_servers.hub import McpHub

async def main():
    async with McpHub("inproc") as hub:
        eng = QueryEngine(hub)
        inp, cfg = eng._inputs(sys.argv[1], sys.argv[2])
        cfg["configurable"]["use_cache"] = False
        out = await eng.graph.ainvoke(inp, cfg)
        for a in out.get("attempt_log", []): print("ATTEMPT", a)
        for u in out["verification"]["unsupported"]:
            print("UNSUP:", repr(u["claim"][:220]), u["reasons"])
        print("attempts", out["attempt"], "hops", out["hops"], "\n--- RAW ---\n", out["raw_answer"])
asyncio.run(main())
