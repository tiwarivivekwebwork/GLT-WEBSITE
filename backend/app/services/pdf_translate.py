"""Translate a PDF by replacing each text block with its translation, drawn in the same place, size and colour.
Images, backgrounds, lines and the page layout are kept."""
import html
from pathlib import Path

try:
    import pymupdf
except ImportError:  # older PyMuPDF
    import fitz as pymupdf  # type: ignore

from .quality import assess
from .translate import is_rtl, translate_segments


def _read_blocks(doc) -> list[dict]:
    blocks = []
    for pno, page in enumerate(doc):
        pw = page.rect.width
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            lines = [ln for ln in b["lines"] if "".join(s["text"] for s in ln["spans"]).strip()]
            if not lines:
                continue
            text = " ".join("".join(s["text"] for s in ln["spans"]).strip() for ln in lines)
            if not any(c.isalpha() for c in text):
                continue

            spans = [s for ln in lines for s in ln["spans"] if s["text"].strip()]
            main = max(spans, key=lambda s: len(s["text"]))
            font = main["font"].lower()
            x0, y0, x1, y1 = b["bbox"]

            align = "left"
            if len(lines) >= 2:
                lb = [ln["bbox"] for ln in lines]
                left = all(abs(r[0] - x0) < 2.5 for r in lb)
                right = all(abs(r[2] - x1) < 2.5 for r in lb)
                center = all(abs((r[0] + r[2]) / 2 - (x0 + x1) / 2) < 2.5 for r in lb)
                align = "left" if left else "center" if center else "right" if right else "left"
            else:
                if abs((x0 + x1) / 2 - pw / 2) < pw * 0.03 and x0 > pw * 0.12:
                    align = "center"
                elif x1 > pw * 0.85 and x0 > pw * 0.5:
                    align = "right"

            size = float(main["size"])
            line_height = 1.2
            if len(lines) >= 2:
                pitch = (lines[-1]["bbox"][1] - lines[0]["bbox"][1]) / (len(lines) - 1)
                line_height = min(max(pitch / size, 1.0), 1.7)

            blocks.append({
                "page": pno, "rect": pymupdf.Rect(b["bbox"]), "text": text, "size": size, "align": align,
                "color": "#%06x" % main["color"], "line_height": line_height,
                "bold": bool(main["flags"] & 16) or "bold" in font or "black" in font,
                "italic": bool(main["flags"] & 2) or "italic" in font or "oblique" in font,
                "family": "monospace" if main["flags"] & 8 else "serif" if main["flags"] & 4 else "sans-serif",
            })
    return blocks


def _html_for(block: dict, text: str, rtl: bool) -> tuple[str, str]:
    # MuPDF mirrors text-align inside right-to-left text, so passing the original alignment through yields the
    # mirrored result we want (left-aligned original -> right-aligned Arabic/Hebrew; centered stays centered).
    align = block["align"]
    css = (
        f"p {{ margin:0; padding:0; font-size:{block['size']:.1f}pt; color:{block['color']}; "
        f"font-family:{block['family']}; line-height:{block['line_height']:.2f}; text-align:{align}; "
        f"{'direction:rtl;' if rtl else ''} }}"
    )
    inner = html.escape(text)
    if block["bold"]:
        inner = f"<b>{inner}</b>"
    if block["italic"]:
        inner = f"<i>{inner}</i>"
    return f"<p>{inner}</p>", css


def translate_pdf(src: Path, dst: Path, target: str, source: str, progress=None) -> tuple[str, str, dict]:
    doc = pymupdf.open(str(src))
    blocks = _read_blocks(doc)
    if not blocks:
        raise ValueError("Couldn't find any readable text in that PDF (it may be a scanned image).")

    segments = [b["text"] for b in blocks]
    run = translate_segments(segments, target, source, progress)
    translated, detected = run.translations, run.detected
    rtl = is_rtl(target)

    for pno, page in enumerate(doc):
        mine = [(b, t) for b, t in zip(blocks, translated) if b["page"] == pno]
        if not mine:
            continue
        page_rects = [b["rect"] for b in blocks if b["page"] == pno]

        # Pages that are one big scan with an invisible text layer: paint white behind the new text
        page_area = page.rect.width * page.rect.height
        covered = sum(abs(pymupdf.Rect(i["bbox"])) for i in page.get_image_info()) / page_area > 0.7
        fill = (1, 1, 1) if covered else False

        for b, _ in mine:
            r = pymupdf.Rect(b["rect"])
            r.x0 += 0.5; r.y0 += 0.5; r.x1 -= 0.5; r.y1 -= 0.5
            page.add_redact_annot(r, fill=fill)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)

        margin_l = min(o.x0 for o in page_rects)
        margin_r = max(o.x1 for o in page_rects)

        for b, text in mine:
            rect = pymupdf.Rect(b["rect"])
            # Widen into free space beside the block (never into a neighbouring block on the same line)
            same_row = [o for o in page_rects if o != b["rect"] and o.y0 < rect.y1 and o.y1 > rect.y0]
            right_limit = min([o.x0 for o in same_row if o.x0 >= rect.x1 - 0.5] + [margin_r]) - 2
            left_limit = max([o.x1 for o in same_row if o.x1 <= rect.x0 + 0.5] + [margin_l]) + 2
            if b["align"] == "center":
                room = max(0.0, min(rect.x0 - left_limit, right_limit - rect.x1))
                rect.x0 -= room
                rect.x1 += room
            elif b["align"] == "right":
                rect.x0 = min(rect.x0, left_limit)
            else:
                rect.x1 = max(rect.x1, right_limit)
            # Translations are often longer: let the box grow downward into free space (never into the next block)
            below = [o.y0 for o in page_rects if o.y0 >= rect.y1 - 0.5 and o.x0 < rect.x1 and o.x1 > rect.x0 and o != b["rect"]]
            limit = (min(below) - 2) if below else (page.rect.height - 20)
            rect.y1 += max(0.0, min(limit - rect.y1, rect.height * 0.8))
            body, css = _html_for(b, text, rtl)
            page.insert_htmlbox(rect, body, css=css, scale_low=0.3)

    doc.save(str(dst), garbage=3, deflate=True)
    doc.close()
    return "\n\n".join(translated), detected, assess(segments, run, target)
