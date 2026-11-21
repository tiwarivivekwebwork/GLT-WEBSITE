"""Content chunking with LangChain's text splitter (`langchain_text_splitters.RecursiveCharacterTextSplitter`).

The splitter cuts at the most natural boundary that fits: paragraph, then line, then sentence, then clause, then word.
Used in two places:
  * translation — very long passages are split into chunks, translated separately and re-joined (overlap 0, so nothing
    is duplicated and the original text is rebuilt exactly);
  * the chatbot — company information is split into overlapping chunks so retrieval returns precise passages.
"""
from langchain_text_splitters import RecursiveCharacterTextSplitter

SEPARATORS = ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""]


def chunk_text(text: str, chunk_size: int, overlap: int = 0) -> list[str]:
    """Split `text` into chunks of at most ~chunk_size characters.

    With overlap=0 the chunks keep their separators and whitespace, so "".join(chunks) == text. If that guarantee ever
    failed we fall back to a plain word-boundary split rather than risk losing or duplicating content."""
    if len(text) <= chunk_size:
        return [text]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=overlap, separators=SEPARATORS,
        keep_separator="end", strip_whitespace=(overlap > 0),
    )
    chunks = [c for c in splitter.split_text(text) if c]
    if overlap == 0 and "".join(chunks) != text:
        chunks, rest = [], text
        while len(rest) > chunk_size:
            cut = rest.rfind(" ", 0, chunk_size) + 1 or chunk_size
            chunks.append(rest[:cut])
            rest = rest[cut:]
        chunks.append(rest)
    return chunks
