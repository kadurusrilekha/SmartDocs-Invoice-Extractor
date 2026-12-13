from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pymupdf
import pytesseract
from PIL import Image, ImageFilter, ImageOps, ImageStat

from app.config import Settings

logger = logging.getLogger(__name__)

_WINDOWS_OCR_CACHE_TTL_SUCCESS = 300.0
_WINDOWS_OCR_CACHE_TTL_FAILURE = 30.0
_WINDOWS_OCR_PROBE_TIMEOUT_SECONDS = 25
_WINDOWS_OCR_RUN_TIMEOUT_SECONDS = 45

_windows_ocr_lock = threading.Lock()
_windows_ocr_cache: Optional[tuple[float, bool, Optional[str]]] = None


@dataclass
class TextExtractionOutcome:
    document_type: str  # text_pdf | scanned_pdf | image
    text_extraction_method: str  # pymupdf_text | tesseract_ocr | windows_ocr_fallback | mixed | unavailable
    ocr_used: bool
    ocr_quality_score: Optional[float]  # 0-100 only from real Tesseract word confidences; None otherwise
    ocr_warnings: list[str]
    raw_text: str


def reset_windows_ocr_cache() -> None:
    """Clear the cached Windows OCR availability result (useful for tests)."""
    global _windows_ocr_cache
    with _windows_ocr_lock:
        _windows_ocr_cache = None


def _update_windows_ocr_cache(available: bool, reason: Optional[str]) -> None:
    global _windows_ocr_cache
    with _windows_ocr_lock:
        _windows_ocr_cache = (time.monotonic(), available, reason)


def _resolve_powershell_exe() -> Optional[str]:
    """Locate Windows PowerShell executable reliably even when PATH is minimal."""
    found = shutil.which("powershell") or shutil.which("powershell.exe")
    if found:
        return found
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or r"C:\Windows"
        candidate = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def check_windows_ocr_availability(
    timeout_seconds: int = _WINDOWS_OCR_PROBE_TIMEOUT_SECONDS,
    force_refresh: bool = False,
) -> tuple[bool, Optional[str]]:
    """Check whether built-in Windows Media OCR is available and return (available, failure_reason)."""
    global _windows_ocr_cache
    if os.name != "nt":
        return False, "Windows Media OCR is only available on Windows hosts."

    with _windows_ocr_lock:
        if not force_refresh and _windows_ocr_cache is not None:
            cached_at, cached_ok, cached_reason = _windows_ocr_cache
            ttl = _WINDOWS_OCR_CACHE_TTL_SUCCESS if cached_ok else _WINDOWS_OCR_CACHE_TTL_FAILURE
            if (time.monotonic() - cached_at) < ttl:
                return cached_ok, cached_reason

        ps_exe = _resolve_powershell_exe()
        if not ps_exe:
            reason = "Windows PowerShell executable was not found on this host."
            logger.warning(reason)
            _windows_ocr_cache = (time.monotonic(), False, reason)
            return False, reason

        ps = (
            "$ErrorActionPreference = 'Stop'; "
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
            "[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null; "
            "if ($null -ne [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()) { 'true' } else { 'no_language_pack' }"
        )
        try:
            res = subprocess.run(
                [ps_exe, "-NoProfile", "-NonInteractive", "-Command", ps],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            reason = f"Windows Media OCR availability check timed out after {timeout_seconds}s."
            logger.warning(reason)
            _windows_ocr_cache = (time.monotonic(), False, reason)
            return False, reason
        except Exception as exc:
            reason = f"Windows Media OCR availability check failed ({type(exc).__name__}: {exc})."
            logger.warning(reason)
            _windows_ocr_cache = (time.monotonic(), False, reason)
            return False, reason

        stdout_lower = (res.stdout or "").strip().lower()
        stderr_text = (res.stderr or "").strip()
        if res.returncode == 0 and "true" in stdout_lower:
            _windows_ocr_cache = (time.monotonic(), True, None)
            return True, None

        if res.returncode == 0 and "no_language_pack" in stdout_lower:
            reason = "Windows Media OCR engine could not be initialized from user profile languages."
        else:
            detail = stderr_text or (res.stdout or "").strip()
            reason = (
                f"Windows Media OCR availability check failed with exit code {res.returncode}"
                + (f": {detail}" if detail else ".")
            )
        logger.warning(reason)
        _windows_ocr_cache = (time.monotonic(), False, reason)
        return False, reason


def is_windows_ocr_available() -> bool:
    """Check whether built-in Windows Media OCR is available on this host."""
    available, _ = check_windows_ocr_availability()
    return available


def _preprocess_image_for_ocr(img: Image.Image) -> tuple[Image.Image, list[str]]:
    """Apply Pillow preprocessing for cleaner OCR and record image quality diagnostics."""
    warnings: list[str] = []
    img = ImageOps.exif_transpose(img)
    width, height = img.size
    if width < 800 or height < 600:
        warnings.append(f"Low image resolution ({width}x{height}px); upscaled for OCR, verify extracted fields carefully.")

    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    stddev = stat.stddev[0] if stat.stddev else 0.0
    if stddev < 22.0:
        warnings.append("Low image contrast detected; scan may be faded or blurry.")

    # Upscale smaller images so OCR character segmentation is sharper
    if width < 1400:
        scale = min(2.5, 1600.0 / max(width, 1))
        new_size = (int(width * scale), int(height * scale))
        gray = gray.resize(new_size, Image.Resampling.LANCZOS)

    enhanced = ImageOps.autocontrast(gray, cutoff=1)
    sharpened = enhanced.filter(ImageFilter.UnsharpMask(radius=1.5, percent=130, threshold=3))
    return sharpened, warnings


def _run_tesseract_ocr(img: Image.Image, tesseract_cmd: str) -> tuple[str, Optional[float], list[str]]:
    """Run Tesseract OCR via pytesseract and compute mean word confidence from real Tesseract output."""
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    warnings: list[str] = []

    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, config="--psm 6")
    confidences: list[float] = []
    for conf_raw, txt in zip(data.get("conf", []), data.get("text", [])):
        if not str(txt).strip():
            continue
        try:
            c = float(conf_raw)
            if c >= 0:
                confidences.append(c)
        except (ValueError, TypeError):
            continue

    text = pytesseract.image_to_string(img, config="--psm 6")
    mean_conf = round(sum(confidences) / len(confidences), 2) if confidences else None
    if mean_conf is not None and mean_conf < 65.0:
        warnings.append(f"Low Tesseract OCR confidence ({mean_conf:.1f}%). Manual review required.")
    return text.strip(), mean_conf, warnings


def _execute_windows_ocr(
    img: Image.Image,
    timeout_seconds: int = _WINDOWS_OCR_RUN_TIMEOUT_SECONDS,
) -> tuple[str, str, list[str]]:
    """Run Windows built-in Windows.Media.Ocr and return (text, method_label, warnings)."""
    ps_exe = _resolve_powershell_exe()
    if not ps_exe:
        reason = "Windows PowerShell executable was not found on this host."
        logger.warning(reason)
        _update_windows_ocr_cache(False, reason)
        return "", "unavailable", [reason]

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        img.convert("RGB").save(tmp_path, format="PNG")
        escaped = str(tmp_path).replace("'", "''")
        ps_script = f"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {{
    [Console]::Error.WriteLine('WINDOWS_OCR_NO_ENGINE: TryCreateFromUserProfileLanguages() returned null.')
    exit 2
}}

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}})[0]

function Await($WinRtTask, $ResultType) {{
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}}

$fs = [System.IO.File]::OpenRead('{escaped}')
$ras = $null
$bitmap = $null
try {{
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    ($result.Lines | ForEach-Object {{ $_.Text }}) -join [Environment]::NewLine
}} finally {{
    if ($null -ne $bitmap -and ($bitmap -is [System.IDisposable])) {{ $bitmap.Dispose() }}
    if ($null -ne $ras -and ($ras -is [System.IDisposable])) {{ $ras.Dispose() }}
    $fs.Dispose()
}}
"""
        try:
            proc = subprocess.run(
                [ps_exe, "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            reason = f"Windows Media OCR timed out after {timeout_seconds}s while reading the document image."
            logger.warning(reason)
            _update_windows_ocr_cache(False, reason)
            return "", "windows_ocr_fallback", [reason]
        except Exception as exc:
            reason = f"Windows Media OCR execution failed ({type(exc).__name__}: {exc})."
            logger.warning(reason)
            _update_windows_ocr_cache(False, reason)
            return "", "windows_ocr_fallback", [reason]

        stderr_text = (proc.stderr or "").strip()
        if proc.returncode == 2 or "WINDOWS_OCR_NO_ENGINE" in stderr_text:
            reason = "Windows Media OCR engine could not be initialized from user profile languages."
            logger.warning(reason)
            _update_windows_ocr_cache(False, reason)
            return "", "unavailable", [reason]

        if proc.returncode != 0:
            detail = stderr_text or (proc.stdout or "").strip()
            reason = (
                f"Windows Media OCR failed with exit code {proc.returncode}"
                + (f": {detail}" if detail else ".")
            )
            logger.warning(reason)
            return "", "windows_ocr_fallback", [reason]

        _update_windows_ocr_cache(True, None)
        return (
            proc.stdout.strip(),
            "windows_ocr_fallback",
            [
                "Tesseract OCR binary is not installed on host; used Windows Media OCR fallback. Verify text accuracy carefully."
            ],
        )
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _run_windows_ocr_fallback(img: Image.Image) -> tuple[str, list[str]]:
    """Run Windows built-in Windows.Media.Ocr when Tesseract binary is absent on Windows."""
    text, _method, warnings = _execute_windows_ocr(img)
    return text, warnings


def _assess_text_quality(text: str, ocr_used: bool) -> list[str]:
    warnings: list[str] = []
    stripped = text.strip()
    if len(stripped) < 25:
        warnings.append("Very little readable text could be extracted from the document.")
        return warnings

    alnum_count = sum(1 for ch in stripped if ch.isalnum())
    ratio = alnum_count / max(len(re.sub(r"\s+", "", stripped)), 1)
    if ocr_used and ratio < 0.55:
        warnings.append("OCR text contains excessive symbols or garbled characters; document may be blurry or skewed.")
    return warnings


def _ocr_single_image(img: Image.Image, settings: Settings) -> tuple[str, str, Optional[float], list[str]]:
    """OCR a PIL Image using Tesseract (primary) or Windows OCR fallback (if configured)."""
    preprocessed, prep_warnings = _preprocess_image_for_ocr(img)
    tesseract_cmd = settings.resolve_tesseract_cmd()

    if tesseract_cmd:
        text, conf, tess_warnings = _run_tesseract_ocr(preprocessed, tesseract_cmd)
        return text, "tesseract_ocr", conf, prep_warnings + tess_warnings

    if settings.enable_windows_ocr_fallback and os.name == "nt":
        text, method, win_warnings = _execute_windows_ocr(preprocessed)
        return text, method, None, prep_warnings + win_warnings

    if not settings.enable_windows_ocr_fallback:
        reason = "Tesseract OCR binary is not installed and Windows Media OCR fallback is disabled."
    else:
        reason = "Tesseract OCR binary is not installed and no OCR fallback is available on this host."
    logger.warning(reason)
    return (
        "",
        "unavailable",
        None,
        prep_warnings + [reason],
    )


def extract_document_text(storage_path: str, mime_type: str, settings: Settings) -> TextExtractionOutcome:
    """
    Extract text from PDF (PyMuPDF direct text first, OCR fallback for scanned pages) or image (Pillow + OCR).
    """
    path = Path(storage_path)
    if mime_type in {"image/jpeg", "image/png"}:
        with Image.open(path) as img:
            text, method, score, warnings = _ocr_single_image(img, settings)
        warnings.extend(_assess_text_quality(text, ocr_used=True))
        return TextExtractionOutcome(
            document_type="image",
            text_extraction_method=method,
            ocr_used=True,
            ocr_quality_score=score,
            ocr_warnings=list(dict.fromkeys(warnings)),
            raw_text=text,
        )

    # PDF handling via PyMuPDF
    page_texts: list[str] = []
    ocr_pages: list[int] = []
    ocr_methods_used: set[str] = set()
    ocr_scores: list[float] = []
    all_warnings: list[str] = []

    with pymupdf.open(str(path)) as doc:
        for idx, page in enumerate(doc, start=1):
            direct_text = page.get_text("text").strip()
            non_ws_len = len(re.sub(r"\s+", "", direct_text))
            has_embedded_images = bool(page.get_images())
            if non_ws_len >= 40 and not (has_embedded_images and non_ws_len < 150):
                page_texts.append(direct_text)
            else:
                ocr_pages.append(idx)
                pix = page.get_pixmap(dpi=250, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_txt, method, score, page_warnings = _ocr_single_image(img, settings)
                ocr_methods_used.add(method)
                if score is not None:
                    ocr_scores.append(score)
                all_warnings.extend(page_warnings)
                combined = ocr_txt if len(re.sub(r"\s+", "", ocr_txt)) >= non_ws_len else direct_text
                page_texts.append(combined)

        total_pages = doc.page_count

    full_text = "\n\n--- Page Break ---\n\n".join(t for t in page_texts if t).strip()
    if not ocr_pages:
        doc_type = "text_pdf"
        method_label = "pymupdf_text"
        ocr_used = False
    elif len(ocr_pages) == total_pages:
        doc_type = "scanned_pdf"
        method_label = next(iter(ocr_methods_used)) if len(ocr_methods_used) == 1 else "mixed"
        ocr_used = True
    else:
        doc_type = "scanned_pdf"
        method_label = "mixed"
        ocr_used = True

    all_warnings.extend(_assess_text_quality(full_text, ocr_used=ocr_used))
    avg_score = round(sum(ocr_scores) / len(ocr_scores), 2) if ocr_scores else None

    return TextExtractionOutcome(
        document_type=doc_type,
        text_extraction_method=method_label,
        ocr_used=ocr_used,
        ocr_quality_score=avg_score,
        ocr_warnings=list(dict.fromkeys(all_warnings)),
        raw_text=full_text,
    )
