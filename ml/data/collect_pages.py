"""Collect text lines and close-up crops from public pages, for labelling.

Uses the installed Chrome with an empty profile. It never logs in, clicks or
submits anything, and skips pages that robots.txt disallows.
Run from the repository root: python ml/data/collect_pages.py
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import itertools
import json
import shutil
import subprocess
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "ml" / "data" / "external" / "pages"
URL_FILE = Path(__file__).with_name("page_urls.txt")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
TABS = 8
PAGE_SECONDS = 40

# Text is taken the same way as in extension/content.js, so training matches real scans.
PAGE_SCRIPT = r"""
(() => {
  const taken = new WeakSet(), parts = new Set();
  document.querySelectorAll("p, li, span, div.terms, div.tc, article, section").forEach((el) => {
    for (let p = el.parentElement; p; p = p.parentElement) if (taken.has(p)) return;
    const text = el.innerText?.trim();
    if (text && text.length > 30) { taken.add(el); parts.add(text); }
  });
  const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
  const background = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e), c = rgb(s.backgroundColor);
      if (s.backgroundImage !== "none") return null;
      if (c.length === 3 || c[3] > 0.9) return c.slice(0, 3);
    }
    return [255, 255, 255];
  };
  const light = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (el) => {
    const bg = background(el); if (!bg) return null;
    const a = light(rgb(getComputedStyle(el).color).slice(0, 3)), b = light(bg);
    return +((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)).toFixed(2);
  };
  const info = (el, target = el) => {
    const r = target.getBoundingClientRect(), s = getComputedStyle(el);
    if (r.width < 6 || r.height < 6 || s.visibility === "hidden" || +s.opacity === 0 || r.left < 0 || r.right > innerWidth + 5) return null;
    return { x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height, text: (target.innerText || el.value || "").trim().slice(0, 300),
             font: parseFloat(s.fontSize), contrast: contrast(el), background: s.backgroundColor };
  };
  const list = (els, n) => els.filter(Boolean).slice(0, n);
  const all = (q) => [...document.querySelectorAll(q)];
  const TERMS = /\bt&c|terms|conditions|charges?\b|fees?\b|interest|p\.a|subject to|\*/i;
  return {
    title: document.title,
    text: [...parts].join("\n").substring(0, 50000),
    checkboxes: list(all("input[type=checkbox]").map((el) => {
      const i = info(el, el.closest("label") || el.labels?.[0] || el.parentElement); return i && { ...i, checked: el.checked };
    }), 12),
    buttons: list(all("button, a[role=button], input[type=submit], a[class*=btn i], a[class*=button i]").map((el) => { const i = info(el); return i && i.text && i.h < 120 ? i : null; }), 40),
    small: list(all("p, span, small, li, div, sup").filter((el) => !el.children.length || el.matches("p, small")).map((el) => {
      const i = info(el); return i && i.text.length > 40 && TERMS.test(i.text) && (i.font <= 11 || (i.contrast && i.contrast < 3)) ? i : null;
    }), 8),
    exits: list(all("a, button").filter((el) => /unsubscribe|cancel|opt[- ]?out|close (my )?account|manage (cookies|preferences)|no,? thanks|not now|skip|decline|reject/i.test(el.innerText || "")).map((el) => info(el)), 8),
  };
})()
"""


class Tab:
    """A Chrome tab, driven over the DevTools protocol."""

    def __init__(self, socket) -> None:
        """Wrap an open DevTools websocket."""
        self._socket, self._ids = socket, itertools.count(1)

    async def call(self, method: str, **params) -> dict:
        """Send one command and return its result."""
        wanted = next(self._ids)
        await self._socket.send(json.dumps({"id": wanted, "method": method, "params": params}))
        while True:
            reply = json.loads(await self._socket.recv())
            if reply.get("id") == wanted:
                if "error" in reply:
                    raise RuntimeError(reply["error"]["message"])
                return reply["result"]

    async def evaluate(self, script: str):
        """Run JavaScript in the page and return its value."""
        return (await self.call("Runtime.evaluate", expression=script, returnByValue=True))["result"].get("value")


async def allowed(client: httpx.AsyncClient, url: str) -> bool:
    """Return whether robots.txt lets a general crawler open the page."""
    parts = urlparse(url)
    try:
        reply = await client.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except httpx.HTTPError:
        return False
    if reply.status_code in (401, 403) or reply.status_code >= 500:
        return False
    rules = RobotFileParser()
    rules.parse(reply.text.splitlines() if reply.status_code == 200 else [])
    return rules.can_fetch("*", url)


def crop_regions(page: dict) -> list[dict]:
    """Choose the parts of the page to photograph, each with some surroundings."""
    regions = []
    for kind in ("checkboxes", "small", "exits"):
        regions += [{"kind": kind, "items": [item]} for item in page[kind]]
    # Buttons only mislead next to each other, so keep groups of close buttons.
    buttons, used = page["buttons"], set()
    for i, first in enumerate(buttons):
        if i in used:
            continue
        group = [j for j, other in enumerate(buttons) if j not in used
                 and abs(other["y"] - first["y"]) < 140 and abs(other["x"] - first["x"]) < 420]
        if 2 <= len(group) <= 4:
            used.update(group)
            regions.append({"kind": "buttons", "items": [buttons[j] for j in group]})
    for region in regions:
        items = region["items"]
        left, top = min(i["x"] for i in items), min(i["y"] for i in items)
        right, bottom = max(i["x"] + i["w"] for i in items), max(i["y"] + i["h"] for i in items)
        middle_x, middle_y = (left + right) / 2, (top + bottom) / 2
        side_w, side_h = max(420, right - left + 80), max(300, bottom - top + 120)
        x = min(max(0, middle_x - side_w / 2), max(0, 1366 - side_w))
        region["clip"] = {"x": x, "y": max(0, middle_y - side_h / 2), "width": min(side_w, 1366), "height": min(side_h, 900), "scale": 1}
    return regions[:24]


async def collect(port: int, client: httpx.AsyncClient, url: str) -> str:
    """Collect one page and return a one-word outcome."""
    name = "".join(c if c.isalnum() else "_" for c in url.split("//", 1)[1])[:90].strip("_")
    folder = OUT_DIR / name
    if (folder / "page.json").exists():
        return "kept"
    if not await allowed(client, url):
        return "robots"
    target = (await client.put(f"http://127.0.0.1:{port}/json/new?about:blank")).json()
    try:
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as socket:
            tab = Tab(socket)
            await tab.call("Emulation.setDeviceMetricsOverride", width=1366, height=768, deviceScaleFactor=1, mobile=False)
            await tab.call("Page.navigate", url=url)
            await asyncio.sleep(6)
            # Scrolling loads the lazy parts of the page.
            await tab.evaluate("(async()=>{for(let y=0;y<9000;y+=700){scrollTo(0,y);await new Promise(r=>setTimeout(r,120))}scrollTo(0,0)})()")
            await asyncio.sleep(3)
            page = await tab.evaluate(PAGE_SCRIPT)
            if not page or len(page["text"]) < 500:
                return "blocked"
            folder.mkdir(parents=True, exist_ok=True)
            shots = [{"kind": "page", "items": [], "clip": {"x": 0, "y": 0, "width": 1366, "height": 768, "scale": 1}}] + crop_regions(page)
            for number, shot in enumerate(shots):
                image = await tab.call("Page.captureScreenshot", format="png", clip=shot["clip"], captureBeyondViewport=True)
                shot["file"] = f"{number:02d}_{shot['kind']}.png"
                (folder / shot["file"]).write_bytes(base64.b64decode(image["data"]))
            record = {"url": url, "site": urlparse(url).netloc.removeprefix("www."), "title": page["title"], "text": page["text"], "shots": shots}
            (folder / "page.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
            return "ok"
    finally:
        await client.get(f"http://127.0.0.1:{port}/json/close/{target['id']}")


@asynccontextmanager
async def open_chrome():
    """Start Chrome with an empty profile, yield its DevTools port, then close it."""
    profile = Path(tempfile.mkdtemp(prefix="deceptiscan-chrome-"))
    chrome = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
                               "--no-first-run", "--disable-extensions", "--mute-audio", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if (profile / "DevToolsActivePort").exists():
                break
            await asyncio.sleep(0.1)
        yield int((profile / "DevToolsActivePort").read_text().split()[0])
    finally:
        chrome.terminate()
        chrome.wait(10)
        shutil.rmtree(profile, ignore_errors=True)


async def run(urls: list[str]) -> None:
    """Collect every page and print the outcome of each."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(TABS)
    async with open_chrome() as port, httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
        async def one(url: str) -> None:
            async with gate:
                try:
                    outcome = await asyncio.wait_for(collect(port, client, url), PAGE_SECONDS)
                except Exception as error:
                    outcome = f"failed ({type(error).__name__}: {str(error)[:80]})"
                print(f"{outcome:8} {url}", flush=True)
        await asyncio.gather(*(one(url) for url in urls))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="only collect the first N pages")
    parser.add_argument("--skip", type=int, default=0, help="leave out the first N pages")
    options = parser.parse_args()
    lines = [line.strip() for line in URL_FILE.read_text(encoding="utf-8").splitlines()]
    asyncio.run(run([line for line in lines if line and not line.startswith("#")][options.skip:options.limit]))
