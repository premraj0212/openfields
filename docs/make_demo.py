"""Re-create the README pictures. Needs a running OpenFields with the six samples read, and Chrome.

uv run --with playwright python docs/make_demo.py http://localhost:8000 supplier-invoices
"""

import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

base, project = sys.argv[1:3]
out = Path(__file__).parent / "images"
frames, times = [], []

with sync_playwright() as p:
    page = p.chromium.launch(channel="chrome").new_page(
        viewport={"width": 1280, "height": 800}, device_scale_factor=2, reduced_motion="reduce"
    )

    def shot(ms):
        page.mouse.move(640, 5)  # away from anything that reacts to the pointer
        page.wait_for_timeout(250)
        frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB"))
        times.append(ms)

    page.goto(f"{base}/#/{project}/documents")
    page.get_by_role("link", name="invoice-05.jpg").wait_for()
    shot(2200)
    frames[-1].save(out / "documents.png", optimize=True)
    page.get_by_role("link", name="invoice-05.jpg").click()
    page.locator("#total").wait_for()
    page.wait_for_load_state("networkidle")
    for name in ("vendor", "invoice_date", "total"):
        page.locator(f"#{name}").focus()
        shot(1300)
    frames[-1].save(out / "review.png", optimize=True)
    page.locator("#total").fill("1482.03")
    shot(1200)
    page.get_by_role("button", name="Save for later").click()
    page.locator("#total-why").wait_for()
    shot(2600)
    page.get_by_role("button", name="Use “$15,616.51”").click()
    shot(1400)
    page.locator("#total").press("Enter")
    shot(1000)
    page.get_by_role("button", name="Approve").click()
    page.wait_for_timeout(600)
    page.goto(f"{base}/#/{project}/publish")
    page.wait_for_timeout(500)
    page.get_by_role("button", name="Publish").last.click()
    page.wait_for_timeout(800)
    shot(3500)
    frames[-1].save(out / "publish.png", optimize=True)

small = [f.resize((1100, 688), Image.LANCZOS) for f in frames]
palette = small[3].quantize(240)  # the frame that shows every colour
small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in small]
small[0].save(
    out / "demo.gif", save_all=True, append_images=small[1:], duration=times, loop=0, optimize=True
)
