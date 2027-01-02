from __future__ import annotations

import logging
import os
import tempfile
import time
from unicodedata import category
from importlib import import_module
from io import BytesIO
from pathlib import Path
from typing import Any

import requests

from services.egress_policy import DataClass, Destination, is_allowed

logger = logging.getLogger(__name__)

DEFAULT_OCR_SPACE_ENDPOINT = "https://api.ocr.space/parse/image"
DEFAULT_LANGUAGE = "auto"
DEFAULT_OCR_ENGINE = 3
DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAY_SECONDS = 2
MAX_UPLOAD_PAGES = 50

_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
    ".tiff": (b"II*\x00", b"MM\x00*"),
    ".bmp": (b"BM",),
}


class DocumentUnreadable(ValueError):
    """The upload cannot be processed. The message is safe to show to the user."""


class VisionOCRService:
    """OCR.space service for images and scanned PDFs."""

    def __init__(self) -> None:
        self.api_key = os.environ.get("OCR_SPACE_API_KEY", "").strip()
        self.endpoint = os.environ.get("OCR_SPACE_ENDPOINT", DEFAULT_OCR_SPACE_ENDPOINT).strip() or DEFAULT_OCR_SPACE_ENDPOINT
        self.language = os.environ.get("OCR_SPACE_LANGUAGE", DEFAULT_LANGUAGE).strip() or DEFAULT_LANGUAGE

        ocr_engine_raw = os.environ.get("OCR_SPACE_ENGINE", str(DEFAULT_OCR_ENGINE)).strip()
        timeout_raw = os.environ.get("OCR_SPACE_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS)).strip()
        max_retries_raw = os.environ.get("OCR_SPACE_MAX_RETRIES", str(DEFAULT_MAX_RETRIES)).strip()
        retry_delay_raw = os.environ.get("OCR_SPACE_RETRY_DELAY_SECONDS", str(DEFAULT_RETRY_DELAY_SECONDS)).strip()

        self.ocr_engine = int(ocr_engine_raw) if ocr_engine_raw.isdigit() else DEFAULT_OCR_ENGINE
        self.timeout_seconds = int(timeout_raw) if timeout_raw.isdigit() else DEFAULT_TIMEOUT_SECONDS
        self.max_retries = int(max_retries_raw) if max_retries_raw.isdigit() else DEFAULT_MAX_RETRIES
        self.retry_delay_seconds = (
            float(retry_delay_raw)
            if retry_delay_raw.replace(".", "", 1).isdigit()
            else float(DEFAULT_RETRY_DELAY_SECONDS)
        )

    def _request_ocr(self, file_path: Path) -> dict[str, Any]:
        return self._request_ocr_with_fallback(
            file_opener=lambda: file_path.open("rb"),
            filename=file_path.name,
        )

    def _request_ocr_from_bytes(self, filename: str, file_bytes: bytes) -> dict[str, Any]:
        return self._request_ocr_with_fallback(
            file_opener=lambda: BytesIO(file_bytes),
            filename=filename,
        )

    def _request_ocr_with_fallback(
        self,
        file_opener,
        filename: str,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("OCR_SPACE_API_KEY is not configured")
        if not self.endpoint.startswith("https://"):
            raise RuntimeError("The OCR endpoint must use HTTPS")
        attempts = max(1, int(self.max_retries))
        last_error: Exception | None = None

        configs = [
            (self.ocr_engine, self.language),
            (1, "eng"),
        ]

        for engine, language in configs:
            for attempt in range(1, attempts + 1):
                try:
                    with file_opener() as file_stream:
                        files = {
                            "filename": (filename, file_stream),
                        }
                        data = {
                            "language": language,
                            "isOverlayRequired": "false",
                            "OCREngine": str(engine),
                            "detectOrientation": "true",
                            "scale": "true",
                        }
                        headers = {
                            "apikey": self.api_key,
                        }

                        response = requests.post(
                            self.endpoint,
                            headers=headers,
                            data=data,
                            files=files,
                            timeout=self.timeout_seconds,
                            allow_redirects=False,
                        )
                except requests.RequestException as exc:
                    last_error = exc
                    if attempt < attempts:
                        time.sleep(self.retry_delay_seconds)
                        continue
                    if engine == 1:
                        raise RuntimeError(f"OCR.space request failed: {exc}") from exc
                    break

                if response.status_code != 200:
                    message = f"OCR.space request failed with status {response.status_code}"
                    if response.status_code >= 500 and attempt < attempts:
                        time.sleep(self.retry_delay_seconds)
                        continue
                    if engine == 1:
                        raise RuntimeError(message)
                    break

                try:
                    payload = response.json()
                except ValueError as exc:
                    last_error = exc
                    if attempt < attempts:
                        time.sleep(self.retry_delay_seconds)
                        continue
                    if engine == 1:
                        raise RuntimeError("OCR.space returned non-JSON response.") from exc
                    break

                if payload.get("IsErroredOnProcessing"):
                    message = payload.get("ErrorMessage") or payload.get("ErrorDetails") or "OCR.space processing failed."
                    if isinstance(message, list):
                        message = "; ".join(str(item) for item in message)
                    message_text = str(message)
                    is_transient = any(
                        token in message_text.lower()
                        for token in ["timeout", "try again", "tempor", "overload", "busy"]
                    )
                    if is_transient and attempt < attempts:
                        time.sleep(self.retry_delay_seconds)
                        continue
                    if engine == 1:
                        raise RuntimeError(f"OCR.space error: {message_text}")
                    break

                parsed = self._parse_pages(payload)
                if parsed:
                    logger.warning("OCR succeeded with engine=%s language=%s", engine, language)
                    return payload

                if attempt < attempts:
                    time.sleep(self.retry_delay_seconds)
                    continue
                break

            if engine == 1:
                raise RuntimeError("OCR.space returned empty ParsedResults after retries.")
            logger.warning("OCR engine=%s language=%s returned empty ParsedResults; trying fallback", engine, language)

        raise RuntimeError(f"OCR.space request failed after retries: {last_error}")

    @staticmethod
    def _looks_like_garbage(text: str, max_noise_ratio: float = 0.55) -> bool:
        # Whitespace and combining marks are ordinary text, including Devanagari.
        characters = [char for char in text if not char.isspace()]
        if not any(char.isalnum() for char in characters):
            return True
        noise = sum(not (char.isalnum() or category(char).startswith("M")) for char in characters)
        return noise / len(characters) > max_noise_ratio

    @staticmethod
    def _require_complete_pages(pages: list[dict[str, Any]], expected: int) -> None:
        numbers = [row["page"] for row in pages]
        if numbers != list(range(1, expected + 1)):
            raise DocumentUnreadable("OCR did not return every page in order. Retry with a readable text-based PDF.")

    @staticmethod
    def _parse_pages(payload: dict[str, Any]) -> list[dict[str, Any]]:
        parsed_results = payload.get("ParsedResults") or []
        output: list[dict[str, Any]] = []

        for page_index, item in enumerate(parsed_results, start=1):
            text = str(item.get("ParsedText") or "").strip()
            exit_code = item.get("FileParseExitCode")
            error_message = item.get("ErrorMessage")

            if exit_code is not None and str(exit_code) != "0" and str(exit_code) != "":
                if not text:
                    logger.warning("OCR did not return readable text for page %d", page_index)

            if not text:
                continue

            raw_page = item.get("PageNumber")
            page_number = page_index
            if isinstance(raw_page, int):
                page_number = raw_page
            elif isinstance(raw_page, str) and raw_page.isdigit():
                page_number = int(raw_page)

            page_dict: dict[str, Any] = {"page": page_number, "text": text}
            if exit_code is not None:
                page_dict["parse_exit_code"] = exit_code
            if error_message:
                page_dict["parse_error_message"] = error_message

            output.append(page_dict)

        return output

    @staticmethod
    def _read_pages_via_pagewise_ocr(file_path: Path) -> list[dict[str, Any]]:
        try:
            pypdf_module = import_module("pypdf")
            PdfReader = getattr(pypdf_module, "PdfReader")
            PdfWriter = getattr(pypdf_module, "PdfWriter")
        except Exception as exc:
            raise RuntimeError("pypdf is required for page-wise OCR fallback") from exc

        reader = PdfReader(str(file_path))
        aggregated_pages: list[dict[str, Any]] = []
        service = VisionOCRService()

        for page_index, page in enumerate(reader.pages, start=1):
            writer = PdfWriter()
            writer.add_page(page)

            temp_fd, temp_path_raw = tempfile.mkstemp(suffix=f"_page_{page_index}.pdf")
            os.close(temp_fd)
            try:
                with Path(temp_path_raw).open("wb") as temp_pdf:
                    writer.write(temp_pdf)
                page_results = service.extract_pages(str(temp_path_raw))
            except Exception:
                continue
            finally:
                try:
                    Path(temp_path_raw).unlink(missing_ok=True)
                except Exception:
                    pass

            page_text = "\n".join(
                str(item.get("text") or "").strip()
                for item in page_results
                if str(item.get("text") or "").strip()
            ).strip()

            if page_text:
                aggregated_pages.append({"page": page_index, "text": page_text})

        return aggregated_pages

    def extract_pages(self, file_path: str) -> list[dict[str, Any]]:
        """Extract OCR text page-wise from an uploaded image/PDF."""
        path = Path(file_path)
        extension = path.suffix.lower()

        if extension not in {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".bmp", ".pdf"}:
            raise ValueError("Unsupported file type. Upload PDF, PNG, JPG, JPEG, WEBP, TIFF, or BMP.")

        try:
            payload = self._request_ocr(path)
            pages = self._parse_pages(payload)
        except RuntimeError as exc:
            error_text = str(exc).lower()
            if extension == ".pdf" and "exceeds the maximum permissible file size" in error_text:
                pages = self._read_pages_via_pagewise_ocr(path)
            else:
                raise

        if not pages and extension == ".pdf":
            pages = self._read_pages_via_pagewise_ocr(path)

        return pages

    def extract_pages_from_bytes(
        self, filename: str, file_bytes: bytes, *, temporary: bool = False
    ) -> list[dict[str, Any]]:
        """Read a private upload locally, using external OCR only when policy approves it."""
        extension = Path(filename).suffix.lower()
        if extension not in _SIGNATURES:
            raise DocumentUnreadable("Unsupported file type. Upload PDF, PNG, JPG, JPEG, WEBP, TIFF, or BMP.")
        if not file_bytes.startswith(_SIGNATURES[extension]):
            raise DocumentUnreadable("The file content does not match its type.")

        if extension == ".pdf":
            pages = self._extract_local_text(file_bytes)
            if pages and not any(self._looks_like_garbage(page["text"]) for page in pages):
                return pages

        if not is_allowed(Destination.OCR, DataClass.CONFIDENTIAL, temporary=temporary):
            raise DocumentUnreadable(
                "This document needs OCR, which is not approved for private files. Upload a text-based PDF."
            )
        # The original filename can identify a person, so it is not sent.
        safe_name = f"document{extension}"
        if extension != ".pdf":
            return self._parse_pages(self._request_ocr_from_bytes(filename=safe_name, file_bytes=file_bytes))

        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / safe_name
            path.write_bytes(file_bytes)
            extracted = self.extract_pages(str(path))
            self._require_complete_pages(extracted, len(pages))
            return extracted

    @staticmethod
    def _extract_local_text(file_bytes: bytes) -> list[dict[str, Any]]:
        """Return the text layer of every page. Scanned pages have empty text."""
        from pypdf import PdfReader

        try:
            document = PdfReader(BytesIO(file_bytes))
            if document.is_encrypted:
                raise DocumentUnreadable("Upload a PDF without password protection.")
            if not document.pages:
                raise DocumentUnreadable("The PDF has no pages.")
            if len(document.pages) > MAX_UPLOAD_PAGES:
                raise DocumentUnreadable(f"The document exceeds the {MAX_UPLOAD_PAGES}-page limit.")
            return [
                {"page": number, "text": (page.extract_text() or "").strip()}
                for number, page in enumerate(document.pages, start=1)
            ]
        except DocumentUnreadable:
            raise
        except Exception as exc:
            # pypdf raises many unrelated types for malformed input.
            raise DocumentUnreadable("The PDF could not be read.") from exc
