"""Live caption listener.

Google Meet renders live captions into a dedicated region. Captions update
in place (the latest line keeps growing until the speaker pauses), so naive
scraping produces massive duplication. This listener keeps the last seen
text per speaker and only commits a CaptionEntry when the line stops changing
(a debounce), giving clean, de-duplicated caption records.

Captions are a useful real-time/fallback transcript; the authoritative
transcript still comes from Whisper running on the recorded audio.
"""

from __future__ import annotations

import asyncio
import difflib
import unicodedata
from typing import Optional

from playwright.async_api import Page

from app.infrastructure.utils.logger import session_logger
from app.infrastructure.utils.models import CaptionEntry


class CaptionListener:
    """Captures and de-duplicates live captions for one meeting."""

    POLL_INTERVAL_SECONDS = 1.0
    COMMIT_AFTER_SECONDS = 2.5  # commit a line once it has been stable this long

    def __init__(self, session_id: str, page: Page) -> None:
        self.session_id = session_id
        self.page = page
        self.log = session_logger(__name__, session_id)

        self.captions: list[CaptionEntry] = []
        self._pending: dict[str, tuple[str, float]] = {}  # speaker -> (text, last_change)
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._region_found_logged = False
        self._teams_dom_dump_logged = False

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name=f"captions-{self.session_id}")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)
        # Flush any still-pending lines.
        for speaker, (text, _) in self._pending.items():
            self._commit(speaker, text)
        self.log.info("Caption listener stopped (%d captions)", len(self.captions))

    async def _run(self) -> None:
        self.log.info("Caption listener started")
        loop = asyncio.get_running_loop()
        last_enable_attempt = 0.0
        while not self._stop.is_set():
            try:
                # Self-healing: if nothing has been captured yet and captions
                # appear to be OFF, retry enabling them every 30 s — the
                # attempt at join time can fail while Meet's UI is settling.
                now = loop.time()
                if not self.captions and now - last_enable_attempt > 30:
                    last_enable_attempt = now
                    await self._ensure_captions_on()
                lines = await self._read_caption_lines()
                if self._is_teams_page() and not lines and not self._teams_dom_dump_logged:
                    await self._dump_teams_caption_candidates()
                now = loop.time()
                self._update_pending(lines, now)
                self._flush_stable(now)
            except Exception as exc:
                self.log.debug("Caption poll failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.POLL_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def _ensure_captions_on(self) -> None:
        """Turn captions on if they are off; safe to call repeatedly."""
        try:
            # Teams captions are enabled by the bot's join flow via the More
            # menu; the Meet-specific "c" shortcut and aria-labels below do not
            # apply there, so skip to avoid accidentally toggling them off.
            if self._is_teams_page():
                return
            if await self.page.query_selector('[aria-label*="Turn off captions"]'):
                return  # already on
            btn = await self.page.query_selector(
                'button[aria-label*="Turn on captions"], [aria-label*="Turn on captions"]'
            )
            if btn:
                await btn.click(timeout=2000)
            else:
                await self.page.keyboard.press("c")
            await self.page.wait_for_timeout(1000)
            if await self.page.query_selector('[aria-label*="Turn off captions"]'):
                self.log.info("Captions enabled by listener retry")
        except Exception as exc:
            self.log.debug("Caption re-enable attempt failed: %s", exc)

    def _update_pending(self, lines: list[tuple[str, str]], now: float) -> None:
        # Meet keeps a speaker's FINISHED line(s) on screen alongside the
        # currently-growing one. Only the LAST visible row per speaker is
        # the live line; the earlier rows are history. Feeding every visible
        # row through the pending cycle made each poll "see" the old line as
        # a brand-new caption again, committing the same sentences hundreds
        # of times (1600+ entries in a 5-minute meeting) — which then made
        # the summary step reject the whole transcript as degenerate.
        latest: dict[str, str] = {}
        for speaker, text in lines:
            latest[speaker] = text  # DOM order is oldest→newest; keep newest
        current_speakers = set(latest)
        for speaker, text in latest.items():
            prev = self._pending.get(speaker)
            if prev is not None:
                prev_text, _ = prev
                # If new text is not a grown version of the old text, commit the old one immediately
                if not self._is_grown_version(prev_text, text):
                    self._commit(speaker, prev_text)
                    del self._pending[speaker]
                    prev = None
            if prev is None or prev[0] != text:
                self._pending[speaker] = (text, now)
        
        # Also, check for speakers in pending that are no longer in current lines
        # and commit them if they've been stable for a bit
        for speaker in list(self._pending.keys()):
            if speaker not in current_speakers:
                text, last_change = self._pending[speaker]
                # Wait a little bit before committing a line that's no longer visible
                if now - last_change >= 0.5:
                    self._commit(speaker, text)
                    del self._pending[speaker]

    def _flush_stable(self, now: float) -> None:
        for speaker in list(self._pending.keys()):
            text, last_change = self._pending[speaker]
            if now - last_change >= self.COMMIT_AFTER_SECONDS:
                self._commit(speaker, text)
                del self._pending[speaker]

    @staticmethod
    def _norm(text: str) -> str:
        """Lowercase normalized form, for growth comparison.
        
        Keeps Unicode letters (L*), marks (M*), and digits (N*), while
        removing whitespace and punctuation. This properly handles languages
        with combining characters like Bangla.
        """
        normalized = []
        for ch in text:
            category = unicodedata.category(ch)
            # Keep letters (L*), marks (M*), and numbers (N*)
            if category.startswith(('L', 'M', 'N')):
                normalized.append(ch.lower())
        return "".join(normalized)

    @classmethod
    def _is_grown_version(cls, old: str, new: str) -> bool:
        """True if `new` looks like `old` with more words appended.

        Meet edits punctuation/casing mid-line as it refines a caption
        ("increased." -> "increased by 12 percent"), so an exact prefix test
        fails. Compare normalized text, and tolerate small revisions with a
        similarity ratio over the overlapping span.
        """
        o, n = cls._norm(old), cls._norm(new)
        if not o or not n:
            return False
        if n.startswith(o) or o.startswith(n):
            return True
        shorter, longer = (o, n) if len(o) <= len(n) else (n, o)
        ratio = difflib.SequenceMatcher(None, shorter, longer[: len(shorter)]).ratio()
        return ratio >= 0.85

    def _commit(self, speaker: str, text: str) -> None:
        text = text.strip()
        if not text:
            return
        # Filter out UI text that isn't real speech.
        # - "Unknown" speaker means the line was NOT anchored to an avatar
        #   row — it might be UI chrome (settings panel, notices). Any UI
        #   keyword in such a line drops it, whatever its length.
        # - For a NAMED speaker the line is real caption text, so only drop
        #   short lines (likely a scraped button/label): real sentences
        #   legitimately contain words like "join", "chat" or "camera",
        #   especially in mixed Bangla-English speech.
        filtered_keywords = ["font size", "settings", "microphone", "camera", "leave", "join", "mute", "unmute", "chat", "participants", "present now", "turn on captions", "turn off captions", "background", "font colour", "font color"]
        text_lower = text.lower()
        is_unknown = not speaker or speaker == "Unknown"
        if is_unknown or len(text_lower) <= 40:
            for keyword in filtered_keywords:
                if keyword in text_lower:
                    return
        speaker = speaker or "Unknown"
        norm_new = self._norm(text)
        recent_start = max(len(self.captions) - 8, 0)
        if self.captions:
            # Meet grows the SAME caption line in place, so commits from one
            # speaker are cumulative snapshots. Merge growth into the
            # speaker's most recent line (another speaker's line may be
            # interleaved between two snapshots of the same row).
            for idx in range(len(self.captions) - 1, recent_start - 1, -1):
                prev = self.captions[idx]
                if prev.speaker != speaker:
                    continue
                if self._is_grown_version(prev.text, text):
                    if len(text) > len(prev.text):
                        self.captions[idx] = CaptionEntry(speaker=speaker, text=text)
                    return
                break  # only merge into the speaker's most recent line
            # Safety net: a line that scrolled up but is still on screen can
            # be re-read later; if we already committed this exact text (or a
            # fuller version of it) for this speaker recently, drop it.
            for idx in range(len(self.captions) - 1, recent_start - 1, -1):
                prev = self.captions[idx]
                if prev.speaker != speaker:
                    continue
                if self._norm(prev.text) == norm_new:
                    return
                if self._is_grown_version(text, prev.text) and len(prev.text) >= len(text):
                    return
        self.captions.append(CaptionEntry(speaker=speaker, text=text))

    def _is_teams_page(self) -> bool:
        try:
            page_url = (self.page.url or "").lower()
        except Exception:
            return False
        return "teams.microsoft.com" in page_url or "teams.live.com" in page_url

    async def _read_caption_lines(self) -> list[tuple[str, str]]:
        if self._is_teams_page():
            return await self._read_teams_caption_lines()
        return await self._read_google_meet_caption_lines()

    async def _read_google_meet_caption_lines(self) -> list[tuple[str, str]]:
        """Return [(speaker, text), ...] currently visible in the caption area.

        Primary strategy (robust to Meet's class-name churn): find the
        captions REGION via stable hooks (role="region" whose aria-label
        contains "aption", or the long-lived jsname container), then split it
        into per-speaker rows anchored on each row's avatar, then parse
        "name\\ntext" from its text. The old flat CSS selectors are kept only
        as a last-resort fallback.

        Avatar anchor note: participants WITH a Google profile photo render
        as a real <img>. Participants WITHOUT one (the majority in a large,
        50-100+ person call) get a generated initials avatar, which Meet
        renders as a <div role="img"> — not an <img> tag. Anchoring on <img>
        alone silently drops every such participant's captions entirely,
        which is why only a couple of names ever showed up in a big meeting.
        We anchor on both. We also prefer the avatar's alt/aria-label (the
        full, untruncated name Meet exposes for accessibility) over the
        visible text line, because Meet hides/truncates the visible name
        label in its compact caption layout once a call has many
        participants, while the accessible name attribute stays intact.
        """
        results: list[tuple[str, str]] = []

        try:
            rows = await self.page.evaluate(
                """
                () => {
                    // The naive selector div[role="region"][aria-label*="aption"]
                    // ALSO matches the "Caption settings" dialog (its aria-label
                    // contains "aption" too). When the bot opens that dialog to
                    // pick a language, its menu text (font size, colours, the
                    // whole language list) used to be scraped as "captions" and
                    // poisoned the transcript/summary. So: collect ALL candidate
                    // regions, throw away anything that looks like a settings
                    // surface (contains form controls / menu items), and prefer
                    // the region that actually has avatar rows.
                    const candidates = Array.from(document.querySelectorAll(
                        'div[role="region"][aria-label*="aption"], ' +
                        'div[jsname="dsyhDe"], .a4cQT'
                    ));
                    const isSettingsSurface = (el) => {
                        if (el.closest('[role="dialog"], [role="menu"]')) return true;
                        return !!el.querySelector(
                            'input, select, textarea, [role="menu"], ' +
                            '[role="menuitem"], [role="radio"], [role="tab"], ' +
                            '[role="slider"], [role="listbox"]'
                        );
                    };
                    const AV = 'img, [role="img"]';
                    let region = null;
                    for (const c of candidates) {
                        if (isSettingsSurface(c)) continue;
                        if (c.querySelector(AV)) { region = c; break; }
                        if (!region) region = c;
                    }
                    if (!region) return [];
                    const out = [];
                    const isRealName = (s) => {
                        if (!s) return false;
                        const t = s.trim();
                        if (!t) return false;
                        // Skip generic placeholder alt/aria-label text that
                        // isn't actually a person's name.
                        const generic = /^(profile( photo| picture)?|avatar|photo)$/i;
                        return !generic.test(t);
                    };
                    // Each caption row has an avatar: a real <img> (has a
                    // profile photo) or a <div role="img"> (generated
                    // initials avatar, no photo).
                    //
                    // IMPORTANT: Meet wraps ALL caption rows inside a single
                    // inner container that is the region's only child.
                    // Climbing every avatar up to the region's direct child
                    // therefore lands every speaker on the SAME element, the
                    // rows collapse into one, and with 2+ speakers only the
                    // first name is kept while everyone else's name leaks
                    // into the spoken text. Instead, climb from each avatar
                    // only while the parent still contains exactly ONE
                    // avatar: the resulting element is the largest block
                    // belonging to that speaker alone — a true per-speaker
                    // row, regardless of how deeply Meet nests the DOM.
                    const seen = new Set();
                    region.querySelectorAll(AV).forEach((avatar) => {
                        // Skip avatars nested inside another avatar element.
                        if (avatar.parentElement && avatar.parentElement.closest(AV)) return;
                        let row = avatar;
                        while (
                            row.parentElement &&
                            row.parentElement !== region &&
                            row.parentElement.querySelectorAll(AV).length === 1
                        ) {
                            row = row.parentElement;
                        }
                        if (seen.has(row)) return;
                        seen.add(row);
                        const accessibleName = avatar.getAttribute('alt') ||
                            avatar.getAttribute('aria-label') || '';
                        const lines = (row.innerText || '')
                            .split('\\n').map(s => s.trim()).filter(Boolean);
                        if (isRealName(accessibleName)) {
                            // Full name from the avatar's accessible label;
                            // whatever visible line(s) remain are spoken text.
                            const spoken = lines.filter(l => l !== accessibleName.trim());
                            if (spoken.length > 0) {
                                out.push([accessibleName.trim(), spoken.join(' ')]);
                                return;
                            }
                        }
                        if (lines.length >= 2) {
                            out.push([lines[0], lines.slice(1).join(' ')]);
                        } else if (lines.length === 1) {
                            out.push(['Unknown', lines[0]]);
                        }
                    });
                    // Region exists but no avatar rows found: fall back to
                    // parsing the whole region text once — but ONLY when it
                    // looks like a short spoken line. A wall of lines with no
                    // avatar is a menu/panel (e.g. the language list in the
                    // caption settings), never real captions; scraping it
                    // poisons the transcript and the summary.
                    if (out.length === 0) {
                        const lines = (region.innerText || '')
                            .split('\\n').map(s => s.trim()).filter(Boolean);
                        if (lines.length >= 2 && lines.length <= 4) {
                            out.push([lines[0], lines.slice(1).join(' ')]);
                        } else if (lines.length === 1) {
                            out.push(['Unknown', lines[0]]);
                        }
                    }
                    return out;
                }
                """
            )
            for row in rows or []:
                if isinstance(row, (list, tuple)) and len(row) == 2:
                    speaker, text = str(row[0]).strip(), str(row[1]).strip()
                    if text:
                        results.append((speaker or "Unknown", text))
            if results:
                if not self._region_found_logged:
                    self._region_found_logged = True
                    self.log.info("Captions region located; capturing captions")
                return results
        except Exception as exc:
            self.log.debug("Structured caption read failed: %s", exc)

        # ----- legacy flat-selector fallback ----------------------------
        selectors = [
            'div[aria-label*="Captions"] div',
            'div[jsname][class*="caption"]',
            'div[role="region"][aria-label*="aption"] span',
        ]
        for selector in selectors:
            try:
                handles = await self.page.query_selector_all(selector)
                for h in handles:
                    text = (await h.inner_text()).strip()
                    if text:
                        # Meet sometimes prefixes "Speaker name\nspoken text".
                        if "\n" in text:
                            speaker, _, spoken = text.partition("\n")
                            results.append((speaker.strip(), spoken.strip()))
                        else:
                            results.append(("Unknown", text))
                if results:
                    break
            except Exception:
                continue
        return results

    async def _dump_teams_caption_candidates(self) -> None:
        """Log visible Teams DOM nodes that may contain captions/subtitles."""
        if not self._is_teams_page():
            return
        try:
            candidates = await self.page.evaluate(
                """
                () => {
                    const keywordRe = /(caption|subtitle|transcript|live)/i;
                    const visible = (el) => {
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        return (
                            rect.width > 0 &&
                            rect.height > 0 &&
                            style.visibility !== 'hidden' &&
                            style.display !== 'none'
                        );
                    };
                    const textOf = (el) =>
                        ((el.innerText || el.textContent || '') + '')
                            .replace(/\\s+/g, ' ')
                            .trim();
                    return Array.from(
                        document.querySelectorAll(
                            '[aria-live], [role], [data-tid], [aria-label], [id], div, span'
                        )
                    )
                        .filter((el) => visible(el))
                        .map((el) => ({
                            tag: el.tagName,
                            role: el.getAttribute('role'),
                            ariaLive: el.getAttribute('aria-live'),
                            dataTid: el.getAttribute('data-tid'),
                            ariaLabel: el.getAttribute('aria-label'),
                            id: el.id || null,
                            className: typeof el.className === 'string' ? el.className : null,
                            text: textOf(el),
                        }))
                        .filter((item) => {
                            if (!item.text || item.text.length < 3 || item.text.length > 500) {
                                return false;
                            }
                            const meta = [
                                item.role,
                                item.ariaLive,
                                item.dataTid,
                                item.ariaLabel,
                                item.id,
                                item.className,
                            ]
                                .filter(Boolean)
                                .join(' ');
                            return keywordRe.test(meta) || keywordRe.test(item.text);
                        })
                        .slice(0, 30);
                }
                """
            )
            self._teams_dom_dump_logged = True
            self.log.info("Teams caption DOM candidates: %s", candidates)
        except Exception as exc:
            self.log.debug("Teams caption DOM dump failed: %s", exc)

    async def _read_teams_caption_lines(self) -> list[tuple[str, str]]:
        """Return [(speaker, text), ...] from the Teams live-caption area.

        Teams renders captions in a DOM that is separate from Meet's caption
        region. Keep this logic isolated so Meet selectors stay untouched.
        """
        results: list[tuple[str, str]] = []
        try:
            rows = await self.page.evaluate(
                """
                () => {
                    const out = [];
                    const seen = new Set();
                    const visible = (el) => {
                        if (!el) return false;
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        return (
                            rect.width > 0 &&
                            rect.height > 0 &&
                            style.visibility !== 'hidden' &&
                            style.display !== 'none'
                        );
                    };
                    const textOf = (el) =>
                        ((el?.innerText || el?.textContent || '') + '')
                            .replace(/\\s+/g, ' ')
                            .trim();
                    const looksLikeUiText = (text) => {
                        const lower = text.toLowerCase();
                        return [
                            'captions are on',
                            'live captions',
                            'live transcript',
                            'meeting options',
                            'more actions',
                            'mute',
                            'camera',
                            'chat',
                            'participants',
                        ].some((token) => lower.includes(token));
                    };
                    const push = (speaker, text) => {
                        const cleanText = (text || '').trim();
                        const cleanSpeaker = (speaker || 'Unknown').trim() || 'Unknown';
                        if (!cleanText) return;
                        if (looksLikeUiText(cleanText) && cleanSpeaker === 'Unknown') return;
                        const key = `${cleanSpeaker}\\n${cleanText}`;
                        if (seen.has(key)) return;
                        seen.add(key);
                        out.push([cleanSpeaker, cleanText]);
                    };
                    const findSpeaker = (el) => {
                        const containers = [
                            el,
                            el?.parentElement,
                            el?.closest('[data-tid*="caption" i]'),
                            el?.closest('[data-tid*="subtitle" i]'),
                            el?.closest('[data-tid*="transcript" i]'),
                            el?.closest('.fui-ChatMessageCompact, [class*="ChatMessage"], li, [role="listitem"], [role="row"]'),
                        ].filter(Boolean);
                        const speakerSelectors = [
                            '[data-tid="author"]',
                            '[data-tid*="author" i]',
                            '[data-tid*="speaker" i]',
                            '[data-tid*="name" i]',
                            '[class*="author" i]',
                            '[class*="speaker" i]',
                        ];
                        for (const container of containers) {
                            for (const selector of speakerSelectors) {
                                const node = container.querySelector(selector);
                                const text = textOf(node);
                                if (text && text.length <= 120) {
                                    return text;
                                }
                            }
                        }
                        return 'Unknown';
                    };

                    // First pass: capture explicit caption-text nodes.
                    const directTextSelectors = [
                        '[data-tid="closed-caption-text"]',
                        '[data-tid*="caption-text" i]',
                        '[data-tid*="subtitle-text" i]',
                        '[data-tid*="transcript-text" i]',
                    ];
                    document.querySelectorAll(directTextSelectors.join(', ')).forEach((el) => {
                        if (!visible(el)) return;
                        const text = textOf(el);
                        if (!text || text.length > 500) return;
                        push(findSpeaker(el), text);
                    });

                    // Second pass: inspect visible containers whose attributes
                    // suggest captions/transcripts, including aria-live regions.
                    const containerSelectors = [
                        '[data-tid*="caption" i]',
                        '[data-tid*="subtitle" i]',
                        '[data-tid*="transcript" i]',
                        '[aria-live="polite"]',
                        '[aria-live="assertive"]',
                        '[role="log"]',
                        '[role="status"]',
                    ];
                    document.querySelectorAll(containerSelectors.join(', ')).forEach((el) => {
                        if (!visible(el)) return;
                        const text = textOf(el);
                        if (!text || text.length < 3 || text.length > 500) return;
                        const lines = (el.innerText || '')
                            .split('\\n')
                            .map((line) => line.trim())
                            .filter(Boolean);
                        if (!lines.length) return;
                        let speaker = findSpeaker(el);
                        let spokenLines = lines;
                        if (speaker !== 'Unknown') {
                            spokenLines = lines.filter((line) => line !== speaker);
                        } else if (lines.length >= 2 && lines[0].length <= 120) {
                            speaker = lines[0];
                            spokenLines = lines.slice(1);
                        }
                        const spoken = spokenLines.join(' ').trim();
                        if (spoken && spoken !== speaker) {
                            push(speaker, spoken);
                        }
                    });

                    return out;
                }
                """
            )
            for speaker, text in rows or []:
                if text:
                    results.append((speaker or "Unknown", text))
            if results and not self._region_found_logged:
                self._region_found_logged = True
                self.log.info("Teams captions located; capturing captions")
        except Exception as exc:
            self.log.debug("Teams caption read failed: %s", exc)
        return results
