"""Regenerate summary and report from saved captions.

Use this when the original transcript is missing or degenerate, but captions are available.
Overwrites transcript, summary, report.md, and report.pdf for the meeting.

Usage:
    python -m scripts.regenerate_caption_summary <session_id> [--language <lang>] [--force]

Examples:
    python -m scripts.regenerate_caption_summary 8d0c2c610853 --language bn --force
    python -m scripts.regenerate_caption_summary 8d0c2c610853
"""

from __future__ import annotations

import asyncio
import sys
import argparse
import shutil
from pathlib import Path
import difflib
import unicodedata

# Add the backend directory to Python path so 'app' module can be found
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.infrastructure.config import get_settings
from app.infrastructure.storage.base import build_storage_backend
from app.services.summary.summary_service import SummaryService
from app.services.captions.caption_transcript_builder import CaptionTranscriptBuilder
from app.services.summary.report_builder import build_report
from app.services.report.report_service import ReportService
from app.infrastructure.utils.logger import get_logger

log = get_logger(__name__)


def _norm(text: str) -> str:
    """Lowercase normalized form, for growth comparison."""
    normalized = []
    for ch in text:
        category = unicodedata.category(ch)
        if category.startswith(('L', 'M', 'N')):
            normalized.append(ch.lower())
    return "".join(normalized)


def _is_grown_version(old: str, new: str) -> bool:
    """True if `new` looks like `old` with more words appended."""
    o, n = _norm(old), _norm(new)
    if not o or not n:
        return False
    if n.startswith(o) or o.startswith(n):
        return True
    shorter, longer = (o, n) if len(o) <= len(n) else (n, o)
    ratio = difflib.SequenceMatcher(None, shorter, longer[: len(shorter)]).ratio()
    return ratio >= 0.85


def clean_and_deduplicate_captions(captions):
    """Clean captions by removing duplicates and growing versions."""
    cleaned = []
    for cap in captions:
        text = cap.text.strip()
        if not text:
            continue
        speaker = cap.speaker or "Unknown"
        
        # Check if this caption is a grown version of the last few
        added = False
        for idx in range(len(cleaned) - 1, max(len(cleaned) - 4, -1), -1):
            prev = cleaned[idx]
            if prev.speaker != speaker:
                continue
            if _is_grown_version(prev.text, text):
                if len(text) > len(prev.text):
                    cleaned[idx] = cap.model_copy(update={'text': text})
                added = True
                break
            break
        
        if not added:
            # Check for exact duplicate with last caption
            if cleaned and cleaned[-1].text == text and cleaned[-1].speaker == speaker:
                continue
            cleaned.append(cap)
    
    return cleaned


def backup_existing_summary(session_id: str, old_summary, settings):
    """Backup the existing summary file before overwriting."""
    session_dir = settings.session_dir(session_id)
    summary_path = session_dir / "summary.json"
    if summary_path.exists():
        backup_path = session_dir / "summary.backup.json"
        shutil.copy(summary_path, backup_path)
        log.info("Backed up existing summary to %s", backup_path)


async def regenerate(session_id: str, language: str = "bn", force: bool = False) -> None:
    settings = get_settings()
    storage = build_storage_backend(settings.storage_backend)
    
    metadata = await storage.load_metadata(session_id)
    if metadata is None:
        raise RuntimeError(f"Meeting not found: {session_id}")
    
    captions = await storage.load_captions(session_id)
    captions = [c for c in captions if c.text and c.text.strip()]
    if not captions:
        raise RuntimeError("No saved captions found")
    
    log.info("Loaded %d captions", len(captions))
    
    # Clean and deduplicate captions
    captions = clean_and_deduplicate_captions(captions)
    log.info("Cleaned to %d captions after deduplication", len(captions))
    
    # Build transcript from captions
    transcript = CaptionTranscriptBuilder().build(captions)
    transcript.language = language
    log.info("Built transcript with language: %s", transcript.language)
    
    # Save the cleaned transcript
    await storage.save_transcript(session_id, transcript)
    
    # Backup existing summary
    old_summary = await storage.load_summary(session_id)
    if old_summary:
        backup_existing_summary(session_id, old_summary, settings)
    
    # Generate new summary
    log.info("Generating summary...")
    summary = await SummaryService(
        session_id,
        language=language
    ).summarize(transcript, force=force)
    
    # Save the new summary
    await storage.save_summary(session_id, summary)
    log.info("Summary saved")
    
    # Generate report.md
    session_dir = settings.session_dir(session_id)
    report_md = build_report(metadata, summary)
    report_md_path = session_dir / "report.md"
    report_md_path.write_text(report_md, encoding="utf-8")
    log.info("report.md regenerated")
    
    # Generate report.pdf
    report_pdf_path = session_dir / "report.pdf"
    await ReportService().build(metadata, summary, report_pdf_path)
    log.info("report.pdf regenerated")
    
    # Save files to storage if supported
    if hasattr(storage, "save_file"):
        await storage.save_file(session_id, report_md_path, "report_md")
        await storage.save_file(session_id, report_pdf_path, "report_pdf")
        log.info("Files saved to storage")
    
    log.info("Done! Regenerated all files for meeting %s", session_id)


async def main():
    parser = argparse.ArgumentParser(description="Regenerate summary and report from captions")
    parser.add_argument("session_id", help="Session ID of the meeting to regenerate")
    parser.add_argument("--language", default="bn", help="Language for the report (default: bn)")
    parser.add_argument("--force", action="store_true", help="Force summary generation even if transcript looks degenerate")
    
    args = parser.parse_args()
    
    try:
        await regenerate(args.session_id, language=args.language, force=args.force)
    except Exception as e:
        log.error("Error: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
