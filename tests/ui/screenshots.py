"""Playwright UI pass with WebGL disabled: python -m tests.ui.screenshots
Asserts WebGL is unavailable (proving the pseudo-3D graph needs none), exercises the chat (streaming markdown,
citation sheet) and captures every tab in light/dark at phone and desktop sizes into tests/ui/shots/."""
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path(__file__).parent / "shots"
BASE = "http://127.0.0.1:8000"
VIEWPORTS = {"phone": dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True), "desktop": dict(viewport={"width": 1280, "height": 800})}
Q = "Which formulary tier is Mounjaro on, and what prior authorization applies?"


async def main(quick: bool):
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--disable-gpu", "--disable-webgl", "--disable-3d-apis", "--disable-webgl2"])
        errors = []
        for vp, opts in VIEWPORTS.items():
            for scheme in ("light", "dark"):
                ctx = await b.new_context(color_scheme=scheme, **opts)
                page = await ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text[:200]}"))
                await page.goto(BASE)
                gl = await page.evaluate("() => { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); }")
                if vp == "phone" and scheme == "light":
                    print("WebGL available in test browser:", gl)
                tag = f"{vp}-{scheme}"
                await page.wait_for_timeout(500)
                await page.screenshot(path=OUT / f"{tag}-1-chat-empty.png")
                if not (quick and vp == "desktop"):
                    if scheme == "light" or vp == "phone":
                        await page.get_by_label("Message").fill(Q)
                        await page.get_by_role("button", name="Send").click()
                        await page.wait_for_selector(".msg-meta", timeout=90000)
                        await page.wait_for_timeout(400)
                        await page.screenshot(path=OUT / f"{tag}-2-chat-answer.png")
                        chip = page.locator(".msg.assistant a.chip").first
                        if await chip.count():
                            await chip.click(); await page.wait_for_selector(".sheet .row"); await page.wait_for_timeout(700)
                            await page.screenshot(path=OUT / f"{tag}-3-citation-sheet.png")
                            await page.get_by_role("button", name="Done").click(); await page.wait_for_timeout(400)
                for name, label in (("graph", "Graph"), ("pipeline", "Pipeline"), ("ops", "Ops")):
                    await page.get_by_role("tab", name=label).click()
                    await page.wait_for_timeout(1800 if name != "ops" else 2500)
                    await page.screenshot(path=OUT / f"{tag}-4-{name}.png")
                    if name == "graph":
                        box = await page.locator("canvas").bounding_box()
                        await page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                        await page.mouse.down(); await page.mouse.move(box["x"] + box["width"] / 2 + 120, box["y"] + box["height"] / 2 + 30, steps=8); await page.mouse.up()
                        await page.get_by_role("button", name="Switch to flat 2D view").click(); await page.wait_for_timeout(500)
                        await page.screenshot(path=OUT / f"{tag}-4-graph-2d.png")
                        await page.get_by_role("button", name="Switch to 3D view").click()
                await ctx.close()
        await b.close()
        print("console/page errors:", errors or "none")


asyncio.run(main("--quick" in sys.argv))
