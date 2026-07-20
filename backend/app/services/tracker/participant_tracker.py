"""Participant tracker.

Polls the Meet UI on an interval, diffs the current participant set against
the previous one, and records join/leave events with timestamps. The result
is a participant timeline plus the set of unique participants and the peak
concurrent count.

The DOM also contains icon ligatures ("more_vert", "frame_person"), tooltips,
and notices ("Others might still see your video") that must NOT be mistaken
for names. The filters below (is_ui_label / is_valid_name) are ported from a
battle-tested denylist and do the heavy lifting of separating real names from
UI noise. They are heuristics — Meet's DOM changes — but catch the vast
majority of junk.
"""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from playwright.async_api import Page

from app.infrastructure.utils.logger import session_logger
from app.infrastructure.utils.models import ParticipantAction, ParticipantEvent


# --------------------------------------------------------------------------- #
# Name filtering (ported from the project's hardened bot logic)
# --------------------------------------------------------------------------- #
# Tile-control labels that contain a participant's name. Group 1 = the name.
_NAME_IN_CONTROL_RE = [
    re.compile(r"^(?:un)?pin\s+(.+?)\s+(?:to|from)\s+your\s+main\s+screen$", re.IGNORECASE),
    re.compile(r"^more\s+(?:options|actions)\s+(?:for\s+)?(.+)$", re.IGNORECASE),
    re.compile(r"^remove\s+(.+?)\s+from\s+the\s+(?:meeting|call)$", re.IGNORECASE),
    re.compile(r"^mute\s+(.+?)(?:'s\s+microphone)?$", re.IGNORECASE),
    # Group tile: "Mamunur Rashid and 1 more" / "X and 3 others"
    re.compile(r"^(.+?)\s+and\s+\d+\s+(?:more|others?)$", re.IGNORECASE),
]

_UI_NOISE_SUBSTRINGS = (
    "multiline",
    "full screen", "fullscreen", "open in new window", "new window",
    "zoom in", "zoom out", "picture in picture", "picture-in-picture",
    "pop out", "pop-out", "minimi", "maximi",
    "reducing noise", "noise cancellation", "background noise", "others may see",
    "might still see", "may see your", "got it", "dismiss", "learn more",
    "has joined", "has left", "is presenting", "turned on", "turned off",
    "caption", "font size", "font color", "auto detect", "meeting is safe",
    "return to home", "rejoin", "no one can join", "by the host",
    "backgrounds and effects", "more options for", "you can't", "remotely",
    # Ported from the legacy bot's battle-tested is_ui_label():
    "noise reduction", "audio enhancement", "audio quality", "mic test",
    "microphone test", "speaker test", "camera test", "connection quality",
    "network quality", "audio processing", "noise suppression",
    "video differently", "in the meeting", "audio settings", "video settings",
    "meeting details", "meeting tools", "meeting info", "call settings",
    "send a reaction", "raise hand", "lower hand", "share screen",
    "stop sharing", "invited or admitted", "hand raised", "hand lowered",
    "in call", "asking to join", "waiting room",
)


def same_person(a: str, b: str) -> bool:
    """True if two labels almost certainly refer to the same participant.

    Google Meet surfaces the same person under several labels at once —
    the People-panel full name, a truncated video-tile overlay, and
    sometimes a name with a trailing student/employee ID ("Sayem Biswas
    162-15-7833"). The legacy bot's fix, ported here: if one label
    contains the other at a word boundary, treat them as ONE person.
    Without this the roster over-counts (e.g. 5 real people shown as 9).
    """
    a = a.strip().lower()
    b = b.strip().lower()
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    # Too short to be a trustworthy substring signal ("md", "al").
    if len(shorter) < 4:
        return False
    return re.search(
        r"(?<!\w)" + re.escape(shorter) + r"(?!\w)", longer
    ) is not None


def merge_variants(names: set[str]) -> set[str]:
    """Collapse label variants of the same person.

    Keeps the FULLEST label ("sujan das" wins over the truncated tile
    overlay "sujan"). Trailing IDs are already stripped by clean_name(),
    so the longest remaining variant is the most complete real name.
    """
    kept: list[str] = []
    for name in sorted(names, key=len, reverse=True):  # longest first wins
        if not any(same_person(name, k) for k in kept):
            kept.append(name)
    return set(kept)

_UI_EXACT = {
    "you", "search", "back", "home", "menu", "close", "open", "mute", "unmute",
    "more", "pin", "unpin", "options", "present", "raise", "hand", "settings",
    "camera", "microphone", "mic", "stop", "leave", "end", "call", "chat",
    "people", "participants", "everyone", "reactions", "effects", "blur",
    "background", "layout", "grid", "recording", "live", "captions", "subtitles",
    "host", "guest", "waiting", "contributors", "details", "tools", "devices",
    "reframe", "info", "apps", "mood", "videocam", "language", "font", "size",
    "color", "colour", "small", "medium", "large", "style", "text", "auto",
    "detect", "ok", "okay", "cancel", "confirm", "yes", "no", "allow", "block",
    "name", "all", "admit", "deny", "view", "hide", "show", "others",
}

_UI_REGEX = [
    re.compile(r"^keep_"), re.compile(r"^frame_"), re.compile(r"_outline$"),
    re.compile(r"_off$"), re.compile(r"_on$"), re.compile(r"^pan_"),
    re.compile(r"more_vert"), re.compile(r"present_to"), re.compile(r"screen_share"),
    re.compile(r"^[a-z_]+_[a-z_]+$"), re.compile(r"\(you\)"), re.compile(r"^\d+$"),
    re.compile(r"^[a-z]+[A-Z]"),  # e.g. "frame_personReframe" / camelCase junk
]


def is_ui_label(text: str) -> bool:
    """True if the text is Google Meet UI chrome rather than a person's name."""
    if not text or not isinstance(text, str):
        return True
    original = text.strip()
    low = original.lower()
    if len(low) < 2:
        return True
    if "\n" in original:
        return True
    if original.isupper() and len(original) > 3:
        return True
    if low in _UI_EXACT:
        return True
    if any(s in low for s in _UI_NOISE_SUBSTRINGS):
        return True
    if text.count("_") >= 1 or text.count("-") > 2:
        return True
    for rx in _UI_REGEX:
        if rx.search(low) or rx.search(original):
            return True
    return False


def is_valid_name(name: str) -> bool:
    """True if the text looks like a real participant name."""
    if not name or not isinstance(name, str):
        return False
    name = name.strip()
    if len(name) < 2 or len(name) > 100:
        return False
    if name.isdigit():
        return False
    if sum(1 for c in name if c.isalpha()) < 2:
        return False
    bad = ("extension", "plugin", "addon", "chrome", "firefox", "grammarly")
    if any(b in name.lower() for b in bad):
        return False
    return True


def clean_name(raw: str) -> Optional[str]:
    """Normalise a raw label into a participant name, or None if it is noise."""
    if not raw:
        return None
    # Meet often duplicates the name across lines ("Alice\nAlice").
    candidate = raw.strip().split("\n")[0].strip()
    # Strip common suffixes.
    candidate = re.sub(r"\s*\((you|host|guest)\)\s*$", "", candidate, flags=re.IGNORECASE).strip()
    # Strip aria prefixes.
    candidate = re.sub(r"^(profile (photo |picture )?of |avatar for )", "", candidate, flags=re.IGNORECASE).strip()
    # Tile-control aria-labels EMBED the person's name ("Pin Nabil Khan to
    # your main screen", "More actions for sayem biswas"). Extract the name
    # instead of letting the whole button label become a fake participant.
    for rx in _NAME_IN_CONTROL_RE:
        m = rx.match(candidate)
        if m:
            candidate = m.group(1).strip()
            break
    # Strip trailing student/employee IDs ("Sayem Biswas 162-15-7833",
    # "Rahim 20241023") so the same person never appears twice — once with
    # and once without the ID.
    candidate = re.sub(r"[\s,·|–—-]*[\d][\d\s./–—-]{3,}$", "", candidate).strip()
    if not candidate or is_ui_label(candidate) or not is_valid_name(candidate):
        return None
    return candidate


class ParticipantTracker:
    """Tracks participant join/leave events for one meeting."""

    POLL_INTERVAL_SECONDS = 5

    def __init__(self, session_id: str, page: Page) -> None:
        self.session_id = session_id
        self.page = page
        self.log = session_logger(__name__, session_id)

        self.events: list[ParticipantEvent] = []
        # DOM-observed present set (drives LEAVE detection only).
        self._current: set[str] = set()
        # Presence from ALL sources (DOM + caption speakers), keyed by
        # lowercase name -> display name. Drives JOIN dedupe, so a person
        # first discovered via captions and later via the DOM (or vice
        # versa) never produces a duplicate JOIN event.
        self._present: dict[str, str] = {}
        self._peak: int = 0
        self._dom_debug_dumped: bool = False
        # When the DOM roster was last successfully read. Used by the session
        # to decide whether the "everyone left" signal is trustworthy.
        self._last_roster_at: Optional[float] = None
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()

    @property
    def unique_participants(self) -> list[str]:
        seen: list[str] = []
        for e in self.events:
            if e.name not in seen:
                seen.append(e.name)
        return seen

    @property
    def peak_count(self) -> int:
        return self._peak

    def add_known_names(self, names: list[str]) -> None:
        """Merge externally-discovered participant names (e.g. caption speakers).

        Used as a fallback: when the DOM-based tracker misses people, the live
        captions still reveal real speaker names. Any name not already seen is
        recorded as a JOIN so it shows up in the participant list and timeline.

        Dedupe is CASE-INSENSITIVE: Meet shows "sayem biswas" in one place and
        "Sayem Biswas" in another; they must count as one person.
        """
        for raw in names:
            if not raw or raw == "Unknown":
                continue
            cleaned = clean_name(raw)
            if not cleaned:
                continue
            # Variant-aware: a caption speaker that is a variant of an
            # already-present person must not create a second participant.
            cleaned = self._canonical(cleaned)
            key = cleaned.lower()
            if key not in self._present:
                self._present[key] = cleaned
                self.events.append(
                    ParticipantEvent(name=cleaned, action=ParticipantAction.JOIN)
                )
        self._peak = max(self._peak, len(self._present))

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name=f"tracker-{self.session_id}")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)
        # Close out everyone still present (from any source) so the timeline
        # is balanced: every JOIN eventually has a matching LEAVE.
        for name in list(self._present.values()):
            self.events.append(ParticipantEvent(name=name, action=ParticipantAction.LEAVE))
        self._present.clear()
        self._current.clear()

    async def _run(self) -> None:
        self.log.info("Participant tracker started")
        # On Teams, this Meet-oriented roster tracker cannot read the roster
        # (different DOM) and its repeated People-panel clicks interfere with
        # the session's own Teams participant counter. Caption speaker names
        # are still folded in by the session, so simply idle here on Teams.
        try:
            page_url = (self.page.url or "").lower()
        except Exception:
            page_url = ""
        if "teams.microsoft.com" in page_url or "teams.live.com" in page_url:
            self.log.info("Teams detected; roster polling disabled (captions supply names)")
            while not self._stop.is_set():
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
            return
        # Try to open the People panel once so list items are available.
        await self._open_people_panel()
        poll_count = 0
        while not self._stop.is_set():
            try:
                # Re-open the People panel if it has closed; people who never
                # speak only ever appear in this list, so it must stay open.
                await self._open_people_panel()
                # Drain Meet's own "X joined/left the meeting" toast
                # notifications first: they are exact (Meet itself announces
                # the person's full name) and they catch anyone who joins and
                # leaves BETWEEN two polls, which a roster snapshot misses.
                await self._install_notification_observer()
                await self._drain_notifications()
                present, panel_read_ok = await self._read_participants()
                poll_count += 1
                self.log.debug(
                    "Poll #%d: PREVIOUS=%s CURRENT=%s",
                    poll_count,
                    sorted(self._current),
                    sorted(present),
                )
                # `present or panel_read_ok`: an empty result only counts as
                # "nobody's here" when the People panel was actually read
                # successfully (panel_read_ok). A genuinely alone bot reads
                # back zero names for real (its own "You" row is filtered),
                # and that MUST still update the roster timestamp/diff below
                # — otherwise the "everyone left" auto-leave can never see a
                # fresh roster and the bot sits in the call forever. When the
                # panel simply couldn't be read at all (Meet UI hiccup),
                # panel_read_ok is False and we correctly skip, falling back
                # to caption speaker names instead.
                if present or panel_read_ok:
                    self._diff_and_record(present)
                else:
                    # Expected when the People panel can't be opened (Meet UI
                    # changes). Not an error: caption speaker names are merged
                    # in by the session and are the primary roster source.
                    self.log.debug(
                        "Poll #%d: People panel empty/unreadable; "
                        "relying on caption speaker names",
                        poll_count,
                    )
            except Exception as exc:
                self.log.debug("Participant poll failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.POLL_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass
        self.log.info("Participant tracker stopped (%d events)", len(self.events))

    # Meet announces join/leave through live regions. These regexes pull the
    # name out of the announcement text; the name always comes first.
    _NOTE_JOIN_RE = [
        re.compile(r"^(.{1,60}?)\s+(?:has\s+)?joined", re.I),
        re.compile(r"^(.{1,60}?)\s+(?:is|are)\s+(?:now\s+)?in\s+(?:the|this)\s+(?:meeting|call)", re.I),
        re.compile(r"^(.{1,60}?)\s+(?:মিটিংয়ে|মিটিং[- ]?এ|কলে)?\s*যোগ\s*দিয়েছেন?"),
    ]
    _NOTE_LEAVE_RE = [
        re.compile(r"^(.{1,60}?)\s+(?:has\s+)?left", re.I),
        re.compile(r"^(.{1,60}?)\s+(?:মিটিং|কল)?\s*(?:ছেড়ে|থেকে)\s*(?:চলে\s*)?(?:গেছেন?|বেরিয়েছেন?)"),
    ]

    async def _install_notification_observer(self) -> None:
        """Attach a MutationObserver to Meet's live/status regions.

        Idempotent: already-observed elements are marked with a data
        attribute; each call only attaches to regions created since the last
        poll. Captured announcement texts pile up in window.__ptrack_notes
        until _drain_notifications() collects them.
        """
        try:
            await self.page.evaluate(
                """
                () => {
                    window.__ptrack_notes = window.__ptrack_notes || [];
                    if (!window.__ptrack_observer) {
                        window.__ptrack_observer = new MutationObserver((muts) => {
                            for (const m of muts) {
                                for (const n of m.addedNodes) {
                                    const t = ((n.innerText !== undefined
                                        ? n.innerText : n.textContent) || '').trim();
                                    if (t && t.length <= 120) {
                                        window.__ptrack_notes.push(t);
                                        if (window.__ptrack_notes.length > 200) {
                                            window.__ptrack_notes.shift();
                                        }
                                    }
                                }
                            }
                        });
                    }
                    document.querySelectorAll(
                        '[aria-live], [role="status"], [role="alert"], [role="log"]'
                    ).forEach((el) => {
                        if (el.dataset.ptrackObserved) return;
                        el.dataset.ptrackObserved = '1';
                        window.__ptrack_observer.observe(
                            el, { childList: true, subtree: true }
                        );
                    });
                }
                """
            )
        except Exception as exc:
            self.log.debug("Notification observer install failed: %s", exc)

    async def _drain_notifications(self) -> None:
        """Collect captured toast texts and turn them into join/leave events."""
        try:
            notes = await self.page.evaluate(
                "() => { const n = window.__ptrack_notes || [];"
                " window.__ptrack_notes = []; return n; }"
            )
        except Exception:
            return
        for raw in notes or []:
            text = str(raw).split("\n")[0].strip()
            if not text:
                continue
            for rx in self._NOTE_JOIN_RE:
                m = rx.match(text)
                if m:
                    name = clean_name(m.group(1))
                    if name:
                        name = self._canonical(name)
                    if name and name.lower() not in self._present:
                        self.log.info("Join notification: %r", name)
                        self.events.append(
                            ParticipantEvent(name=name, action=ParticipantAction.JOIN)
                        )
                        self._present[name.lower()] = name
                        self._peak = max(self._peak, len(self._present))
                    break
            else:
                for rx in self._NOTE_LEAVE_RE:
                    m = rx.match(text)
                    if m:
                        name = clean_name(m.group(1))
                        if name:
                            name = self._canonical(name)
                        if name and name.lower() in self._present:
                            self.log.info("Leave notification: %r", name)
                            self.events.append(
                                ParticipantEvent(name=name, action=ParticipantAction.LEAVE)
                            )
                            self._present.pop(name.lower(), None)
                            self._current = {
                                n for n in self._current if n.lower() != name.lower()
                            }
                        break

    def _canonical(self, name: str) -> str:
        """Map a label to the display name of an already-present person.

        If someone is tracked as "sayem biswas" and a later poll reads the
        variant "Sayem Biswas 162-15-7833" (or a truncated "sayem"), the
        variant must resolve to the SAME person — otherwise every variant
        becomes a phantom join and the count inflates (5 real people
        reported as 9).
        """
        key = name.lower()
        if key in self._present:
            return self._present[key]
        for existing_key, display in self._present.items():
            if same_person(key, existing_key):
                return display
        return name

    def _diff_and_record(self, present: set[str]) -> None:
        import time as _time
        self._last_roster_at = _time.monotonic()
        # Resolve every observed label to its canonical person first, THEN
        # diff — this is what stops variants inflating the count.
        present = {self._canonical(n) for n in present}
        # Case-insensitive diff: the same person must not generate phantom
        # join/leave events just because Meet changed the casing of the name.
        present_lower = {n.lower(): n for n in present}
        current_lower = {n.lower(): n for n in self._current}
        # JOIN is deduped against presence from ALL sources (DOM + captions):
        # a person already added via caption speaker names must not get a
        # second JOIN when the DOM finally shows them.
        joined = [n for k, n in present_lower.items() if k not in self._present]
        # LEAVE is detected only against what the DOM itself previously saw;
        # caption-only names are never marked as "left" just because the DOM
        # cannot see them.
        left = [current_lower[k] for k in current_lower.keys() - present_lower.keys()]
        if joined or left:
            self.log.info("JOINED=%s  LEFT=%s", sorted(joined), sorted(left))
        for name in sorted(joined):
            self.events.append(ParticipantEvent(name=name, action=ParticipantAction.JOIN))
            self._present[name.lower()] = name
        for name in sorted(left):
            self.events.append(ParticipantEvent(name=name, action=ParticipantAction.LEAVE))
            self._present.pop(name.lower(), None)
        self._current = present
        self._peak = max(self._peak, len(self._present))

    @property
    def dom_present_count(self) -> int:
        """Other participants currently shown in the Meet People roster.

        The bot's own "You" row is intentionally filtered out by
        `clean_name()`, so a value of 0 is the trustworthy "only the bot
        remains" case after a successful roster read.
        """
        return len(self._current)

    @property
    def roster_age_seconds(self) -> Optional[float]:
        """Seconds since the DOM roster was last read successfully."""
        if self._last_roster_at is None:
            return None
        import time as _time
        return _time.monotonic() - self._last_roster_at

    async def visible_tile_count(self) -> Optional[int]:
        """How many distinct participant video tiles are on screen.

        A second, independent 'am I alone?' signal: when only the bot
        remains, Meet renders a single tile. Returns None on failure so the
        caller can tell 'could not check' apart from a real count.
        """
        try:
            return await self.page.evaluate(
                """
                () => {
                    const ids = new Set();
                    document.querySelectorAll('[data-participant-id]')
                        .forEach((el) => ids.add(el.getAttribute('data-participant-id')));
                    return ids.size;
                }
                """
            )
        except Exception:
            return None

    # Selectors that uniquely identify the People panel's participant list.
    # These are checked in order of specificity; the first match wins.
    _PEOPLE_PANEL_INDICATORS = [
        # The People panel wrapper — present only when the sidebar is open.
        'div[role="complementary"]',
        # The participant list inside a complementary/sidebar region.
        'div[role="complementary"] div[role="list"]',
        # Google Meet's specific data attribute on the people list container.
        '[data-meeting-participants-list]',
    ]

    async def _open_people_panel(self) -> None:
        """Ensure the People panel is open (idempotent, safe to call each poll).

        Uses panel-level visibility checks rather than generic listitem selectors
        to avoid false positives from unrelated Meet UI elements.
        """
        # Check whether the PEOPLE panel specifically is open. A generic
        # div[role="complementary"] check is not enough: the chat panel,
        # activities panel and host-controls panel all render the same
        # complementary sidebar, in which case the roster is NOT on screen
        # and we must still click the People button. The People panel is the
        # one whose sidebar contains a role="list" with listitems and no
        # chat composer (textarea/input).
        try:
            is_open = await self.page.evaluate(
                """
                () => {
                    const panels = document.querySelectorAll(
                        'div[role="complementary"], [data-meeting-participants-list]'
                    );
                    for (const p of panels) {
                        if (p.querySelector('textarea, input[type="text"]')) continue;
                        if (p.querySelector('[role="list"] [role="listitem"]')) return true;
                        if (p.hasAttribute('data-meeting-participants-list')) return true;
                    }
                    return false;
                }
                """
            )
            if is_open:
                # Panel is open and visible — give DOM a moment to settle
                # after any late-joiner render, then return.
                await self.page.wait_for_timeout(300)
                return
        except Exception:
            pass

        # Panel is not open — try to click the button that opens it.
        # Attempt 1: English aria-labels (fast path).
        selectors = [
            'button[aria-label*="Show everyone"]',
            'button[aria-label*="People"]',
            'button[aria-label*="participant"]',
            'button[aria-label*="Participants"]',
            # Meet sometimes uses a plain icon button with a people tooltip.
            'button[data-tooltip*="People"]',
            'button[data-tooltip*="everyone"]',
        ]
        for selector in selectors:
            try:
                btn = self.page.locator(selector).first
                await btn.wait_for(state="visible", timeout=2000)
                await btn.click()
                # Wait for the panel to render its participant list.
                await self.page.wait_for_timeout(1200)
                self.log.info("Clicked People panel button (%s)", selector)
                return
            except Exception:
                continue

        # Attempt 2: LANGUAGE-INDEPENDENT. If the bot's Google account UI is
        # not English (e.g. Bangla), every aria-label above fails and the
        # panel never opens — which is one way the roster ends up empty.
        # Two hooks that survive UI language: (a) Meet's toolbar icons are
        # material-icon LIGATURES whose text content ("people", "groups",
        # "people_alt") never changes with locale; (b) a case-insensitive
        # regex over all button labels catches localised variants that still
        # contain a recognisable stem.
        try:
            clicked = await self.page.evaluate(
                """
                () => {
                    const buttons = Array.from(
                        document.querySelectorAll('button, [role="button"]')
                    );
                    // (a) material icon ligature inside the button
                    const LIG = new Set(['people', 'people_alt', 'people_outline', 'groups', 'group']);
                    for (const b of buttons) {
                        for (const i of b.querySelectorAll('i')) {
                            const t = (i.textContent || '').trim().toLowerCase();
                            if (LIG.has(t)) { b.click(); return 'ligature:' + t; }
                        }
                    }
                    // (b) case-insensitive label regex (covers e.g. bn/hi UI
                    // strings that keep an English stem, and any casing).
                    // EXCLUDE chat/moderation controls: "Chat with everyone"
                    // and "Let participants send messages" both contain a
                    // matching stem ("everyone" / "participant") but are NOT
                    // the People-panel toggle — clicking them opens nothing
                    // (or silently flips a chat permission), so the roster
                    // never becomes readable and "alone" detection breaks.
                    const rx = /people|everyone|participant|contributor|সবাই|অংশগ্রহণ/i;
                    const EXCLUDE = /chat|message|send a|mic|camera|caption/i;
                    for (const b of buttons) {
                        const label = (b.getAttribute('aria-label') || '') + ' ' +
                                      (b.getAttribute('data-tooltip') || '');
                        if (EXCLUDE.test(label)) continue;
                        if (rx.test(label)) { b.click(); return 'label:' + label.slice(0, 40); }
                    }
                    return null;
                }
                """
            )
            if clicked:
                await self.page.wait_for_timeout(1200)
                self.log.info("Clicked People panel button via JS (%s)", clicked)
                return
        except Exception as exc:
            self.log.debug("JS people-button attempt failed: %s", exc)

        self.log.debug(
            "People panel button not found; caption speaker names will be "
            "used as the participant roster instead"
        )

    async def _read_participants(self) -> tuple[set[str], bool]:
        """Read and clean the current set of participant names from the DOM.

        The People panel's list is the authoritative source because it
        includes everyone present, even people who never speak or turn on
        their camera. Video-tile selectors are only a secondary fallback.

        All selectors are tried and their results merged (no early break) so
        that a single stale/noisy selector never blocks a more specific one.
        Full-name aria-labels ("Profile photo of <Full Name>") are included
        because tile text can be truncated.

        Returns (names, panel_read_ok). `panel_read_ok` is True whenever the
        People panel's listitem list was actually queried and contained at
        least one row — even if every row got filtered out as UI noise. This
        happens for real when the bot is alone: the only row left is its own
        "You" entry, which is intentionally filtered, so `names` is correctly
        empty while the read itself was perfectly valid. Callers MUST treat
        that case as a trustworthy "nobody else is here" signal rather than
        a failed read, otherwise the "everyone left" auto-leave can never
        fire because the roster is never considered fresh.
        """
        names: set[str] = set()
        seen_lower: set[str] = set()
        panel_read_ok = False

        # Primary: structured read of the People panel. Each participant is a
        # role="listitem" whose aria-label is the person's FULL name (Meet
        # sets this for accessibility, and unlike the visible text it is not
        # truncated and contains no mic/camera icon ligatures). Name spans
        # (.zWGUib today) and data-self-name are collected as extra sources.
        # This is what reliably captures people who never speak.
        try:
            result = await self.page.evaluate(
                """
                () => {
                    const out = [];
                    const items = document.querySelectorAll('div[role="list"] [role="listitem"]');
                    items.forEach((li) => {
                            const aria = li.getAttribute('aria-label');
                            if (aria) out.push(aria);
                            li.querySelectorAll('span.zWGUib, [data-self-name]')
                                .forEach((el) => {
                                    out.push(
                                        el.getAttribute('data-self-name') ||
                                        el.textContent || ''
                                    );
                                });
                            // Fallback: first visible text line of the item.
                            if (!aria) {
                                const first = (li.innerText || '')
                                    .split('\\n')[0];
                                if (first) out.push(first);
                            }
                        });
                    return { names: out, item_count: items.length };
                }
                """
            )
            raw_names = result.get("names") if result else []
            # A non-zero listitem count means the People panel genuinely
            # rendered and was read — a trustworthy signal even if every
            # name in it gets filtered out below (the alone-bot case).
            if result and result.get("item_count", 0) > 0:
                panel_read_ok = True
            for raw in raw_names or []:
                cleaned = clean_name(str(raw))
                if cleaned and cleaned.lower() not in seen_lower:
                    names.add(cleaned)
                    seen_lower.add(cleaned.lower())
            if names:
                self.log.debug("People panel structured read: %s", sorted(names))
        except Exception as exc:
            self.log.debug("People panel structured read failed: %s", exc)

        # Ordered from most-specific to least-specific.
        selectors = [
            # Full-name sources ("Profile photo of Sayem Biswas").
            '[aria-label^="Profile photo of"]',
            '[aria-label^="Profile picture of"]',
            # People panel list items (authoritative — includes silent people).
            'div[role="complementary"] div[role="listitem"]',
            'div[role="list"] div[role="listitem"]',
            # Per-participant data attributes / labels.
            '[data-participant-id] [data-self-name]',
            '[data-self-name]',
            '[data-participant-id]',
        ]
        for selector in selectors:
            try:
                handles = await self.page.query_selector_all(selector)
                for h in handles:
                    raw = (
                        await h.get_attribute("data-self-name")
                        or await h.get_attribute("aria-label")
                        or await h.inner_text()
                    )
                    cleaned = clean_name(raw or "")
                    if cleaned and cleaned.lower() not in seen_lower:
                        names.add(cleaned)
                        seen_lower.add(cleaned.lower())
                # Log what this specific selector found for debugging.
                if handles:
                    self.log.debug(
                        "Selector '%s' matched %d elements",
                        selector,
                        len(handles),
                    )
            except Exception as exc:
                self.log.debug("Selector '%s' failed: %s", selector, exc)
                continue

        # Fallback: if People-panel selectors found nothing, try video tiles.
        if not names:
            names = await self._read_from_video_tiles()

        # Collapse label variants of the same person (panel full name vs
        # truncated tile overlay vs name-with-ID) so one human is never
        # counted as two or three participants.
        names = merge_variants(names)

        # Still nothing? Dump a one-time DOM snapshot to the logs so the
        # exact selectors can be adapted to whatever Meet is rendering now
        # (button labels change with the account's UI language, class names
        # churn with releases). This runs at most once per session.
        if not names and not self._dom_debug_dumped:
            self._dom_debug_dumped = True
            await self._dump_dom_debug()

        return names, panel_read_ok

    async def _dump_dom_debug(self) -> None:
        try:
            info = await self.page.evaluate(
                """
                () => {
                    const btns = Array.from(
                        document.querySelectorAll('button, [role="button"]')
                    ).map(b => (b.getAttribute('aria-label') ||
                                b.getAttribute('data-tooltip') || '').trim())
                     .filter(Boolean).slice(0, 30);
                    return {
                        buttons: btns,
                        listitems: document.querySelectorAll('[role="listitem"]').length,
                        participant_ids: document.querySelectorAll('[data-participant-id]').length,
                        self_names: document.querySelectorAll('[data-self-name]').length,
                        complementary: document.querySelectorAll('div[role="complementary"]').length,
                    };
                }
                """
            )
            self.log.info("DOM debug (no participants found): %s", info)
        except Exception as exc:
            self.log.debug("DOM debug dump failed: %s", exc)

    async def _read_from_video_tiles(self) -> set[str]:
        """Last-resort: scrape names from visible video-tile overlays."""
        names: set[str] = set()

        # Structured pass: every video tile carries [data-participant-id].
        # Collect all plausible name strings inside/around each tile
        # (data-self-name, aria-labels, short text lines) and let
        # clean_name() separate real names from UI noise. This works even
        # when class names have churned.
        try:
            raw = await self.page.evaluate(
                """
                () => {
                    const out = [];
                    document.querySelectorAll('[data-participant-id]')
                        .forEach((tile) => {
                            const dsn = tile.getAttribute('data-self-name') ||
                                tile.querySelector('[data-self-name]')?.getAttribute('data-self-name');
                            if (dsn) out.push(dsn);
                            const aria = tile.getAttribute('aria-label');
                            if (aria) out.push(aria);
                            tile.querySelectorAll('[aria-label]').forEach((el) => {
                                out.push(el.getAttribute('aria-label'));
                            });
                            (tile.innerText || '').split('\\n')
                                .map(s => s.trim())
                                .filter(s => s && s.length <= 60)
                                .forEach(s => out.push(s));
                        });
                    return out.slice(0, 200);
                }
                """
            )
            for r in raw or []:
                cleaned = clean_name(str(r))
                if cleaned:
                    names.add(cleaned)
        except Exception as exc:
            self.log.debug("Tile structured read failed: %s", exc)

        tile_selectors = [
            '[data-self-name]',
            '.zs7s8v',  # Google Meet video tile name overlay (class may change).
            'div[role="listitem"]',
        ]
        for selector in tile_selectors:
            try:
                handles = await self.page.query_selector_all(selector)
                for h in handles:
                    raw = (
                        await h.get_attribute("data-self-name")
                        or await h.inner_text()
                    )
                    cleaned = clean_name(raw or "")
                    if cleaned:
                        names.add(cleaned)
            except Exception:
                continue
        if names:
            self.log.debug("Video-tile fallback found: %s", sorted(names))
        return names
