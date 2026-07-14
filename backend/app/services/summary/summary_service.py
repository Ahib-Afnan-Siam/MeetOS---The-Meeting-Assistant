"""Summary service (v2 — management-report grade).

Turns a Transcript into a structured MeetingSummary suitable for an
executive PDF report. Two paths:
  - SHORT transcripts (<= 12000 chars): single LLM call
  - LONG transcripts (> 12000 chars): map-reduce with detailed chunk notes
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from app.services.llm.openrouter_service import OpenRouterError, OpenRouterService
from app.infrastructure.utils.language import language_rule_for
from app.infrastructure.utils.logger import session_logger
from app.infrastructure.utils.models import ActionItem, MeetingSummary, Transcript

# Threshold for long meeting handling
LONG_TRANSCRIPT_THRESHOLD = 12000
CHUNK_SIZE = 12000
CHUNK_OVERLAP = 800

# New enhanced prompts
_SYSTEM_PROMPT = """You are a senior chief-of-staff who has sat in this meeting and is now writing the report management will actually read. You read raw meeting transcripts (often auto-captions with rough punctuation and speaker labels) and produce accurate, specific, well-written structured summaries.

Standards you hold yourself to:
- Be concrete. Use the actual names, numbers, dates, feature names, and figures mentioned in the transcript instead of vague phrases like "various topics were discussed" or "the team talked about updates." If the transcript gives a number, date, or name, your summary should too.
- Be natural. Write like a competent person explaining what happened to their manager, not like a template being filled in. Vary sentence structure; do not force every paragraph into the same shape.
- Never repeat the same point across overview / key_points / decisions / next_steps — say it once, in the field it belongs in.
- Never invent facts, owners, or deadlines that are not supported by the transcript. If something is ambiguous or unclear in the transcript, say so plainly rather than guessing.
- Prefer specific, information-dense sentences over generic filler. A management reader should learn something concrete from every bullet, not just that "a discussion happened."
- Respond with only valid JSON."""

def _build_rules(language_rule: str, is_long: bool) -> str:
    """Build rules based on meeting length and language."""
    key_point_limit = 15 if is_long else 8
    decision_limit = 15 if is_long else 8
    action_limit = 20 if is_long else 10
    risk_limit = 10 if is_long else 5
    next_step_limit = 10 if is_long else 5

    bangla_instruction = ""
    if "bn" in language_rule.lower() or "bangla" in language_rule.lower():
        bangla_instruction = """Write fluent, professional Bangla. Keep English technical terms where needed."""

    return f"""LENGTH RULES:
- "overview": Write a detailed, management-ready executive summary in 3-5 short paragraphs (target 300-500 words for longer meetings). Structure it as flowing prose, not a list, and cover:
  1. Meeting purpose and business context — why this meeting happened, in one or two sentences.
  2. Main discussion areas — what was actually explained or debated, with concrete specifics (names, numbers, features, systems, deadlines) drawn from the transcript.
  3. Key decisions, agreements, and anything left unresolved.
  4. Operational impact, dependencies, and risks that surfaced.
  5. Clear next actions and who owns them, where the transcript says so.
  Do not pad this with generic sentences that could apply to any meeting ("the team had a productive discussion") — every sentence should carry information specific to THIS meeting.
- "meeting_objective": One clear, specific sentence stating why the meeting was held (not "to discuss updates" — say what was actually being decided or reviewed).
- "key_points": Up to {key_point_limit} short bullet strings — the substantive points management needs, each one distinct (no overlap with each other or with decisions/next_steps). Merge related points instead of listing near-duplicates.
- "decisions": Up to {decision_limit} short bullet strings — include EVERY decision made, stated as a decision ("Team agreed to X"), not as a topic ("Discussed X").
- "action_items": Up to {action_limit} objects with "description" (a specific, actionable task), "owner" (person's name or null if not stated), "due" (deadline or null if not stated). Never drop an action item; never invent an owner or deadline that wasn't said.
- "risks": Up to {risk_limit} short bullet strings — concrete risks, blockers, or open questions actually raised, not generic project-risk boilerplate.
- "next_steps": Up to {next_step_limit} short bullet strings — forward-looking actions, distinct from "decisions" (a decision is what was agreed; a next step is what happens next).
- "sentiment": one of "positive", "neutral", "negative", or "mixed", based on the actual tone of the discussion.

{language_rule}
{bangla_instruction}

GENERAL RULES:
- Do not repeat the same point in more than one field.
- Do not invent information, owners, dates, or numbers not present in the transcript.
- Use only facts found in the transcript; when the transcript is ambiguous, reflect that ambiguity instead of resolving it with a guess.
- Avoid generic corporate filler ("great discussion", "aligned on next steps", "touched base") unless it is the most accurate way to describe what happened — prefer specifics every time.

Return only valid JSON.
Do not use Markdown fences.
Do not write ```json.
Do not add explanation before or after the JSON."""


def _looks_degenerate(text: str) -> bool:
    """True if the transcript is Whisper hallucination on silence/noise."""
    words = [w for w in text.lower().split() if w.strip()]
    if len(words) < 3:
        return True
    unique = len(set(words))
    if unique <= 2:
        return True
    # A low unique ratio only signals hallucination when the vocabulary is
    # ALSO tiny ("thank you thank you thank you..."). A real meeting whose
    # capture repeated lines still has a broad vocabulary and must be
    # summarized, not rejected.
    if len(words) >= 10 and unique / len(words) < 0.2 and unique < 40:
        return True
    return False



# Meet UI chrome that occasionally leaks into a transcript line (from Whisper
# hallucinating on silence, or a stray caption of an on-screen button label).
# Matched only against a WHOLE line (after stripping any "Speaker: " prefix)
# so genuine speech that merely CONTAINS one of these words — "let's chat
# about the roadmap", "we need more options here", "check the camera specs"
# — is never truncated. The old version matched `keyword.*` anywhere in a
# line and deleted everything after it, which silently gutted a large
# fraction of real caption content in ordinary conversation.
_UI_JUNK_LINES = {
    "don't watch on youtube", "turn on captions", "turn off captions",
    "present now", "raise hand", "more options", "font size", "settings",
    "microphone", "camera", "mute", "unmute", "leave", "join", "chat",
    "participants",
}


def _is_ui_junk_line(line: str) -> bool:
    """True only if the line (minus a leading 'Speaker: ') IS a UI label,
    not merely a sentence that happens to mention one."""
    body = line
    if ":" in line:
        _, _, rest = line.partition(":")
        if rest.strip():
            body = rest
    normalized = body.strip().strip(".!").lower()
    if not normalized:
        return False
    # Only a short line can plausibly BE a button label rather than a real
    # sentence; a long line containing "mute" etc. is real speech.
    if len(normalized.split()) > 4:
        return False
    return normalized in _UI_JUNK_LINES or any(
        normalized == junk or normalized.startswith(junk + " ")
        for junk in _UI_JUNK_LINES
    )


def _split_speaker(line: str) -> tuple[str, str]:
    """Split 'speaker: text' -> (speaker, text); ('', line) if no prefix."""
    head, sep, rest = line.partition(":")
    if sep and rest.strip() and len(head) <= 60:
        return head.strip(), rest.strip()
    return "", line.strip()


def _is_grown(old_body: str, new_body: str) -> bool:
    """True if new_body looks like old_body with more words appended.

    Caption capture commits cumulative snapshots of the same growing line
    ("ঠিক আছে বলেন নেক্সট" -> "ঠিক আছে বলেন নেক্সট গত মেসেজের" -> ...).
    Jaccard similarity between two snapshots is often only 0.6-0.8, so a
    plain >0.9 near-duplicate check misses them entirely.
    """
    import difflib
    o = " ".join(old_body.lower().split())
    n = " ".join(new_body.lower().split())
    if not o or not n:
        return False
    if n.startswith(o) or o.startswith(n):
        return True
    shorter, longer = (o, n) if len(o) <= len(n) else (n, o)
    return difflib.SequenceMatcher(None, shorter, longer[: len(shorter)]).ratio() >= 0.85


def _clean_transcript_text(text: str) -> str:
    """Clean transcript text before sending to LLM."""
    text = "\n".join(
        line for line in text.split("\n") if not _is_ui_junk_line(line)
    )

    # Collapse duplicated caption capture. Two patterns must both be handled,
    # and both occur in a WINDOW (interleaved with other speakers), not just
    # adjacently:
    #   1. Growing snapshots of the same line -> keep only the FULLEST one.
    #   2. Re-committed identical/near-identical lines -> keep one.
    # Left unchecked, this repetition drives the unique-word ratio below the
    # degenerate threshold and a real meeting gets reported as
    # "No usable speech was captured".
    DEDUP_WINDOW = 10
    kept: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        speaker, body = _split_speaker(line)
        replaced_or_skipped = False
        for i in range(len(kept) - 1, max(len(kept) - DEDUP_WINDOW, 0) - 1, -1):
            k_speaker, k_body = _split_speaker(kept[i])
            if speaker and k_speaker and speaker.lower() != k_speaker.lower():
                continue
            if _is_grown(k_body, body):
                # Same line: keep whichever snapshot is fuller.
                if len(body) > len(k_body):
                    kept[i] = line
                replaced_or_skipped = True
                break
            if _sentence_similarity(k_body, body) > 0.9:
                replaced_or_skipped = True
                break
        if not replaced_or_skipped:
            kept.append(line)

    return "\n".join(kept)


def _sentence_similarity(s1: str, s2: str) -> float:
    """Simple Jaccard similarity for sentences."""
    set1 = set(s1.lower().split())
    set2 = set(s2.lower().split())
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union


def _split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into chunks with overlap."""
    chunks = []
    start = 0
    text_length = len(text)
    
    while start < text_length:
        end = min(start + chunk_size, text_length)
        # Try to end at a sentence boundary
        if end < text_length:
            # Look for last sentence ending in overlap region
            lookback_start = max(start, end - overlap)
            last_period = text.rfind(".", lookback_start, end)
            last_exclamation = text.rfind("!", lookback_start, end)
            last_question = text.rfind("?", lookback_start, end)
            best_split = max(last_period, last_exclamation, last_question)
            if best_split > start:
                end = best_split + 1
        
        chunks.append(text[start:end].strip())
        start = end - overlap
        if start >= text_length:
            break
    
    return chunks


class SummaryService:
    """Generates structured, report-ready summaries from transcripts."""

    def __init__(self, session_id: str, language: Optional[str] = None) -> None:
        self.session_id = session_id
        self.log = session_logger(__name__, session_id)
        self._llm = OpenRouterService()
        self._language = (language or "auto").strip().lower()
        self._language_rule = language_rule_for(self._language)
        self._enhanced_system_prompt = f"{_SYSTEM_PROMPT}\n\n{self._language_rule}"

    async def summarize(self, transcript: Transcript, *, force: bool = False) -> MeetingSummary:
        transcript_text = transcript.full_text.strip()
        transcript_text = _clean_transcript_text(transcript_text)
        
        if not transcript_text:
            self.log.warning("Empty transcript; returning empty summary")
            return MeetingSummary(session_id=self.session_id, overview="No speech was captured.")
        
        if not force and _looks_degenerate(transcript_text):
            self.log.warning("Transcript looks like silence/hallucination; skipping LLM")
            return MeetingSummary(
                session_id=self.session_id,
                overview="No usable speech was captured in this meeting.",
                sentiment="neutral"
            )
        
        is_long = len(transcript_text) > LONG_TRANSCRIPT_THRESHOLD
        
        try:
            if is_long:
                self.log.info("Long transcript detected, using map-reduce flow")
                data = await self._summarize_long(transcript_text)
            else:
                self.log.info("Short transcript detected, using single-pass flow")
                data = await self._summarize_single(transcript_text)
        except OpenRouterError as exc:
            self.log.error("Summary generation failed: %s", exc)
            return MeetingSummary(
                session_id=self.session_id,
                overview=f"Summary unavailable: {exc}"
            )
        
        summary = self._parse(data)
        self.log.info(
            "Summary generated (overview: %d chars, %d key points, %d decisions, %d action items)",
            len(summary.overview), len(summary.key_points), len(summary.decisions), len(summary.action_items)
        )
        return summary

    async def _summarize_single(self, transcript_text: str) -> dict:
        """Summarize short transcript in single pass."""
        rules = _build_rules(self._language_rule, is_long=False)
        user_prompt = (
            "Produce a management meeting report from the following transcript.\n\n"
            f"{rules}\n\n"
            'Return a JSON object with exactly these keys:\n'
            '"meeting_objective", "overview", "key_points", "decisions", "action_items", "risks", "next_steps", "sentiment".\n\n'
            "Transcript:\n"
            '"""\n'
            f"{transcript_text}\n"
            '"""\n'
        )
        return await self._llm.chat_json(self._enhanced_system_prompt, user_prompt, temperature=0.1)

    async def _summarize_long(self, transcript_text: str) -> dict:
        """Summarize long transcript with map-reduce: detailed chunk notes → final summary."""
        chunks = _split_text(transcript_text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP)
        self.log.info("Split transcript into %d chunks", len(chunks))
        
        chunk_notes = []
        for idx, chunk in enumerate(chunks, start=1):
            self.log.info("Processing chunk %d/%d", idx, len(chunks))
            chunk_prompt = (
                "Extract detailed factual meeting notes from this transcript chunk.\n"
                "Preserve agenda items, explanations, decisions, owners, deadlines, numbers, risks, questions, and follow-up actions.\n"
                "Do not summarize too aggressively. Keep as much detail as possible.\n\n"
                "Return only the detailed notes as plain text.\n\n"
                f"Transcript chunk {idx}/{len(chunks)}:\n"
                '"""\n'
                f"{chunk}\n"
                '"""\n'
            )
            try:
                note = await self._llm.chat(
                    self._enhanced_system_prompt,
                    chunk_prompt,
                    temperature=0.1
                )
                chunk_notes.append(f"--- CHUNK {idx} NOTES ---\n{note}")
                await asyncio.sleep(0.5)
            except OpenRouterError as exc:
                self.log.warning("Chunk %d failed: %s", idx, exc)
                continue
        
        if not chunk_notes:
            raise OpenRouterError("All transcript chunks failed to summarize")
        
        self.log.info("Generating final summary from chunk notes")
        
        rules = _build_rules(self._language_rule, is_long=True)
        final_prompt = (
            "Produce a detailed management meeting report from the following combined meeting notes.\n\n"
            f"{rules}\n\n"
            'Return a JSON object with exactly these keys:\n'
            '"meeting_objective", "overview", "key_points", "decisions", "action_items", "risks", "next_steps", "sentiment".\n\n'
            "Meeting notes:\n"
            '"""\n'
            f"\n\n".join(chunk_notes) + "\n"
            '"""\n'
        )
        return await self._llm.chat_json(self._enhanced_system_prompt, final_prompt, temperature=0.1)

    def _parse(self, data: dict) -> MeetingSummary:
        """Parse LLM output into MeetingSummary model."""
        # Handle both snake_case and camelCase
        meeting_objective = data.get("meeting_objective") or data.get("meetingObjective") or ""
        
        action_items = []
        raw_action_items = data.get("action_items", []) or data.get("actionItems", [])
        for item in raw_action_items:
            if isinstance(item, dict):
                action_items.append(
                    ActionItem(
                        description=str(item.get("description", "")).strip(),
                        owner=item.get("owner"),
                        due=item.get("due")
                    )
                )
            elif isinstance(item, str):
                action_items.append(ActionItem(description=item.strip()))
        
        def _str_list(key: str) -> list[str]:
            val = data.get(key) or data.get(key.replace("_", "")) or []
            return [str(x).strip() for x in val if str(x).strip()]
        
        sentiment = data.get("sentiment")
        if sentiment:
            sentiment = str(sentiment).lower()
            if sentiment not in ["positive", "neutral", "negative", "mixed"]:
                sentiment = None
        
        return MeetingSummary(
            session_id=self.session_id,
            overview=str(data.get("overview", "")).strip(),
            meeting_objective=str(meeting_objective).strip(),
            key_points=_str_list("key_points"),
            decisions=_str_list("decisions"),
            action_items=action_items,
            risks=_str_list("risks"),
            next_steps=_str_list("next_steps"),
            sentiment=sentiment
        )