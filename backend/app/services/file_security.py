from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path
from typing import Tuple

import pymupdf
from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError

from app.config import Settings

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
EXTENSION_TO_MIME = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


def sanitize_filename(filename: str) -> str:
    """Sanitize an uploaded filename to prevent path traversal and unsafe characters."""
    base = Path(filename or "invoice").name
    stem = Path(base).stem
    ext = Path(base).suffix.lower()
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "invoice"
    safe_stem = safe_stem[:100]
    if ext not in ALLOWED_EXTENSIONS:
        ext = ""
    return f"{safe_stem}{ext}"


def _verify_file_signature_and_structure(content: bytes, ext: str) -> Tuple[str, int]:
    """Verify file magic bytes and structural validity. Returns (canonical_mime, page_count)."""
    if ext == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PDF file: file signature does not match a valid PDF document.",
            )
        try:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                page_count = doc.page_count
                if page_count < 1:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid PDF file: document contains zero pages.",
                    )
                if doc.is_encrypted:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Encrypted or password-protected PDFs are not supported.",
                    )
                return ("application/pdf", page_count)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Corrupted or unreadable PDF file.",
            ) from exc

    # Image verification with Pillow
    if ext in {".jpg", ".jpeg", ".png"}:
        if ext in {".jpg", ".jpeg"} and not content.startswith(b"\xff\xd8\xff"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JPEG file: header bytes do not match JPEG format.",
            )
        if ext == ".png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PNG file: header bytes do not match PNG format.",
            )
        try:
            with Image.open(io.BytesIO(content)) as img:
                img.verify()
            with Image.open(io.BytesIO(content)) as img:
                fmt = (img.format or "").upper()
                width, height = img.size
            if width < 10 or height < 10 or width * height > 100_000_000:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image dimensions are outside safe processing bounds.",
                )
            if ext in {".jpg", ".jpeg"} and fmt != "JPEG":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image content does not match JPEG extension.",
                )
            if ext == ".png" and fmt != "PNG":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image content does not match PNG extension.",
                )
            return (EXTENSION_TO_MIME[ext], 1)
        except HTTPException:
            raise
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Corrupted or invalid image file.",
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported file format. Only PDF, JPG, JPEG, and PNG files are accepted.",
    )


async def validate_and_store_upload(file: UploadFile, settings: Settings) -> dict:
    """Validate an uploaded invoice document and store it safely outside public static roots."""
    if not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext or 'unknown'}'. Allowed types: PDF, JPG, JPEG, PNG.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413),
            detail=f"File exceeds maximum allowed size of {settings.max_file_size_mb} MB.",
        )

    canonical_mime, page_count = _verify_file_signature_and_structure(content, ext)
    sanitized_original = sanitize_filename(file.filename)
    stored_filename = f"{uuid.uuid4().hex}{ext}"

    upload_dir = settings.upload_path
    upload_dir.mkdir(parents=True, exist_ok=True)
    target_path = (upload_dir / stored_filename).resolve()

    if upload_dir not in target_path.parents:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsafe storage path detected.")

    target_path.write_bytes(content)
    sha256 = hashlib.sha256(content).hexdigest()

    return {
        "original_filename": sanitized_original,
        "stored_filename": stored_filename,
        "storage_path": str(target_path),
        "mime_type": canonical_mime,
        "file_size": len(content),
        "file_sha256": sha256,
        "page_count": page_count,
    }


def render_preview_png(storage_path: str, mime_type: str, page: int = 1) -> bytes:
    """Render a safe PNG preview of a stored PDF page or image for authenticated UI viewing."""
    path = Path(storage_path)
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored invoice document not found.")

    if mime_type == "application/pdf":
        with pymupdf.open(str(path)) as doc:
            if page < 1 or page > doc.page_count:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Requested page out of range.")
            pdf_page = doc.load_page(page - 1)
            pix = pdf_page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
            return pix.tobytes("png")

    with Image.open(path) as img:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()
