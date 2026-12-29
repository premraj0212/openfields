"""Make synthetic invoices with known answers. All companies and people are invented."""

from __future__ import annotations

import argparse
import io
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfgen import canvas

SELLERS = [
    "Northwind Paper Co.",
    "Blue Harbour Logistics Ltd",
    "Fernhill Dairy Inc.",
    "Atelier Morel SARL",
    "Kestrel IT Services",
    "Osterberg Werkzeuge GmbH",
    "Sunrise Catering LLC",
    "Tidal Print Works",
]
BUYERS = [
    "Maple Street Clinic",
    "Hollis & Reed LLP",
    "Greenfield School Board",
    "Orchard Hotels",
    "Pinecrest Builders",
    "Lumen Studio",
]
GOODS = [
    "A4 copy paper 80gsm",
    "Toner cartridge black",
    "Pallet delivery, zone 2",
    "Whole milk 4L",
    "Network cable 5m",
    "On-site support (hours)",
    "Torque wrench 1/2in",
    "Lunch platter, large",
    "Business cards, 500 pcs",
    "Cold storage, weekly",
    "Steel bolts M8 box",
    "Poster print A1",
]
STREETS = ["14 Quay Road", "220 Birch Avenue", "7 Mill Lane", "1801 Station Street"]
CURRENCIES = {"USD": "$", "CAD": "$", "EUR": "€", "GBP": "£"}
DATE_FORMATS = ["%Y-%m-%d", "%d %B %Y", "%b %d, %Y", "%d.%m.%Y"]


def make(rng: random.Random, layout: int) -> tuple[dict, bytes]:
    currency = rng.choice(list(CURRENCIES))
    european = currency == "EUR"
    fmt = DATE_FORMATS[3] if european else rng.choice(DATE_FORMATS[:3])

    def money(v: float, sign: bool = False) -> str:
        s = f"{v:,.2f}"
        if european:
            s = s.translate(str.maketrans(",.", ".,"))
        return CURRENCIES[currency] + s if sign else s

    items = []
    for name in rng.sample(GOODS, rng.randint(1, 7)):
        qty, unit = rng.randint(1, 24), round(rng.uniform(2, 480), 2)
        items.append(
            {
                "description": name,
                "quantity": qty,
                "unit_price": unit,
                "amount": round(qty * unit, 2),
            }
        )
    subtotal = round(sum(i["amount"] for i in items), 2)
    rate = rng.choice([5, 13, 15, 20])
    tax = round(subtotal * rate / 100, 2)
    issued = date(2026, 1, 1) + timedelta(days=rng.randrange(340))
    due = issued + timedelta(days=rng.choice([14, 30, 45])) if rng.random() < 0.8 else None
    seller, buyer = rng.choice(SELLERS), rng.choice(BUYERS)
    number = rng.choice(["INV-{}", "{}", "2026/{}", "F{}"]).format(rng.randint(1000, 99999))
    truth = {
        "vendor": seller,
        "customer": buyer,
        "invoice_number": number,
        "invoice_date": issued.isoformat(),
        "due_date": due.isoformat() if due else None,
        "currency": currency,
        "subtotal": subtotal,
        "tax": tax,
        "total": round(subtotal + tax, 2),
        "line_items": items,
    }

    buf = io.BytesIO()
    width, height = A4 if european else letter
    c = canvas.Canvas(buf, pagesize=(width, height), invariant=1)

    def put(x, y, s, size=10, bold=False, right=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        (c.drawRightString if right else c.drawString)(x, height - y, s)

    order = f"PO-{rng.randint(100, 999)}"
    if layout == 0:  # classic: seller left, details right
        put(50, 60, seller, 16, True)
        put(50, 76, rng.choice(STREETS), 9)
        put(width - 50, 60, "INVOICE", 18, True, True)
        meta = [("Invoice no.", number), ("Date", issued.strftime(fmt)), ("Order ref", order)]
        if due:
            meta.append(("Due date", due.strftime(fmt)))
        for i, (k, v) in enumerate(meta):
            put(width - 200, 90 + i * 15, k, 9)
            put(width - 50, 90 + i * 15, v, 9, right=True)
        put(50, 130, "Bill to", 9, True)
        put(50, 144, buyer)
        put(50, 158, rng.choice(STREETS), 9)
        y = 200
    elif layout == 1:  # buyer first, seller only in the footer
        put(50, 60, "Invoice " + number, 20, True)
        put(50, 90, "Customer: " + buyer)
        put(50, 106, "Issued " + issued.strftime(fmt))
        if due:
            put(50, 122, "Payable by " + due.strftime(fmt))
        put(
            50,
            height - 40,
            f"{seller}  |  {rng.choice(STREETS)}  |  Thank you for your business",
            8,
        )
        y = 170
    else:  # boxed two columns, order number close to the invoice number
        c.rect(45, height - 150, width - 90, 105)
        put(55, 62, "FROM", 7)
        put(55, 76, seller, 11, True)
        put(55, 105, "TO", 7)
        put(55, 119, buyer, 11, True)
        put(330, 62, "ORDER NUMBER", 7)
        put(330, 76, order)
        put(450, 62, "INVOICE NUMBER", 7)
        put(450, 76, number)
        put(330, 105, "INVOICE DATE", 7)
        put(330, 119, issued.strftime(fmt))
        if due:
            put(450, 105, "DUE", 7)
            put(450, 119, due.strftime(fmt))
        y = 185
    cols = (width - 210, width - 130, width - 50)
    put(50, y, "Description", 9, True)
    for x, h in zip(cols, ("Qty", "Unit price", "Amount"), strict=True):
        put(x, y, h, 9, True, True)
    c.line(50, height - y - 5, width - 50, height - y - 5)
    for i in items:
        y += 20
        put(50, y, i["description"])
        for x, v in zip(
            cols, (str(i["quantity"]), money(i["unit_price"]), money(i["amount"])), strict=True
        ):
            put(x, y, v, right=True)
    y += 35
    for label, v, bold in (
        ("Subtotal", subtotal, False),
        (f"{'VAT' if european else 'Tax'} {rate}%", tax, False),
        (f"Total {currency}", truth["total"], True),
    ):
        put(width - 210, y, label, 10, bold)
        put(width - 50, y, money(v, True), 10, bold, True)
        y += 17
    c.save()
    return truth, buf.getvalue()


def scan(pdf: bytes, rng: random.Random) -> bytes:
    """Photocopier look: slight tilt, blur and noise."""
    im = pdfium.PdfDocument(pdf)[0].render(scale=150 / 72).to_pil().convert("L")
    im = im.rotate(rng.uniform(-1.2, 1.2), fillcolor=255, resample=Image.BICUBIC)
    im = im.filter(ImageFilter.GaussianBlur(0.7))
    im = Image.blend(im, Image.effect_noise(im.size, 60), 0.12)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=60)
    return out.getvalue()


def generate(folder: Path, count: int, seed: int = 7) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    for n in range(count):
        truth, data = make(rng, n % 3)
        scanned = n % 2 == 1
        path = folder / f"invoice-{n:02d}.{'jpg' if scanned else 'pdf'}"
        path.write_bytes(scan(data, rng) if scanned else data)
        path.with_suffix(".json").write_text(json.dumps(truth, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args()
    generate(a.folder, a.count, a.seed)
