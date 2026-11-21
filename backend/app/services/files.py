import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile

CHUNK = 1024 * 1024


def save_stream(upload: UploadFile, dest: Path, max_bytes: int) -> int:
    """Copy an upload to disk in 1 MB pieces (a 2 GB file never sits in memory). Deletes the partial file on any failure."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with open(dest, "wb") as out:
            while chunk := upload.file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"That file is larger than the {max_bytes // (1024 * 1024 * 1024) or max_bytes // (1024 * 1024)} "
                                             f"{'GB' if max_bytes >= 1024 ** 3 else 'MB'} limit.")
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return size


def looks_like(path: Path, mime: str) -> bool:
    """Cheap content sniffing so a renamed file (e.g. an .exe called report.pdf) is rejected."""
    with open(path, "rb") as f:
        head = f.read(8)
    if mime == "application/pdf":
        return head.startswith(b"%PDF")
    if mime.endswith("wordprocessingml.document"):
        return head.startswith(b"PK")
    if mime == "application/msword":
        return head.startswith(b"\xd0\xcf\x11\xe0")
    if mime == "image/png":
        return head.startswith(b"\x89PNG")
    if mime == "image/jpeg":
        return head.startswith(b"\xff\xd8")
    if mime == "text/plain":
        return b"\x00" not in head
    return False


def random_name(suffix: str = "") -> str:
    return f"{secrets.token_hex(10)}{suffix}"
