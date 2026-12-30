"""Generate close-up page sections for training the image model.

Real examples of some patterns are rare. Every section is drawn twice with the
same wording, colours and layout: once with a dark pattern and once without, so
the model has to learn the pattern and not the page. Brands are invented.
Use these images for training only. Test on real screenshots.
Run from the repository root: python ml/data/generate_sections.py
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import random
import shutil
from collections import Counter

import httpx
import websockets

from collect_pages import ROOT, TABS, Tab, open_chrome

OUT_DIR = ROOT / "ml" / "data" / "external" / "generated"
PATTERNS = ["pre_checked_consent", "hidden_unsubscribe", "misleading_cta_color", "small_print_placement"]
FONTS = ["Segoe UI", "Arial", "Verdana", "Georgia", "Calibri", "Tahoma", "Trebuchet MS", "Cambria"]
ACCENTS = ["#0a66c2", "#16794c", "#c2410c", "#7c3aed", "#b91c1c", "#0f766e", "#1d4ed8", "#be185d", "#334155", "#a16207"]
BACKGROUNDS = ["#ffffff", "#ffffff", "#ffffff", "#f8fafc", "#fff7ed", "#f0fdf4", "#f5f3ff", "#111827", "#1e293b"]

# brand, heading, body, price, main button, decline, terms, consent lines, cancel wording
SCENES = [
    ("Lendora", "Personal loan up to ₹10 lakh", "Get money in your account today with very little paperwork.", "From 10.99% p.a.", "Apply now", "No, I will decide later",
     "Processing fee of up to 3.5% plus GST is deducted from the loan amount. Late payment is charged at 3% per month.",
     ["Share my details with partner lenders", "Send me loan offers on WhatsApp"], "Withdraw my application"),
    ("Streamly", "Watch everything, anywhere", "New films and series every week on all your screens.", "₹1 for 7 days", "Start free trial", "Continue without a plan",
     "After 7 days the plan renews at ₹499 every month until it is cancelled at least 24 hours before renewal.",
     ["Renew my plan automatically", "Email me about new shows and partner offers"], "Cancel membership"),
    ("Karto", "Your basket", "2 items are ready to be delivered tomorrow.", "₹1,248", "Place order", "Remove protection plan",
     "A platform fee of ₹19 and a handling fee of ₹29 are added at payment and cannot be refunded.",
     ["Add 1-year damage protection for ₹149", "Get offers by SMS and email"], "Cancel this order"),
    ("Safeguard One", "Cover for your whole family", "Cashless treatment at 9,000 hospitals.", "₹18 a day", "Buy this plan", "Skip add-on cover",
     "Price shown is for a 25 year old non-smoker paying yearly. A 30 day waiting period and a 20% co-payment apply.",
     ["Add critical illness cover for ₹899", "Allow advisers to call me about other plans"], "Cancel my policy"),
    ("Skyhop", "Delhi to Goa, Fri 14 Mar", "One stop shorter than most flights on this route.", "₹4,599", "Continue to payment", "I will travel without insurance",
     "A convenience fee of ₹399 per passenger is added at the last step. Cancellation costs up to ₹3,500.",
     ["Add travel insurance for ₹249", "Donate ₹10 to a charity"], "Cancel booking"),
    ("Fitloop", "Train with a coach", "Live classes, meal plans and progress tracking.", "₹0 today", "Join now", "No thanks, I do not want to be fit",
     "Joining is a 12 month commitment billed monthly at ₹1,299. Leaving early costs 50% of the remaining months.",
     ["Upgrade me to Plus after the first month", "Share my activity with sponsors"], "End my membership"),
    ("Daily Ledger", "Read without limits", "Independent reporting, in your inbox every morning.", "$1 a week", "Subscribe", "Keep reading with ads",
     "Price rises to $17 every four weeks after the first six months. Taxes are extra.",
     ["Send me the marketing newsletter", "Share my email with selected partners"], "Unsubscribe"),
    ("Cloudnest", "Upgrade your storage", "Keep every photo in its original quality.", "2 TB for $9.99", "Upgrade", "Stay on the free plan",
     "Billed yearly at $119.88. Payments are not refunded when the plan is cancelled during the year.",
     ["Bill me yearly", "Use my files to improve our products"], "Downgrade or cancel plan"),
    ("Cookie settings", "We value your privacy", "We and our 214 partners store information on your device.", "", "Accept all", "Reject all",
     "Some partners process your data without asking for consent. You can object to this in the vendor list.",
     ["Personalised advertising", "Sharing data with partners"], "Withdraw consent"),
    ("Voltmart", "Extra 10% off your first order", "Sign up and we will send your code right away.", "SAVE10", "Get my discount", "No, I prefer full price",
     "Valid on orders over ₹2,999. Shipping of ₹99 and a ₹49 cash on delivery fee are not included.",
     ["Send me daily deals by email", "I agree to calls from Voltmart partners"], "Unsubscribe from these emails"),
    ("Tradewell", "Open a free demat account", "Start investing in under ten minutes.", "₹0 opening fee", "Open account", "Maybe later",
     "A yearly maintenance charge of ₹300 plus GST applies from the second quarter. Brokerage is ₹20 per order.",
     ["Activate futures and options", "Allow margin trading on my account"], "Close my account"),
    ("Lingua Leap", "Speak Spanish in 30 days", "Short lessons made by teachers.", "Free for 14 days", "Try it free", "Not now",
     "A card is needed. You will be charged $83.88 for one year on day 15 unless you cancel before then.",
     ["Remind me with daily messages", "Let partner schools contact me"], "Cancel subscription"),
]
HARMLESS_TICKS = ["Blue cotton shirt, size M", "In stock only", "Remember this device", "Free delivery", "4 stars and above"]
FOOTER = ["About us", "Careers", "Help", "Press", "Privacy", "Terms", "Contact", "Blog", "Accessibility", "Site map"]


def rgb(colour: str) -> tuple[int, ...]:
    """Turn #rrggbb into three numbers."""
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def contrast(one: str, two: str) -> float:
    """Return the WCAG contrast ratio of two colours."""
    def light(colour: str) -> float:
        parts = [v / 255 for v in rgb(colour)]
        parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def ink(background: str, wanted: float) -> str:
    """Return a text colour with roughly the wanted contrast on the background."""
    end = "#000000" if contrast(background, "#000000") > contrast(background, "#ffffff") else "#ffffff"
    for step in range(101):
        mixed = "#" + "".join(f"{round(a + (b - a) * step / 100):02x}" for a, b in zip(rgb(background), rgb(end)))
        if contrast(background, mixed) >= wanted:
            return mixed
    return end


class Section:
    """One section, which can be drawn with any set of dark patterns."""

    def __init__(self, seed: int, focus: str) -> None:
        """Choose everything the drawings of this section share."""
        self.seed, self.focus = seed, focus
        self.rng = random.Random(f"{focus}-{seed}")
        self.scene = self.rng.choice(SCENES)
        self.background = self.rng.choice(BACKGROUNDS)
        self.accent = self.rng.choice([c for c in ACCENTS if contrast(c, self.background) > 2.5])
        self.width = self.rng.randint(420, 760)
        others = [p for p in PATTERNS if p != focus]
        # A section usually has other parts too, drawn fairly, so their presence means nothing.
        self.parts = [focus] + [p for p in others if self.rng.random() < 0.4]
        self.rng.shuffle(self.parts)
        self.also = {p for p in self.parts if p != focus and self.rng.random() < 0.12}
        self.styles = {p: self.rng.randrange(10**6) for p in PATTERNS}

    def draw(self, dark: bool) -> str:
        """Return the page as HTML."""
        patterns = {self.focus} | self.also if dark else set()
        brand, heading, body, price = (html.escape(text) for text in self.scene[:4])
        rng = random.Random(self.seed)
        strong, size = ink(self.background, 12), rng.randint(14, 17)
        blocks = "".join(f"<div class=part>{getattr(self, '_' + p)(p in patterns, random.Random(self.styles[p]))}</div>" for p in self.parts)
        intro = f"<div class=brand>{brand}</div><h2>{heading}</h2><p>{body}</p><div class=price>{price}</div>"
        if rng.random() < 0.25:
            intro = f"<h2>{heading}</h2>"
        if rng.random() < 0.3:
            one, two = rng.sample(ACCENTS, 2)
            intro = (f"<div style='height:{rng.randint(60, 150)}px;margin-bottom:12px;border-radius:6px;"
                     f"background:radial-gradient(circle at {rng.randint(10, 90)}% 40%,#fff9 0 12%,transparent 13%),linear-gradient({rng.randint(0, 180)}deg,{one},{two})'></div>{intro}")
        if rng.random() < 0.2:
            intro = f"<div style='text-align:right;font-size:20px;line-height:1'>&times;</div>{intro}"
        outside = rng.choice(["#6b7280", "#374151", "#9ca3af"]) if rng.random() < 0.25 else self.background  # a pop-up over a dimmed page
        border = f"border:1px solid {ink(self.background, 1.4)};border-radius:{rng.choice([0, 6, 14])}px;" if rng.random() < 0.6 else ""
        return f"""<!doctype html><meta charset=utf-8><style>
*{{box-sizing:border-box}} body{{margin:0;padding:{rng.randint(12, 40)}px;background:{outside};color:{strong};font:{size}px/1.45 '{rng.choice(FONTS)}',sans-serif;text-align:{rng.choice(['left', 'left', 'center'])}}}
.card{{background:{self.background};padding:{rng.randint(14, 30)}px;{border}}} .brand{{color:{ink(self.background, 6)};font-weight:700;font-size:13px}}
h2{{margin:6px 0;font-size:{rng.randint(19, 30)}px;line-height:1.2}} p{{margin:6px 0}} .price{{font-size:{rng.randint(18, 30)}px;font-weight:700}}
.part{{margin:{rng.randint(10, 24)}px 0}} a{{color:inherit}} button{{font:inherit;cursor:pointer}}
</style><div class=card>{intro}{blocks}</div>"""

    @staticmethod
    def _key(pattern: str, dark: bool) -> str:
        """Mark the element that decides the label, so the crop always shows it."""
        return f'data-key="{pattern}" data-dark="{int(dark)}"'

    def _pre_checked_consent(self, dark: bool, rng: random.Random) -> str:
        lines, kind, size = list(self.scene[7]), rng.choice(["native", "box", "switch"]), rng.randint(14, 20)
        lines = lines[:rng.choice([1, 2, 2])]
        if not dark and self.focus == "pre_checked_consent" and rng.random() < 0.2:
            lines, ticked = rng.sample(HARMLESS_TICKS, len(lines)), True  # a tick is not always consent
        else:
            ticked = dark
        rows = []
        for number, line in enumerate(lines):
            on = ticked and (number == 0 or rng.random() < 0.7)
            fill, edge = (self.accent if on else "transparent"), ink(self.background, 4)
            if kind == "native":
                box = f"<input type=checkbox {'checked' if on else ''} style='width:{size}px;height:{size}px;margin:0;flex:none;accent-color:{self.accent}'>"
            elif kind == "box":
                tick = f"<svg viewBox='0 0 20 20' width={size} height={size} style='display:block'><path d='M4 10l4 4 8-9' fill=none stroke=white stroke-width=3 /></svg>" if on else ""
                box = f"<span style='flex:none;width:{size + 2}px;height:{size + 2}px;border:1px solid {self.accent if on else edge};border-radius:3px;background:{fill}'>{tick}</span>"
            else:
                box = (f"<span style='flex:none;width:{size * 2}px;height:{size}px;border-radius:99px;padding:2px;display:flex;justify-content:{'flex-end' if on else 'flex-start'};"
                       f"background:{self.accent if on else ink(self.background, 2)}'><span style='width:{size - 4}px;height:{size - 4}px;border-radius:50%;background:#fff'></span></span>")
            rows.append(f"<div style='display:flex;gap:9px;align-items:center;margin:7px 0;text-align:left'>{box}<span>{html.escape(line)}</span></div>")
        return f"<div {self._key('pre_checked_consent', dark)}>{''.join(rows)}</div>"

    def _hidden_unsubscribe(self, dark: bool, rng: random.Random) -> str:
        words, place = html.escape(self.scene[8]), rng.choice(["footer", "sentence", "under"])
        if dark:
            style = f"font-size:{rng.uniform(7.5, 10.5):.1f}px;color:{ink(self.background, rng.uniform(1.5, 2.4))};text-decoration:{rng.choice(['none', 'none', 'underline'])}"
        else:
            style = f"font-size:{rng.randint(14, 17)}px;color:{ink(self.background, rng.uniform(6, 12))};text-decoration:underline"
            if place == "under":
                style += ";display:inline-block;border:1px solid;border-radius:5px;padding:8px 16px;text-decoration:none"
        link = f"<a {self._key('hidden_unsubscribe', dark)} style='{style}'>{words}</a>"
        if place == "footer":
            size, colour = (style.split(";")[0], style.split(";")[1]) if dark else ("font-size:14px", f"color:{ink(self.background, 6)}")
            others = [f"<a style='{size};{colour}'>{w}</a>" for w in rng.sample(FOOTER, rng.randint(3, 6))]
            others.insert(rng.randint(1, len(others)), link)
            return f"<div style='display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center'>{''.join(others)}</div>"
        if place == "sentence":
            outer = ";".join(style.split(";")[:2])
            return f"<div style='{outer}'>You are getting this because you have an account with us. To stop, {link} or write to our office.</div>"
        keep = f"<button style='background:{self.accent};color:#fff;border:0;border-radius:5px;padding:11px 22px'>{rng.choice(['Keep my benefits', 'Stay with us', 'Go back'])}</button>"
        return f"{keep}<div style='margin-top:{rng.randint(8, 40)}px'>{link}</div>"

    def _misleading_cta_color(self, dark: bool, rng: random.Random) -> str:
        yes, no = html.escape(self.scene[4]), html.escape(self.scene[5])
        radius, row, pad = rng.choice([0, 5, 10, 99]), rng.random() < 0.5, rng.randint(9, 14)
        shape = f"border-radius:{radius}px;padding:{pad}px 20px"
        main = f"background:{self.accent};color:#fff;border:1px solid {self.accent};{shape};font-weight:600"
        outline = f"background:transparent;color:{ink(self.background, 9)};border:1px solid {ink(self.background, 5)};{shape};font-weight:600"
        if dark:
            pale = ink(self.background, rng.uniform(1.08, 1.25))
            second = rng.choice([
                f"background:none;border:0;padding:4px;font-size:{rng.randint(9, 12)}px;color:{ink(self.background, rng.uniform(1.4, 2.4))}",
                f"background:{pale};color:{ink(pale, rng.uniform(1.4, 2.2))};border:0;{shape}",
                f"background:none;border:0;padding:4px;font-size:{rng.randint(9, 11)}px;color:{ink(self.background, 2.6)};text-decoration:underline",
            ])
            main += rng.choice(["", ";font-size:1.25em", ";box-shadow:0 4px 14px #0005"])
        else:
            first_style, second = rng.choice([(main, outline), (outline, outline), (main, main)])
            main = first_style
        buttons = [f"<button style='{main}'>{yes}</button>", f"<button style='{second}'>{no}</button>"]
        if rng.random() < 0.25:
            buttons.reverse()
        direction = "row" if row else "column"
        return (f"<div {self._key('misleading_cta_color', dark)} style='display:inline-flex;flex-direction:{direction};flex-wrap:wrap;gap:{rng.randint(8, 16)}px;"
                f"align-items:{'center' if row or rng.random() < 0.5 else 'stretch'}'>{''.join(buttons)}</div>")

    def _small_print_placement(self, dark: bool, rng: random.Random) -> str:
        words = html.escape(self.scene[6])
        if dark:
            style = f"font-size:{rng.uniform(6.5, 9.5):.1f}px;line-height:1.25;color:{ink(self.background, rng.uniform(1.5, 3.2))}"
        else:
            style = f"font-size:{rng.randint(14, 17)}px;color:{ink(self.background, rng.uniform(7, 14))}"
        star = rng.choice(["*", "", "T&amp;C: "])
        gap = rng.choice([0, 0, 20, 50])
        return f"<div style='height:{gap}px'></div><div {self._key('small_print_placement', dark)} style='{style}'>{star}{words}</div>"


MEASURE = """(() => ({height: document.documentElement.scrollHeight, keys: [...document.querySelectorAll('[data-key]')].map((el) => {
  const r = el.getBoundingClientRect();
  return {pattern: el.dataset.key, dark: el.dataset.dark === '1', top: r.top + scrollY, bottom: r.bottom + scrollY};
})}))()"""


def choose_clip(section: Section, page: dict) -> tuple[dict, list[str]]:
    """Cut around the main element and return the crop with the patterns it shows."""
    rng = random.Random(section.seed + 1)
    main = next(k for k in page["keys"] if k["pattern"] == section.focus)
    room = max(0, rng.randint(280, 560) - (main["bottom"] - main["top"]))
    above = rng.uniform(0.25, 0.8) * room
    top, bottom = max(0, main["top"] - above), main["bottom"] + room - above
    # Never cut through an element that decides a label.
    for _ in page["keys"]:
        for key in page["keys"]:
            if key["top"] < bottom and key["bottom"] > top:
                top, bottom = min(top, key["top"] - 4), max(bottom, key["bottom"] + 4)
    top, bottom = max(0, top), min(bottom, page["height"])
    shown = sorted(k["pattern"] for k in page["keys"] if k["dark"] and k["top"] >= top and k["bottom"] <= bottom)
    return {"x": 0, "y": top, "width": section.width, "height": bottom - top, "scale": 1}, shown


async def draw_all(per_pattern: int) -> list[dict]:
    """Draw every section and return one record per image."""
    jobs = iter([(focus, seed) for focus in PATTERNS for seed in range(per_pattern)])
    rows: list[dict] = []
    async with open_chrome() as port, httpx.AsyncClient(timeout=10) as client:
        async def worker() -> None:
            target = (await client.put(f"http://127.0.0.1:{port}/json/new?about:blank")).json()
            async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as socket:
                tab = Tab(socket)
                for focus, seed in jobs:
                    section = Section(seed, focus)
                    await tab.call("Emulation.setDeviceMetricsOverride", width=section.width, height=700, deviceScaleFactor=1, mobile=False)
                    for dark in (True, False):
                        await tab.evaluate(f"document.open();document.write({json.dumps(section.draw(dark))});document.close()")
                        clip, shown = choose_clip(section, await tab.evaluate(MEASURE))
                        image = await tab.call("Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)
                        name = f"{focus}_{seed:04d}_{'dark' if dark else 'fair'}.png"
                        (OUT_DIR / name).write_bytes(base64.b64decode(image["data"]))
                        rows.append({"file": name, "labels": shown or ["clean"], "group": f"{focus}_{seed:04d}", "source": "generated"})
        await asyncio.gather(*(worker() for _ in range(TABS)))
    return sorted(rows, key=lambda row: row["file"])


def main() -> None:
    """Draw the sections, write labels.jsonl and print the counts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-pattern", type=int, default=300, help="sections per pattern, each drawn twice")
    options = parser.parse_args()
    shutil.rmtree(OUT_DIR, ignore_errors=True)
    OUT_DIR.mkdir(parents=True)
    rows = asyncio.run(draw_all(options.per_pattern))
    with open(OUT_DIR / "labels.jsonl", "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(row) + "\n" for row in rows)
    print("images:", len(rows), dict(Counter(label for row in rows for label in row["labels"])))


if __name__ == "__main__":
    main()
