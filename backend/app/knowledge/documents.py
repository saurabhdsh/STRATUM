"""Unstructured document ingestion: PDF, DOCX, PPTX, text/markdown/HTML, public URLs -> passages with coordinates + embeddings.
Content is untrusted data: it is stored and retrieved, never executed or followed as instructions."""
from __future__ import annotations

import hashlib
import io
import re
from datetime import date
from html.parser import HTMLParser

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import utcnow
from app.ingestion.readers import UnsafeFile, check_zip_safety, detect_kind
from app.knowledge.embeddings import get_embedder
from app.models import SourceDocument, SourcePassage
from app.services import audit
from app.storage import get_store

MAX_CHUNK = 900


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "object"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    p = _TextExtractor()
    p.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return p.title.strip(), text.strip()


def _chunks(text: str, base_loc: dict) -> list[tuple[str, dict]]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\r\n\r\n", text) if p.strip()]
    out, buf, start_para = [], "", 0
    for i, p in enumerate(paras):
        if len(buf) + len(p) > MAX_CHUNK and buf:
            out.append((buf.strip(), {**base_loc, "paragraphs": [start_para, i - 1]}))
            buf, start_para = "", i
        if len(p) > MAX_CHUNK:
            for j in range(0, len(p), MAX_CHUNK):
                out.append((p[j:j + MAX_CHUNK], {**base_loc, "paragraphs": [i, i], "offset": j}))
            start_para = i + 1
            continue
        buf += p + "\n\n"
    if buf.strip():
        out.append((buf.strip(), {**base_loc, "paragraphs": [start_para, len(paras) - 1]}))
    return out


def extract_passages(filename: str, data: bytes, content_type: str | None = None) -> tuple[str | None, list[tuple[str, dict]]]:
    kind = detect_kind(filename, data)
    if content_type == "text/html" or filename.lower().endswith((".html", ".htm")):
        title, text = html_to_text(data.decode("utf-8", "replace"))
        return title or None, _chunks(text, {})
    if kind == "pdf" or content_type == "application/pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnsafeFile("Encrypted PDFs are not accepted")
        out = []
        for i, page in enumerate(reader.pages[:500]):
            t = page.extract_text() or ""
            out.extend(_chunks(t, {"page": i + 1}))
        title = (reader.metadata.title if reader.metadata else None) or None
        return title, out
    if kind == "docx":
        check_zip_safety(data)
        import docx
        d = docx.Document(io.BytesIO(data))
        text = "\n\n".join(p.text for p in d.paragraphs if p.text.strip())
        for t in d.tables:
            for row in t.rows:
                text += "\n\n" + " | ".join(c.text.strip() for c in row.cells)
        return (d.core_properties.title or None), _chunks(text, {})
    if kind == "pptx":
        check_zip_safety(data)
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
        out = []
        for i, slide in enumerate(prs.slides):
            texts = [sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()]
            if texts:
                out.extend(_chunks("\n\n".join(texts), {"slide": i + 1}))
        return None, out
    if kind in ("text", "csv", "json"):
        return None, _chunks(data.decode("utf-8", "replace"), {})
    if kind == "ole":
        raise UnsafeFile("Legacy binary Office formats are not accepted")
    raise UnsafeFile(f"Unsupported document type for '{filename}'")


def ingest_document(db: Session, *, account_id: str | None, user_id: str | None, filename: str, data: bytes, title: str | None = None,
                    source_type: str | None = None, origin: str = "internal", url: str | None = None, content_type: str | None = None,
                    publication_date: date | None = None, credibility: float | None = None, access_scope: str = "account",
                    is_synthetic: bool = False) -> SourceDocument:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UnsafeFile("File exceeds size limit")
    if not data:
        raise UnsafeFile("Empty document")
    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(SourceDocument).where(SourceDocument.account_id == account_id if account_id else SourceDocument.account_id.is_(None),
                                                      SourceDocument.sha256 == sha, SourceDocument.parse_status == "parsed"))
    if existing:
        return existing  # source deduplication
    doc_title, passages = extract_passages(filename, data, content_type)
    key, _ = get_store().put(data, suffix="." + filename.rsplit(".", 1)[-1] if "." in filename else "")
    prior = db.scalar(select(func.max(SourceDocument.version)).where(SourceDocument.account_id == account_id, SourceDocument.filename == filename))
    kind = detect_kind(filename, data)
    doc = SourceDocument(account_id=account_id, title=(title or doc_title or filename)[:500], source_type=source_type or (
        "web_page" if url else {"pdf": "pdf", "docx": "docx", "pptx": "pptx"}.get(kind, "text")), origin=origin, filename=filename, url=url,
        storage_key=key, mime_type=content_type, size_bytes=len(data), sha256=sha, version=(prior or 0) + 1, publication_date=publication_date,
        retrieved_at=utcnow(), credibility=credibility, access_scope=access_scope, is_synthetic=is_synthetic, parse_status="parsed",
        uploaded_by=user_id, meta={"passages": len(passages)})
    db.add(doc)
    db.flush()
    embedder = get_embedder()
    texts = [t for t, _ in passages]
    vectors: list = []
    try:
        vectors = embedder.embed(texts) if texts else []
    except Exception as e:  # noqa: BLE001 - embedding failure must not fabricate; passages still searchable via FTS
        doc.meta = {**doc.meta, "embedding_error": f"{type(e).__name__}"}
        vectors = [None] * len(texts)
    for i, ((text, loc), vec) in enumerate(zip(passages, vectors)):
        db.add(SourcePassage(document_id=doc.id, account_id=account_id, ordinal=i, text=text, location=loc, embedding=vec,
                             embedding_model=embedder.name if vec is not None else None))
    audit.record(db, "document.ingest", "source_document", doc.id, actor_id=user_id, account_id=account_id,
                 payload={"title": doc.title, "passages": len(passages), "url": url})
    db.commit()
    return doc
