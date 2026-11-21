"""Shrink very large PDFs before translation. Scanned or image-heavy PDFs can be hundreds of MB, almost all of it high-resolution
pictures; the AI only needs the text and the layout. Pictures above ~170 dpi are resampled to ~130 dpi (JPEG quality 60) and the PDF
structure is cleaned and re-compressed. The customer's original upload is never modified — the smaller copy is only used for the
translation and deleted afterwards. If shrinking would save less than 5 %, the original is used as it is."""
import logging
from pathlib import Path

log = logging.getLogger("glt.pdf")
DPI_THRESHOLD, DPI_TARGET, JPEG_QUALITY = 170, 130, 60
MIN_SAVING = 0.05


def compress_pdf(src: Path, dst: Path) -> dict:
    """Write a smaller copy of `src` to `dst`. Returns {used, original_bytes, compressed_bytes, saved_percent}."""
    import pymupdf

    before = src.stat().st_size
    with pymupdf.open(str(src)) as doc:
        if doc.needs_pass:
            raise ValueError("This PDF is password-protected. Please remove the password and upload it again.")
        try:
            doc.rewrite_images(dpi_threshold=DPI_THRESHOLD, dpi_target=DPI_TARGET, quality=JPEG_QUALITY)
        except Exception:  # noqa: BLE001 - some images can't be resampled; the structural clean-up below still helps
            log.warning("Could not resample the images of %s", src.name, exc_info=True)
        doc.save(str(dst), garbage=4, deflate=True, clean=True, use_objstms=1)
    after = dst.stat().st_size
    if after > before * (1 - MIN_SAVING):
        dst.unlink(missing_ok=True)
        return {"used": False, "original_bytes": before, "compressed_bytes": before, "saved_percent": 0}
    return {"used": True, "original_bytes": before, "compressed_bytes": after, "saved_percent": round(100 * (1 - after / before))}
