"""Apply Kelli's November 24, 2026 revision to the four-page intake.

Her Word form ("Intake Form- Word.docx") replaces the page-four line
"Would you like us to send a report? Yes___ No___" with
"Contact Address and Phone Number: ___", the family doctor's contact.
Everything else on her form already matches the template, including the
2026/2027 footer on every page.

Run after scripts/repair-intake-layout.py (which rebuilds from the
September source and would bring the old line back). Needs PyMuPDF (fitz).
It rewrites the template PDF and formLayout.ts together, removing the
send_report marks and adding the family_doctor_contact blank.
"""

from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re

import fitz
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "public/assets/forms/hcng-new-patient-form.pdf"
LAYOUT_PATH = ROOT / "src/app/new-patients/intake/formLayout.ts"
OLD = "Would you like us to send a report? Yes_______ No________"
NEW = "Contact Address and Phone Number: " + "_" * 74
MARKER = "export const LAYOUT: Record<string, Target> = "
NOTE = (
    " * Kelli's November 24, 2026 revision (family doctor contact line on page\n"
    " * four) is applied on top by scripts/revise-intake-2026-11-24.py.\n"
)


def norm(text):
    return re.sub(r"\s+", "", text)


def lines(text):
    return Counter(l.replace("\xa0", " ").strip() for l in text.splitlines() if l.strip())


def plain_spaces(buffer):
    """The subset maps U+0020 and U+00A0 to one glyph; keep only U+0020 so
    the inserted line extracts with ordinary spaces."""
    font = TTFont(BytesIO(buffer))
    for table in font["cmap"].tables:
        table.cmap.pop(0xA0, None)
    out = BytesIO()
    font.save(out)
    return out.getvalue()


def find_line(page, wanted):
    hits = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                text = "".join(c["c"] for c in span["chars"])
                if text.replace("\xa0", " ").strip() == wanted:
                    hits.append(span)
    return hits


doc = fitz.open(PDF_PATH)
assert doc.page_count == 4, "Expected the four-page template."
page = doc[3]
if find_line(page, NEW):
    raise SystemExit("Revision already applied; nothing to do.")
spans = find_line(page, OLD)
assert len(spans) == 1, f"Expected the old report line once, found {len(spans)}."
span = spans[0]
assert span["font"] == "Calibri-Bold" and round(span["size"], 1) == 9.0
before = [p.get_text() for p in doc]

font_xref = next(f[0] for f in page.get_fonts() if f[3].endswith("+Calibri-Bold"))
font_buffer = plain_spaces(doc.extract_font(font_xref)[3])
assert all(fitz.Font(fontbuffer=font_buffer).has_glyph(ord(c)) for c in set(NEW))

page.add_redact_annot(fitz.Rect(span["bbox"]), fill=False)
page.apply_redactions(
    images=fitz.PDF_REDACT_IMAGE_NONE,
    graphics=fitz.PDF_REDACT_LINE_ART_NONE,
    text=fitz.PDF_REDACT_TEXT_REMOVE,
)
page.insert_font(fontname="HCNGCalibriBold", fontbuffer=font_buffer)
page.insert_text(span["origin"], NEW, fontname="HCNGCalibriBold", fontsize=9, color=(0, 0, 0))

output = doc.tobytes(garbage=3, deflate=True)
check = fitz.open("pdf", output)
assert check.page_count == 4
after = [p.get_text() for p in check]
for i in range(3):
    assert norm(before[i]) == norm(after[i]), f"Page {i + 1} text changed."
expected = lines(before[3])
expected[OLD] -= 1
expected[NEW] += 1
assert lines(after[3]) == +expected, "Page four changed beyond the one line."
assert NEW in after[3], "The new line should extract with ordinary spaces."
for i, text in enumerate(after):
    assert "2026/2027" in text, f"Page {i + 1} lost its 2026/2027 footer."

new_spans = find_line(check[3], NEW)
assert len(new_spans) == 1
chars = [c for c in new_spans[0]["chars"] if c["c"] == "_"]
x = round(chars[0]["bbox"][0] + 2, 1)
spot = {
    "p": 4,
    "x": x,
    "y": round(792 - new_spans[0]["origin"][1] + 0.1, 2),
    "w": round(chars[-1]["bbox"][2] - x - 1, 1),
}

source = LAYOUT_PATH.read_text()
head, body = source.split(MARKER, 1)
layout = json.loads(body.rstrip().removesuffix(";"))
assert "send_report" in layout and "family_doctor" in layout
revised = {}
for key, value in layout.items():
    if key == "send_report":
        continue
    revised[key] = value
    if key == "family_doctor":
        revised["family_doctor_contact"] = spot
if NOTE not in head:
    head = head.replace(" * Regenerate the PDF", NOTE + " * Regenerate the PDF", 1)

PDF_PATH.write_bytes(output)
LAYOUT_PATH.write_text(head + MARKER + json.dumps(revised, indent=1) + ";\n")
print("Applied the Nov 24 revision; family_doctor_contact blank:", spot)
