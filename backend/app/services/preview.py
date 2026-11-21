"""Translation preview: before paying, the customer may READ the first third of the translation, never the whole text through the website.

The limit is enforced on the server (the full text is never sent to the browser). The sample is always the same opening
excerpt, so asking again, or asking in pieces, reveals nothing more. The complete translation is only available as the
downloaded file, after payment.
"""
FRACTION = 1 / 3      # the preview is one third of the translation (cut at a whole word, so never more)
MAX_CHARS = 60_000    # safety cap for enormous documents: a third of a very long text is still never sent whole
MIN_CHARS = 120       # (tiny documents: still show something to judge, but never the whole text)


def make_preview(text: str) -> dict:
    text = (text or "").strip()
    total = len(text)
    if total == 0:
        return {"text": "", "truncated": False, "shown_chars": 0, "total_chars": 0, "percent": 0}
    limit = min(MAX_CHARS, max(int(total * FRACTION), min(MIN_CHARS, total // 3)))
    cut = text[:limit]
    if limit < total:
        space = max(cut.rfind(" "), cut.rfind("\n"))
        if space >= limit // 2:       # end on a whole word
            cut = cut[:space]
        cut = cut.rstrip() + " …"
    shown = min(limit, total)
    return {"text": cut, "truncated": limit < total, "shown_chars": shown, "total_chars": total, "percent": round(100 * shown / total)}
