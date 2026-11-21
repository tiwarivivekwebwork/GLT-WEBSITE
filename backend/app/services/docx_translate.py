"""Translate a .docx IN PLACE: styles, tables, headers/footers, images, numbering and page setup stay untouched."""
import copy
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from .quality import assess
from .translate import is_rtl, translate_segments

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
# Where <w:bidi/> must sit inside <w:pPr> to stay schema-valid
AFTER_BIDI = [qn(f"w:{n}") for n in (
    "adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
    "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange"
).split()]


def _own_texts(p):
    """Text nodes belonging to this paragraph (not to a paragraph nested in a text box inside it)."""
    out = []
    for t in p.iter(qn("w:t")):
        anc = t.getparent()
        while anc is not None and anc.tag != qn("w:p"):
            anc = anc.getparent()
        if anc is p:
            out.append(t)
    return out


def _fmt_key(t) -> bytes:
    run = t.getparent()
    rpr = run.find(qn("w:rPr")) if run is not None else None
    if rpr is None:
        return b""
    clone = copy.deepcopy(rpr)
    for tag in ("w:lang", "w:noProof"):  # invisible differences shouldn't split formatting groups
        for el in clone.findall(qn(tag)):
            clone.remove(el)
    return etree.tostring(clone)


def _groups(nodes):
    groups, last = [], None
    for t in nodes:
        key = _fmt_key(t)
        if groups and key == last:
            groups[-1].append(t)
        else:
            groups.append([t])
        last = key
    return groups


def _set(nodes, text: str):
    nodes[0].text = text
    nodes[0].set(XML_SPACE, "preserve")
    for t in nodes[1:]:
        t.text = ""


def _set_bidi(p):
    ppr = p.find(qn("w:pPr"))
    if ppr is None:
        ppr = etree.SubElement(p, qn("w:pPr"))
        p.insert(0, ppr)
    if ppr.find(qn("w:bidi")) is not None:
        return
    bidi = etree.Element(qn("w:bidi"))
    for i, child in enumerate(ppr):
        if child.tag in AFTER_BIDI:
            ppr.insert(i, bidi)
            return
    ppr.append(bidi)


def translate_docx(src: Path, dst: Path, target: str, source: str, progress=None) -> tuple[str, str, dict]:
    doc = Document(str(src))

    roots = [doc.element.body]
    seen = {id(doc.element.body)}
    for section in doc.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer,
                     section.even_page_header, section.even_page_footer):
            if part.is_linked_to_previous:
                continue
            el = part._element
            if id(el) not in seen:
                seen.add(id(el))
                roots.append(el)

    raw_parts = []  # footnotes / endnotes are stored as plain XML blobs by python-docx
    for part in doc.part.package.iter_parts():
        if str(part.partname) in ("/word/footnotes.xml", "/word/endnotes.xml"):
            if hasattr(part, "_element"):
                roots.append(part._element)
            else:
                root = etree.fromstring(part.blob)
                raw_parts.append((part, root))
                roots.append(root)

    plans = []  # (paragraph, run-groups, segment text)
    for root in roots:
        for p in root.iter(qn("w:p")):
            nodes = [t for t in _own_texts(p) if t.text]
            if not nodes or not any(c.isalpha() for t in nodes for c in t.text):
                continue
            groups = _groups(nodes)
            if len(groups) > 1:  # keep bold/italic/etc. inside the sentence by tagging each formatting run
                seg = "".join(f"<{i}>{''.join(t.text for t in g)}</{i}>" for i, g in enumerate(groups))
            else:
                seg = "".join(t.text for t in nodes)
            plans.append((p, groups, seg))

    if not plans:
        raise ValueError("Couldn't find any readable text in that Word document.")

    segments = [seg for _, _, seg in plans]
    run = translate_segments(segments, target, source, progress)
    translated = run.translations

    rtl = is_rtl(target)
    preview = []
    tagged = fallbacks = 0
    for (p, groups, _), tr in zip(plans, translated):
        if len(groups) > 1:
            tagged += 1
            found = {int(i): txt for i, txt in re.findall(r"<(\d+)>(.*?)</\1>", tr, re.S)}
            if set(found) == set(range(len(groups))):
                for i, g in enumerate(groups):
                    _set(g, found[i])
                text = "".join(found[i] for i in range(len(groups)))
            else:  # model dropped a tag: keep all the text, in the first run's formatting
                fallbacks += 1
                text = re.sub(r"</?\d+>", "", tr)
                _set([t for g in groups for t in g], text)
        else:
            text = tr
            _set(groups[0], tr)
        if rtl:
            _set_bidi(p)
        preview.append(text)

    for part, root in raw_parts:
        part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    doc.save(str(dst))
    return "\n\n".join(preview), run.detected, assess(segments, run, target, (fallbacks, tagged))
