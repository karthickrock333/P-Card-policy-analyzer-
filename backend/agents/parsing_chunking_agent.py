"""
ParsingChunkingAgent
─────────────────────
Google ADK agent that:
  1. Reads PDF (via Document AI or pypdf fallback) and DOCX files.
  2. Splits the extracted text into overlapping chunks.
"""
import os
import io
import uuid
import time
import logging
from typing import List
from dataclasses import dataclass, field

import pypdf
import docx
from langdetect import detect, DetectorFactory
from google.cloud import documentai
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import (
    PROJECT_ID,
    DOCUMENT_AI_OCR_ID,
    DOCUMENT_AI_FORM_PARSER_ID,
    DOCUMENT_AI_LOCATION,
)
from backend.agents.observability_agent import observability

DetectorFactory.seed = 0
logger = logging.getLogger("ParsingChunkingAgent")

CHUNK_SIZE      = 800    # characters
CHUNK_OVERLAP   = 150    # characters
DOCAI_PAGE_SIZE = 15     # pages per Document AI batch


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    language: str = "en"
    metadata: dict = field(default_factory=dict)


class ParsingChunkingAgent(BaseAgent):
    """
    Reads PDF/DOCX files and produces a list of Chunk objects.
    Uses Document AI when OCR processor IDs are configured; falls back to pypdf.
    """

    name: str = "ParsingChunkingAgent"
    description: str = "Parses PDF/DOCX documents and splits them into text chunks."

    # ── Public entry point ────────────────────────────────────────────────────
    def parse_and_chunk(self, file_path: str, session_id: str = "") -> List[Chunk]:
        t0 = time.time()
        text = self._read_file(file_path)
        chunks = self._split_text(text, source=file_path)
        observability.emit(
            session_id, self.name, "parse_chunk",
            (time.time() - t0) * 1000, "ok",
            {"file": os.path.basename(file_path), "chunks": len(chunks)},
        )
        return chunks

    # ── File reading ──────────────────────────────────────────────────────────
    def _read_file(self, file_path: str) -> str:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            return self._read_pdf_with_docai(file_path) if DOCUMENT_AI_OCR_ID else self._read_pdf(file_path)
        if ext == ".docx":
            return self._read_docx(file_path)
        return ""

    def _read_pdf(self, file_path: str) -> str:
        text = ""
        try:
            reader = pypdf.PdfReader(file_path)
            for page in reader.pages:
                extract = page.extract_text()
                if extract:
                    text += extract + "\n"
        except Exception as exc:
            logger.error(f"pypdf error on {file_path}: {exc}")
        return text

    def _split_pdf_to_chunks(self, file_path: str) -> list[bytes]:
        """Splits a PDF into page-batches and returns them as raw bytes."""
        chunks_bytes: list[bytes] = []
        try:
            reader = pypdf.PdfReader(file_path)
            total = len(reader.pages)
            for i in range(0, total, DOCAI_PAGE_SIZE):
                writer = pypdf.PdfWriter()
                for p in range(i, min(i + DOCAI_PAGE_SIZE, total)):
                    writer.add_page(reader.pages[p])
                buf = io.BytesIO()
                writer.write(buf)
                chunks_bytes.append(buf.getvalue())
        except Exception as exc:
            logger.error(f"PDF split error on {file_path}: {exc}")
        return chunks_bytes

    def _read_pdf_with_docai(self, file_path: str) -> str:
        try:
            client = documentai.DocumentProcessorServiceClient()
            ocr_name  = client.processor_path(PROJECT_ID, DOCUMENT_AI_LOCATION, DOCUMENT_AI_OCR_ID)
            form_name = client.processor_path(PROJECT_ID, DOCUMENT_AI_LOCATION, DOCUMENT_AI_FORM_PARSER_ID)
            combined = ""
            for chunk_bytes in self._split_pdf_to_chunks(file_path):
                raw_doc = documentai.RawDocument(content=chunk_bytes, mime_type="application/pdf")
                ocr_result  = client.process_document(request=documentai.ProcessRequest(name=ocr_name,  raw_document=raw_doc))
                form_result = client.process_document(request=documentai.ProcessRequest(name=form_name, raw_document=raw_doc))
                combined += ocr_result.document.text + "\n"
                combined += "\n--- Form Parser ---\n" + form_result.document.text + "\n"
            return combined
        except Exception as exc:
            logger.error(f"Document AI failed ({exc}), falling back to pypdf.")
            return self._read_pdf(file_path)

    def _read_docx(self, file_path: str) -> str:
        text = ""
        try:
            doc = docx.Document(file_path)
            for para in doc.paragraphs:
                text += para.text + "\n"
        except Exception as exc:
            logger.error(f"DOCX read error on {file_path}: {exc}")
        return text

    # ── Text chunking ─────────────────────────────────────────────────────────
    def _detect_language(self, text: str) -> str:
        try:
            return detect(text[:500])
        except Exception:
            return "en"

    def _split_text(self, text: str, source: str) -> List[Chunk]:
        if not text.strip():
            return []
        lang = self._detect_language(text)
        chunks: List[Chunk] = []
        start = 0
        while start < len(text):
            end = min(start + CHUNK_SIZE, len(text))
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(Chunk(
                    id=str(uuid.uuid4()),
                    text=chunk_text,
                    source=source,
                    language=lang,
                    metadata={"char_start": start, "char_end": end},
                ))
            start += CHUNK_SIZE - CHUNK_OVERLAP
        return chunks

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "parsing_ready"})


# Module-level singleton
parsing_chunking_agent = ParsingChunkingAgent()
