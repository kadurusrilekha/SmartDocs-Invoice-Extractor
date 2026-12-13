"""Generate synthetic test invoices (PDFs and scanned/blurry PNG) for verification and testing."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "sample_invoices"


def _draw_pdf_invoice(
    filename: str,
    vendor_name: str,
    vendor_address: str,
    vendor_tax_id: str | None,
    invoice_number: str | None,
    invoice_date: str | None,
    due_date: str | None,
    po_number: str | None,
    currency: str,
    rows: list[tuple[str, str, str, str, str]],
    subtotal: str | None,
    total_tax: str | None,
    grand_total: str | None,
) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / filename
    c = canvas.Canvas(str(out_path), pagesize=A4)
    width, height = A4

    y = height - 25 * mm
    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(colors.HexColor("#102a43"))
    c.drawString(20 * mm, y, vendor_name)

    c.setFont("Helvetica-Bold", 18)
    c.drawRightString(width - 20 * mm, y, "INVOICE")

    y -= 6 * mm
    c.setFont("Helvetica", 10)
    c.setFillColor(colors.black)
    c.drawString(20 * mm, y, f"Address: {vendor_address}")
    y -= 5 * mm
    if vendor_tax_id:
        c.drawString(20 * mm, y, f"VAT Reg: {vendor_tax_id}")
        y -= 5 * mm

    y -= 6 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20 * mm, y, "Bill To: City Council Accounts Payable Department, Civic Centre, High Street")

    y -= 10 * mm
    c.setFont("Helvetica", 10)
    if invoice_number:
        c.drawString(20 * mm, y, f"Invoice Number: {invoice_number}")
        y -= 5 * mm
    if invoice_date:
        c.drawString(20 * mm, y, f"Invoice Date: {invoice_date}")
        y -= 5 * mm
    if due_date:
        c.drawString(20 * mm, y, f"Due Date: {due_date}")
        y -= 5 * mm
    if po_number:
        c.drawString(20 * mm, y, f"PO Number: {po_number}")
        y -= 5 * mm
    c.drawString(20 * mm, y, f"Currency: {currency}")

    y -= 10 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20 * mm, y, "Description")
    c.drawRightString(115 * mm, y, "Qty")
    c.drawRightString(140 * mm, y, "Unit Price")
    c.drawRightString(160 * mm, y, "Tax")
    c.drawRightString(190 * mm, y, "Line Total")
    y -= 2 * mm
    c.line(20 * mm, y, 190 * mm, y)
    y -= 6 * mm

    c.setFont("Helvetica", 10)
    for desc, qty, unit, tax, total in rows:
        c.drawString(20 * mm, y, desc)
        c.drawRightString(115 * mm, y, qty)
        c.drawRightString(140 * mm, y, unit)
        c.drawRightString(160 * mm, y, tax)
        c.drawRightString(190 * mm, y, total)
        y -= 6 * mm

    y -= 4 * mm
    c.line(120 * mm, y, 190 * mm, y)
    y -= 6 * mm

    if subtotal is not None:
        c.drawString(125 * mm, y, "Subtotal:")
        c.drawRightString(190 * mm, y, subtotal)
        y -= 6 * mm
    if total_tax is not None:
        c.drawString(125 * mm, y, "Total Tax:")
        c.drawRightString(190 * mm, y, total_tax)
        y -= 6 * mm
    if grand_total is not None:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(125 * mm, y, "Grand Total:")
        c.drawRightString(190 * mm, y, grand_total)

    c.showPage()
    c.save()
    return out_path


def _draw_scanned_blurry_png(filename: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / filename

    img = Image.new("RGB", (1400, 1800), color=(246, 245, 240))
    draw = ImageDraw.Draw(img)

    try:
        font_lg = ImageFont.truetype("arial.ttf", 34)
        font_md = ImageFont.truetype("arial.ttf", 24)
    except OSError:
        font_lg = ImageFont.load_default()
        font_md = ImageFont.load_default()

    lines = [
        ("Vendor: Oakwood Grounds Maintenance Ltd", font_lg),
        ("Address: 14 Meadow Lane, Reading, RG1 4AB", font_md),
        ("VAT Reg: GB987654321", font_md),
        ("", font_md),
        ("INVOICE", font_lg),
        ("Invoice Number: INV-2026-2044", font_md),
        ("Invoice Date: 2026-11-12", font_md),
        ("Due Date: 2026-12-12", font_md),
        ("PO Number: PO-CC-4492", font_md),
        ("Currency: GBP", font_md),
        ("", font_md),
        ("Parks Grass Cutting Contract   4   120.00   20%   480.00", font_md),
        ("Hedge Trimming Civic Park      2   100.00   20%   200.00", font_md),
        ("", font_md),
        ("Subtotal: 680.00", font_md),
        ("Total Tax: 136.00", font_md),
        ("Grand Total: 816.00", font_lg),
    ]

    y = 90
    for text, fnt in lines:
        if text:
            draw.text((90, y), text, fill=(35, 35, 40), font=fnt)
        y += 58

    # Simulate scanner blur and slight rotation
    rotated = img.rotate(0.6, resample=Image.Resampling.BICUBIC, fillcolor=(244, 243, 238))
    blurred = rotated.filter(ImageFilter.GaussianBlur(radius=0.8))
    blurred.save(out_path, format="PNG")
    return out_path


def generate_all() -> list[Path]:
    created = [
        _draw_pdf_invoice(
            filename="01_normal_invoice.pdf",
            vendor_name="Thames Valley Civil Works Ltd",
            vendor_address="42 Station Road, Oxford, OX1 2JD",
            vendor_tax_id="GB123456789",
            invoice_number="INV-2026-1001",
            invoice_date="2026-11-05",
            due_date="2026-12-05",
            po_number="PO-CC-4410",
            currency="GBP",
            rows=[
                ("Road Resurfacing Asphalt", "2", "450.00", "20%", "900.00"),
                ("Traffic Cone Hire", "10", "35.00", "20%", "350.00"),
            ],
            subtotal="1250.00",
            total_tax="250.00",
            grand_total="1500.00",
        ),
        _draw_scanned_blurry_png("02_scanned_blurry_invoice.png"),
        _draw_pdf_invoice(
            filename="03_missing_fields_invoice.pdf",
            vendor_name="Midland Street Lighting Co",
            vendor_address="8 Industrial Way, Birmingham, B4 7ET",
            vendor_tax_id=None,
            invoice_number=None,
            invoice_date="2026-11-18",
            due_date=None,
            po_number=None,
            currency="GBP",
            rows=[
                ("LED Streetlight Replacement", "3", "140.00", "0%", "420.00"),
            ],
            subtotal=None,
            total_tax=None,
            grand_total="420.00",
        ),
        _draw_pdf_invoice(
            filename="04_incorrect_totals_invoice.pdf",
            vendor_name="Severn Waste Logistics Ltd",
            vendor_address="19 Harbourside, Bristol, BS1 5TY",
            vendor_tax_id="GB555444333",
            invoice_number="INV-2026-3099",
            invoice_date="2026-11-20",
            due_date="2026-12-20",
            po_number="PO-CC-4518",
            currency="GBP",
            rows=[
                ("Commercial Skip Collection", "3", "150.00", "20%", "490.00"),
            ],
            subtotal="490.00",
            total_tax="98.00",
            grand_total="610.00",
        ),
        _draw_pdf_invoice(
            filename="05_duplicate_invoice.pdf",
            vendor_name="Thames Valley Civil Works Limited",
            vendor_address="42 Station Road, Oxford, OX1 2JD",
            vendor_tax_id="GB123456789",
            invoice_number="INV-2026-1001",
            invoice_date="2026-11-05",
            due_date="2026-12-05",
            po_number="PO-CC-4410",
            currency="GBP",
            rows=[
                ("Road Resurfacing Asphalt", "2", "450.00", "20%", "900.00"),
                ("Traffic Cone Hire", "10", "35.00", "20%", "350.00"),
            ],
            subtotal="1250.00",
            total_tax="250.00",
            grand_total="1500.00",
        ),
        _draw_pdf_invoice(
            filename="06_possible_duplicate_missing_invno.pdf",
            vendor_name="Thames Valley Civil Works Ltd",
            vendor_address="42 Station Road, Oxford, OX1 2JD",
            vendor_tax_id="GB123456789",
            invoice_number=None,
            invoice_date="2026-11-05",
            due_date="2026-12-05",
            po_number="PO-CC-4410",
            currency="GBP",
            rows=[
                ("Road Resurfacing Asphalt", "2", "450.00", "20%", "900.00"),
                ("Traffic Cone Hire", "10", "35.00", "20%", "350.00"),
            ],
            subtotal="1250.00",
            total_tax="250.00",
            grand_total="1500.00",
        ),
    ]
    return created


if __name__ == "__main__":
    paths = generate_all()
    for p in paths:
        print(f"Generated: {p}")
