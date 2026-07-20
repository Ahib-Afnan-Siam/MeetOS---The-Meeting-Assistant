# """Playwright-driven Google Meet automation.

# Each session owns its own isolated browser context. That per-session
# isolation is what makes parallel meetings safe: no shared DOM, no cross-talk.

# AUTHENTICATION / "browser may not be secure":
# Google blocks sign-in on browsers it detects as automated. To avoid that,
# this bot supports three connect modes (config.browser_connect_mode):

#   * "persistent" (default): reuse a real Chrome profile that was logged in
#     by hand once. For parallel safety each session runs on its own *copy* of
#     the master profile (a profile dir can only be opened by one Chrome at a
#     time). This is the easy, reliable path.
#   * "cdp": attach to a Chrome you launched yourself with
#     --remote-debugging-port and logged into normally. Most robust, because
#     Google sees a 100% real browser.
#   * "launch": fresh context + storage_state.json. Simplest, but Google often
#     shows the "this browser may not be secure" page, so it is last resort.

# NOTE ON SELECTORS: Google Meet's DOM and aria-labels change frequently and
# can differ by locale. Selectors here are defensive (multiple fallbacks) but
# should be treated as config that needs occasional maintenance.
# """

# from __future__ import annotations

# import asyncio
# import shutil
# import tempfile
# from pathlib import Path
# from typing import Optional

# from playwright.async_api import (
#     Browser,
#     BrowserContext,
#     Page,
#     Playwright,
#     async_playwright,
# )

# from auth.google_auth import has_valid_storage_state, storage_state_path
# from config import get_settings
# from utils.logger import session_logger

# # Removes the most common automation fingerprints before any page script runs.
# _STEALTH_SCRIPT = """
# Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
# Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
# Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
# window.chrome = window.chrome || { runtime: {} };
# """

# _LAUNCH_ARGS = [
#     "--use-fake-ui-for-media-stream",  # auto-accept mic/cam prompts
#     "--disable-blink-features=AutomationControlled",
#     "--no-sandbox",
#     "--disable-dev-shm-usage",
#     "--start-maximized",
# ]


# class PlaywrightBot:
#     """Owns one isolated browser context dedicated to one meeting."""

#     def __init__(self, session_id: str, meet_url: str) -> None:
#         self.session_id = session_id
#         self.meet_url = meet_url
#         self.log = session_logger(__name__, session_id)
#         self._settings = get_settings()

#         self._pw: Optional[Playwright] = None
#         self._browser: Optional[Browser] = None
#         self._context: Optional[BrowserContext] = None
#         self.page: Optional[Page] = None
#         self._temp_profile: Optional[Path] = None

#     async def start(self) -> Page:
#         """Open an authenticated, isolated context and return the page."""
#         self._pw = await async_playwright().start()
#         mode = self._settings.browser_connect_mode
#         self.log.info("Starting browser (mode=%s)", mode)

#         if mode == "cdp":
#             await self._start_cdp()
#         elif mode == "persistent":
#             await self._start_persistent()
#         else:
#             await self._start_launch()

#         await self._context.add_init_script(_STEALTH_SCRIPT)
#         self.page = self._context.pages[0] if self._context.pages else await self._context.new_page()
#         return self.page

#     async def _start_cdp(self) -> None:
#         """Attach to an externally launched, already-logged-in Chrome."""
#         endpoint = self._settings.cdp_endpoint
#         self._browser = await self._pw.chromium.connect_over_cdp(endpoint)
#         if self._browser.contexts:
#             self._context = self._browser.contexts[0]
#         else:
#             self._context = await self._browser.new_context()
#         self.log.info("Attached to external Chrome at %s", endpoint)

#     async def _start_persistent(self) -> None:
#         """Launch a real Chrome on a per-session copy of the master profile."""
#         master = self._settings.chrome_user_data_dir
#         if not master.exists():
#             raise RuntimeError(
#                 f"Chrome profile not found at {master}. Run "
#                 f"`python -m auth.google_auth` once to create and log it in."
#             )
#         self._temp_profile = Path(
#             tempfile.mkdtemp(prefix=f"meet_{self.session_id}_")
#         )
#         shutil.copytree(master, self._temp_profile, dirs_exist_ok=True)

#         self._context = await self._pw.chromium.launch_persistent_context(
#             user_data_dir=str(self._temp_profile),
#             channel=self._settings.browser_channel,
#             headless=self._settings.headless,
#             args=_LAUNCH_ARGS,
#             permissions=["microphone", "camera"],
#             user_agent=self._settings.browser_user_agent,
#             viewport={"width": 1280, "height": 800},
#         )
#         self.log.info("Launched persistent Chrome profile copy")

#     async def _start_launch(self) -> None:
#         """Fresh context + storage_state (least reliable against Google)."""
#         self._browser = await self._pw.chromium.launch(
#             headless=self._settings.headless,
#             channel=self._settings.browser_channel,
#             args=_LAUNCH_ARGS,
#         )
#         state = str(storage_state_path()) if has_valid_storage_state() else None
#         self._context = await self._browser.new_context(
#             storage_state=state,
#             permissions=["microphone", "camera"],
#             user_agent=self._settings.browser_user_agent,
#             viewport={"width": 1280, "height": 800},
#         )

#     async def join(self) -> None:
#         """Navigate to the meeting and click through the join flow."""
#         assert self.page is not None, "start() must be called before join()"
#         page = self.page
#         self.log.info("Navigating to meeting URL")
#         await page.goto(self.meet_url, wait_until="domcontentloaded", timeout=60000)
#         await page.wait_for_timeout(8000)

#         debug_path = Path(tempfile.gettempdir()) / f"meet_debug_{self.session_id}.png"
#         try:
#             await page.screenshot(path=str(debug_path), full_page=True)
#             self.log.info("Debug screenshot saved to %s", debug_path)
#             self.log.info("Page URL: %s", page.url)
#             self.log.info("Page title: %s", await page.title())
#         except Exception as exc:
#             self.log.debug("Debug screenshot failed: %s", exc)

#         page_text = await page.inner_text("body")
#         page_lower = page_text.lower()
#         if "sign in" in page_lower and "join" not in page_lower:
#             raise RuntimeError(
#                 "Google is showing the sign-in screen — persistent profile "
#                 "login may have expired. Re-run `python -m auth.google_auth`."
#             )
#         if "meeting not found" in page_lower or "no longer available" in page_lower:
#             raise RuntimeError(
#                 f"Meeting URL is invalid or the meeting has ended: {self.meet_url}"
#             )

#         # Turn off mic and camera before joining (bot should be silent/invisible).
#         await self._ensure_mic_off()
#         await self._ensure_camera_off()

#         joined = await self._safe_click(
#             [
#                 'button:has-text("Join now")',
#                 'button:has-text("Ask to join")',
#                 'button:has-text("Join")',
#                 'span:has-text("Join now")',
#                 'span:has-text("Ask to join")',
#                 '[role="button"]:has-text("Join now")',
#                 '[role="button"]:has-text("Ask to join")',
#                 '[role="button"]:has-text("Join")',
#                 'button[jsname="Qx7uuf"]',
#                 'button[jsname="r8g1K"]',
#                 'div[jsname="Qx7uuf"]',
#                 'div[jsname="r8g1K"]',
#             ],
#             timeout=self._settings.join_timeout_seconds * 1000,
#         )
#         if not joined:
#             try:
#                 fail_path = (
#                     Path(tempfile.gettempdir())
#                     / f"meet_join_failed_{self.session_id}.png"
#                 )
#                 await page.screenshot(path=str(fail_path), full_page=True)
#                 self.log.error(
#                     "Join button not found. Failure screenshot: %s", fail_path
#                 )
#             except Exception:
#                 pass
#             raise RuntimeError("Could not find a Join button on the Meet page")
#         self.log.info("Join action submitted")

#     async def wait_until_admitted(self, timeout_seconds: int = 120) -> None:
#         """Wait until the host admits the bot from the lobby.

#         After clicking "Ask to join", Meet places the bot in a waiting lobby.
#         This method polls until the in-call UI appears (signalled by the
#         presence of the "Leave call" hang-up button), or until the timeout
#         expires, or until the meeting disappears entirely.

#         Once admitted, mic and camera are forcefully turned off again —
#         Meet sometimes re-enables them on entry.
#         """
#         assert self.page is not None, "start() must be called first"
#         self.log.info("Waiting to be admitted (timeout=%ds)...", timeout_seconds)

#         deadline = asyncio.get_event_loop().time() + timeout_seconds
#         poll_interval = 3

#         while asyncio.get_event_loop().time() < deadline:
#             # Admitted check: "Leave call" button only appears once inside the meeting.
#             try:
#                 el = await self.page.query_selector('[aria-label*="Leave call"]')
#                 if el is not None:
#                     self.log.info("Admitted into the meeting.")
#                     # Meet sometimes re-enables cam/mic on admission — force off again.
#                     await self._ensure_camera_off()
#                     await self._ensure_mic_off()
#                     return
#             except Exception:
#                 pass

#             # Meeting-ended / URL-changed check while still in lobby.
#             try:
#                 page_text = (await self.page.inner_text("body")).lower()
#                 if (
#                     "meeting not found" in page_text
#                     or "no longer available" in page_text
#                     or "you have been removed" in page_text
#                     or "the meeting has ended" in page_text
#                 ):
#                     raise RuntimeError(
#                         "Meeting ended or bot was removed while waiting to be admitted."
#                     )

#                 url = self.page.url or ""
#                 if "meet.google.com" in url:
#                     path = url.split("meet.google.com")[-1].strip("/").split("?")[0]
#                     if not path or path.startswith("_") or path.startswith("lookup"):
#                         raise RuntimeError(
#                             "Redirected away from meeting while waiting to be admitted."
#                         )
#             except RuntimeError:
#                 raise
#             except Exception:
#                 pass

#             await asyncio.sleep(poll_interval)

#         raise RuntimeError(
#             f"Timed out after {timeout_seconds}s waiting to be admitted. "
#             "The host may not have approved the join request."
#         )

#     async def _ensure_camera_off(self) -> None:
#         """Make sure camera is off. Tries button click, then keyboard shortcut.

#         Google Meet's camera toggle has two possible states:
#           - Camera is ON  → button says "Turn off camera"  → we click it
#           - Camera is OFF → button says "Turn on camera"   → already off, skip

#         Falls back to 'e' keyboard shortcut (Meet's built-in camera toggle)
#         if the button is not found.
#         """
#         assert self.page is not None

#         # Check if camera is currently ON (button offers to turn it off).
#         try:
#             el = await self.page.query_selector(
#                 '[aria-label*="Turn off camera"], [aria-label*="turn off camera"]'
#             )
#             if el is None:
#                 # Camera already off — nothing to do.
#                 self.log.debug("Camera already off")
#                 return
#         except Exception:
#             return

#         # Camera is on — click the button to turn it off.
#         clicked = await self._safe_click(
#             [
#                 '[aria-label*="Turn off camera"]',
#                 'button[aria-label*="camera"]',
#                 'div[role="button"][aria-label*="camera"]',
#                 '[data-tooltip*="camera"]',
#             ],
#             timeout=5000,
#         )

#         if not clicked:
#             # Fallback: 'e' is Google Meet's keyboard shortcut for camera toggle.
#             try:
#                 await self.page.keyboard.press("e")
#                 await self.page.wait_for_timeout(800)
#                 self.log.debug("Camera toggled via keyboard shortcut 'e'")
#             except Exception as exc:
#                 self.log.debug("Camera keyboard shortcut failed: %s", exc)
#             return

#         # Verify camera is now off.
#         await self.page.wait_for_timeout(500)
#         try:
#             still_on = await self.page.query_selector(
#                 '[aria-label*="Turn off camera"]'
#             )
#             if still_on:
#                 self.log.warning("Camera may still be on after click attempt")
#             else:
#                 self.log.info("Camera confirmed off")
#         except Exception:
#             pass

#     async def _ensure_mic_off(self) -> None:
#         """Make sure microphone is off. Tries button click, then keyboard shortcut.

#         Same logic as _ensure_camera_off but for the microphone.
#         Keyboard fallback is 'd' (Meet's built-in mic toggle).
#         """
#         assert self.page is not None

#         try:
#             el = await self.page.query_selector(
#                 '[aria-label*="Turn off microphone"], [aria-label*="turn off microphone"]'
#             )
#             if el is None:
#                 self.log.debug("Microphone already off")
#                 return
#         except Exception:
#             return

#         clicked = await self._safe_click(
#             [
#                 '[aria-label*="Turn off microphone"]',
#                 'button[aria-label*="microphone"]',
#                 'div[role="button"][aria-label*="microphone"]',
#                 '[data-tooltip*="microphone"]',
#             ],
#             timeout=5000,
#         )

#         if not clicked:
#             try:
#                 await self.page.keyboard.press("d")
#                 await self.page.wait_for_timeout(800)
#                 self.log.debug("Mic toggled via keyboard shortcut 'd'")
#             except Exception as exc:
#                 self.log.debug("Mic keyboard shortcut failed: %s", exc)
#             return

#         await self.page.wait_for_timeout(500)
#         try:
#             still_on = await self.page.query_selector(
#                 '[aria-label*="Turn off microphone"]'
#             )
#             if still_on:
#                 self.log.warning("Microphone may still be on after click attempt")
#             else:
#                 self.log.info("Microphone confirmed off")
#         except Exception:
#             pass

#     async def turn_on_captions(self) -> None:
#         """Enable live captions so the caption listener has data to read.

#         Strategy: click the captions toggle, then VERIFY it worked (the
#         button flips to "Turn off captions"). If clicking failed — Meet
#         frequently renames/moves this button — fall back to the keyboard
#         shortcut "c", which toggles captions and is far more stable.
#         """
#         assert self.page is not None
#         await self._safe_click(
#             [
#                 'button[aria-label*="Turn on captions"]',
#                 '[aria-label*="Turn on captions"]',
#                 'button[aria-label*="captions"]',
#             ],
#             timeout=8000,
#         )
#         if await self._captions_enabled():
#             self.log.info("Captions enabled (button)")
#             return
#         try:
#             await self.page.keyboard.press("c")
#             await self.page.wait_for_timeout(1500)
#         except Exception as exc:
#             self.log.debug("Caption shortcut press failed: %s", exc)
#         if await self._captions_enabled():
#             self.log.info("Captions enabled (keyboard shortcut)")
#         else:
#             self.log.warning(
#                 "Could not verify captions are ON — caption capture may be empty"
#             )

#     async def _captions_enabled(self) -> bool:
#         """True if the toggle now reads 'Turn off captions' (captions are ON)."""
#         if self.page is None:
#             return False
#         try:
#             el = await self.page.query_selector('[aria-label*="Turn off captions"]')
#             return el is not None
#         except Exception:
#             return False

#     async def leave(self) -> None:
#         """Click the hang-up button to leave the call gracefully."""
#         if self.page is None:
#             return
#         await self._safe_click(
#             [
#                 '[aria-label*="Leave call"]',
#                 'button[aria-label*="Leave call"]',
#             ],
#             timeout=5000,
#         )
#         self.log.info("Left the meeting")

#     async def is_still_in_call(self) -> bool:
#         """Are we still in the call?

#         Returns False when the meeting has ended (host ended it, we were
#         removed, or we left). Detection combines several signals because the
#         "Leave call" button alone is unreliable on the post-call screen:
#           1. The URL leaves the active meeting path (becomes home/lookup/_meet).
#           2. A "Return to home screen" / "Rejoin" button appears.
#           3. The "Leave call" hang-up control is gone.
#         """
#         if self.page is None:
#             return False
#         try:
#             url = self.page.url or ""
#             if "meet.google.com" in url:
#                 path = url.split("meet.google.com")[-1].strip("/").split("?")[0]
#                 if not path or path.startswith("_") or path.startswith("lookup"):
#                     return False

#             ended = await self.page.evaluate(
#                 """
#                 () => {
#                     const txt = (document.body.innerText || '').toLowerCase();
#                     if (txt.includes('return to home screen') ||
#                         txt.includes('you left the meeting') ||
#                         txt.includes('the meeting has ended') ||
#                         txt.includes('you have been removed')) return true;
#                     const rejoin = document.querySelector(
#                         '[aria-label*="Rejoin"], button[jsname*="rejoin"]'
#                     );
#                     return !!(rejoin && rejoin.offsetParent !== null);
#                 }
#                 """
#             )
#             if ended:
#                 return False

#             el = await self.page.query_selector('[aria-label*="Leave call"]')
#             return el is not None
#         except Exception:
#             return False

#     async def stop(self) -> None:
#         """Tear down the context/browser and remove the temp profile copy."""
#         try:
#             if self._context is not None:
#                 await self._context.close()
#             if self._browser is not None and self._settings.browser_connect_mode != "cdp":
#                 await self._browser.close()
#             if self._pw is not None:
#                 await self._pw.stop()
#         finally:
#             if self._temp_profile and self._temp_profile.exists():
#                 shutil.rmtree(self._temp_profile, ignore_errors=True)
#             self.page = None
#             self.log.info("Browser context stopped")

#     async def _safe_click(self, selectors: list[str], timeout: int) -> bool:
#         """Try a list of selectors; click the first that appears.

#         Two-phase approach to handle Google Meet's delayed React renders:
#           Phase 1 — normal Playwright wait-for-visible + click (fast path).
#           Phase 2 — retry loop that checks element *existence* (not visibility)
#                     and force-clicks. Catches buttons that are in the DOM but
#                     still animating, temporarily detached, or behind an overlay
#                     that Playwright's visibility heuristic rejects.

#         Never raises.
#         """
#         assert self.page is not None

#         per_selector = max(800, timeout // max(1, len(selectors)))
#         for selector in selectors:
#             try:
#                 locator = self.page.locator(selector).first
#                 await locator.wait_for(state="visible", timeout=per_selector)
#                 await locator.click()
#                 self.log.debug("Clicked (phase 1): %s", selector)
#                 return True
#             except Exception:
#                 continue

#         self.log.debug(
#             "Phase 1 missed all selectors; retrying with force-click (%d ms budget)",
#             timeout,
#         )
#         deadline = asyncio.get_event_loop().time() + (timeout / 1000)
#         retry_interval = 1.0

#         while asyncio.get_event_loop().time() < deadline:
#             for selector in selectors:
#                 try:
#                     locator = self.page.locator(selector)
#                     count = await locator.count()
#                     if count == 0:
#                         continue
#                     await locator.first.click(timeout=2000, force=True)
#                     self.log.debug("Clicked (phase 2, force): %s", selector)
#                     return True
#                 except Exception:
#                     continue
#             try:
#                 await asyncio.sleep(retry_interval)
#             except asyncio.CancelledError:
#                 break

#         return False


###############################################################################################################################################################################################################################


"""Playwright-driven Google Meet / Microsoft Teams automation.

Each session owns its own isolated browser context. That per-session
isolation is what makes parallel meetings safe: no shared DOM, no cross-talk.

AUTHENTICATION / "browser may not be secure":
Google blocks sign-in on browsers it detects as automated. To avoid that,
this bot supports three connect modes (config.browser_connect_mode):

  * "persistent" (default): reuse a real Chrome profile that was logged in
    by hand once. For parallel safety each session runs on its own *copy* of
    the master profile (a profile dir can only be opened by one Chrome at a
    time). This is the easy, reliable path.
  * "cdp": attach to a Chrome you launched yourself with
    --remote-debugging-port and logged into normally. Most robust, because
    Google sees a 100% real browser.
  * "launch": fresh context + storage_state.json. Simplest, but Google often
    shows the "this browser may not be secure" page, so it is last resort.

PLATFORM DETECTION:
The bot detects whether `meet_url` points to Google Meet
(meet.google.com) or Microsoft Teams (teams.microsoft.com /
teams.live.com) and switches to the matching selector set + join flow.
Teams always opens the "Continue on this browser" web-client link first
and joins as a guest (no Microsoft sign-in needed) — name entry is the
key extra step Meet doesn't have.

NOTE ON SELECTORS: Both Google Meet's and Microsoft Teams' DOM and
aria-labels change frequently and can differ by locale. Selectors here are
defensive (multiple fallbacks) but should be treated as config that needs
occasional maintenance.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)

from app.infrastructure.auth.google_auth import has_valid_storage_state, storage_state_path
from app.infrastructure.config import get_settings
from app.infrastructure.utils.logger import session_logger

# Removes the most common automation fingerprints before any page script runs.
_STEALTH_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['bn-BD', 'bn', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
window.chrome = window.chrome || { runtime: {} };
"""

_LAUNCH_ARGS = [
    "--use-fake-ui-for-media-stream",  # auto-accept mic/cam prompts
    "--use-fake-device-for-media-stream",  # provide a dummy mic/camera so Teams sees a device
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--start-maximized",
]

# Display name the bot types into Teams' "Type your name" guest box.
_TEAMS_BOT_NAME = "Meeting Assistance"


def _detect_platform(url: str) -> str:
    """Return "teams", "meet", or "unknown" based on the meeting URL host."""
    lowered = url.lower()
    if "teams.microsoft.com" in lowered or "teams.live.com" in lowered:
        return "teams"
    if "meet.google.com" in lowered:
        return "meet"
    return "unknown"


class PlaywrightBot:
    """Owns one isolated browser context dedicated to one meeting."""

    def __init__(self, session_id: str, meet_url: str) -> None:
        self.session_id = session_id
        self.log = session_logger(__name__, session_id)
        # Clean the URL by stripping only whitespace and control/invisible
        # characters, while preserving every meaningful URL character. Teams
        # meeting links carry a passcode in the query string (e.g. "?p=ABC123")
        # that must survive intact; a character-whitelist approach previously
        # dropped the "?" and broke the link, so we now remove only genuinely
        # invalid characters (spaces, tabs, newlines, zero-width junk).
        import unicodedata

        raw = (meet_url or "").strip()
        cleaned_chars = []
        for c in raw:
            # Drop ASCII whitespace/control chars and any Unicode separator or
            # "other" (control/format) category — this catches zero-width and
            # non-breaking spaces that can sneak in via copy/paste.
            if c.isspace():
                continue
            category = unicodedata.category(c)
            if category.startswith("C") or category.startswith("Z"):
                continue
            cleaned_chars.append(c)
        cleaned_url = "".join(cleaned_chars)
        self.log.info("Cleaned meet_url: %r", cleaned_url)
        self.meet_url = cleaned_url
        self.platform = _detect_platform(cleaned_url)
        self._settings = get_settings()

        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._temp_profile: Optional[Path] = None

    async def start(self) -> Page:
        """Open an authenticated, isolated context and return the page."""
        self._pw = await async_playwright().start()
        mode = self._settings.browser_connect_mode
        self.log.info("Starting browser (mode=%s, platform=%s)", mode, self.platform)

        if mode == "cdp":
            await self._start_cdp()
        elif mode == "persistent":
            await self._start_persistent()
        else:
            await self._start_launch()

        await self._context.add_init_script(_STEALTH_SCRIPT)
        self.page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        return self.page

    async def _start_cdp(self) -> None:
        """Attach to an externally launched, already-logged-in Chrome."""
        endpoint = self._settings.cdp_endpoint
        self._browser = await self._pw.chromium.connect_over_cdp(endpoint)
        if self._browser.contexts:
            self._context = self._browser.contexts[0]
        else:
            self._context = await self._browser.new_context()
        self.log.info("Attached to external Chrome at %s", endpoint)

    async def _start_persistent(self) -> None:
        """Launch a real Chrome on a per-session copy of the master profile."""
        master = self._settings.chrome_user_data_dir
        if not master.exists():
            raise RuntimeError(
                f"Chrome profile not found at {master}. Run "
                f"`python -m backend.infrastructure.auth.google_auth` once to create and log it in."
            )
        self._temp_profile = Path(
            tempfile.mkdtemp(prefix=f"meet_{self.session_id}_")
        )
        
        # Ignore cache, lock files, and other problematic files that cause permission errors
        def ignore_chrome_files(dirpath, filenames):
            ignored = set()
            # Normalise: real dir names are "GPUCache", "DawnGraphiteCache"
            # (no spaces), so strip spaces before matching — the old spaced
            # names never matched and the caches got copied (and locked).
            dirname = Path(dirpath).name.lower().replace(" ", "")

            # Skip every cache-type dir and tab-session dir (none are needed
            # to stay logged in; they are the ones Chrome keeps locked).
            if "cache" in dirname or dirname in {"browsermetrics", "sessions", "crashpaddatabase"}:
                ignored.update(filenames)
                return ignored

            # Ignore lock files and temporary files
            for filename in filenames:
                lower = filename.lower()
                if (
                    "lock" in lower
                    or lower.endswith(".tmp")
                    or lower.endswith(".pma")
                    or lower.endswith("-journal")
                    or lower.endswith("-wal")
                    or "singleton" in lower
                    or "crashpad" in lower
                ):
                    ignored.add(filename)
            return ignored

        try:
            shutil.copytree(master, self._temp_profile, dirs_exist_ok=True, ignore=ignore_chrome_files)
        except shutil.Error as exc:
            # copytree copies everything it can and reports the rest. A running
            # Chrome locks files; tolerate locked NON-essential files (caches,
            # sessions) but fail clearly if an auth-critical file could not be
            # copied — without cookies the bot would not be logged in.
            essential = ("cookies", "login data", "web data")
            blocked = [src for (src, _dst, _err) in exc.args[0]]
            critical = [p for p in blocked if any(k in p.lower() for k in essential)]
            if critical:
                raise RuntimeError(
                    "Could not copy the Chrome profile — it is in use. Close ALL "
                    "Chrome windows using this profile (Task Manager -> end every "
                    "chrome.exe) and run again. Locked auth files: "
                    + ", ".join(critical[:3])
                ) from exc
            self.log.warning(
                "Ignored %d locked non-essential profile files (caches/sessions)",
                len(blocked),
            )

        self._context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self._temp_profile),
            channel=self._settings.browser_channel,
            headless=self._settings.headless,
            args=_LAUNCH_ARGS,
            permissions=["microphone", "camera"],
            user_agent=self._settings.browser_user_agent,
            viewport={"width": 1280, "height": 800},
            locale=self._settings.browser_locale,
        )
        self.log.info("Launched persistent Chrome profile copy")

    async def _start_launch(self) -> None:
        """Fresh context + storage_state (least reliable against Google)."""
        self._browser = await self._pw.chromium.launch(
            headless=self._settings.headless,
            channel=self._settings.browser_channel,
            args=_LAUNCH_ARGS,
        )
        state = str(storage_state_path()) if has_valid_storage_state() else None
        self._context = await self._browser.new_context(
            storage_state=state,
            permissions=["microphone", "camera"],
            user_agent=self._settings.browser_user_agent,
            viewport={"width": 1280, "height": 800},
            locale=self._settings.browser_locale,
        )

    async def join(self) -> None:
        """Navigate to the meeting and click through the join flow.

        Dispatches to platform-specific logic based on `self.platform`,
        detected from the URL in __init__.
        """
        assert self.page is not None, "start() must be called before join()"
        page = self.page
        self.log.info("Navigating to meeting URL (platform=%s)", self.platform)
        await page.goto(self.meet_url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(8000)

        debug_path = Path(tempfile.gettempdir()) / f"meet_debug_{self.session_id}.png"
        try:
            await page.screenshot(path=str(debug_path), full_page=True)
            self.log.info("Debug screenshot saved to %s", debug_path)
            self.log.info("Page URL: %s", page.url)
            self.log.info("Page title: %s", await page.title())
        except Exception as exc:
            self.log.debug("Debug screenshot failed: %s", exc)

        if self.platform == "teams":
            await self._join_teams()
        else:
            await self._join_meet()

    async def _join_meet(self) -> None:
        """Google Meet join flow (original logic, unchanged)."""
        page = self.page
        assert page is not None

        page_text = await page.inner_text("body")
        page_lower = page_text.lower()
        if "sign in" in page_lower and "join" not in page_lower:
            raise RuntimeError(
                "Google is showing the sign-in screen — persistent profile "
                "login may have expired. Re-run `python -m auth.google_auth`."
            )
        if "meeting not found" in page_lower or "no longer available" in page_lower:
            raise RuntimeError(
                f"Meeting URL is invalid or the meeting has ended: {self.meet_url}"
            )

        # Turn off mic and camera before joining (bot should be silent/invisible).
        await self._ensure_mic_off()
        await self._ensure_camera_off()

        joined = await self._safe_click(
            [
                'button:has-text("Join now")',
                'button:has-text("Ask to join")',
                'button:has-text("Join")',
                'span:has-text("Join now")',
                'span:has-text("Ask to join")',
                '[role="button"]:has-text("Join now")',
                '[role="button"]:has-text("Ask to join")',
                '[role="button"]:has-text("Join")',
                'button[jsname="Qx7uuf"]',
                'button[jsname="r8g1K"]',
                'div[jsname="Qx7uuf"]',
                'div[jsname="r8g1K"]',
            ],
            timeout=self._settings.join_timeout_seconds * 1000,
        )
        if not joined:
            try:
                fail_path = (
                    Path(tempfile.gettempdir())
                    / f"meet_join_failed_{self.session_id}.png"
                )
                await page.screenshot(path=str(fail_path), full_page=True)
                self.log.error(
                    "Join button not found. Failure screenshot: %s", fail_path
                )
            except Exception:
                pass
            raise RuntimeError("Could not find a Join button on the Meet page")
        self.log.info("Join action submitted")

    async def _join_teams(self) -> None:
        """Microsoft Teams join flow.

        Teams meeting links land on a launcher/landing page first, offering
        a choice between "Open Microsoft Teams" (desktop app) and "Continue
        on this browser" (web client). We must pick the browser option, then
        Teams asks for a display name (guest join — no sign-in), then shows
        a pre-join lobby screen with its own mic/camera toggles before the
        actual "Join now" button.

        Step order:
          1. Click "Continue on this browser" (if the launcher page appears).
          2. Dismiss any "Continue without audio/video" or permission popups.
          3. Type the bot's display name into the guest name field.
          4. Turn mic + camera off on the pre-join screen.
          5. Click "Join now" (enters the lobby if a waiting room is enabled).
        """
        page = self.page
        assert page is not None

        page_text = await page.inner_text("body")
        page_lower = page_text.lower()
        if "meeting not found" in page_lower or "no longer available" in page_lower or "link is invalid" in page_lower:
            raise RuntimeError(
                f"Meeting URL is invalid or the meeting has ended: {self.meet_url}"
            )

        # Step 0: launcher bypass. Newer Teams meeting links land on
        # launcher.html which embeds the real web-client path inside its
        # "url=" query parameter. Navigating straight to that inner URL skips
        # the "Open app / Continue on browser" chooser entirely, which the
        # older button-click approach can no longer find reliably.
        if "/dl/launcher/launcher.html" in (page.url or ""):
            from urllib.parse import urlparse, parse_qs, unquote
            try:
                qs = parse_qs(urlparse(page.url).query)
                inner = qs.get("url", [""])[0]
                if inner:
                    base = (
                        "https://teams.live.com"
                        if "teams.live.com" in (page.url or "")
                        else "https://teams.microsoft.com"
                    )
                    target_url = base + unquote(inner)
                    self.log.info("Bypassing Teams launcher -> %s", target_url)
                    await page.goto(target_url, wait_until="domcontentloaded")
                    await page.wait_for_timeout(4000)
            except Exception as exc:
                self.log.warning("Teams launcher bypass failed: %s", exc)

        # Step 1: launcher page -> force web client (fallback for older layouts).
        await self._safe_click(
            [
                'a:has-text("Continue on this browser")',
                'button:has-text("Continue on this browser")',
                'a:has-text("use the web app instead")',
                'a:has-text("Join on the web instead")',
                '[data-tid="joinOnWeb"]',
                '#joinOnWeb',
            ],
            timeout=15000,
        )
        await page.wait_for_timeout(3000)

        # Some landing pages nest the web client in an iframe; if so, work
        # inside that frame for the remaining steps.
        target = page
        try:
            for frame in page.frames:
                if "teams" in (frame.url or "").lower() and frame != page.main_frame:
                    # Only switch if the frame actually has the name input.
                    if await frame.query_selector('input[data-tid="prejoin-display-name-input"], input[placeholder*="name" i]'):
                        target = frame
                        break
        except Exception:
            pass

        # Step 2: dismiss "Continue without audio/video" style permission popups.
        await self._safe_click_on(
            target,
            [
                'button:has-text("Continue without audio or video")',
                'button:has-text("Continue without audio")',
                'button:has-text("Dismiss")',
                'button[aria-label*="Dismiss"]',
            ],
            timeout=5000,
        )

        # Step 3: type display name (guest join, no Microsoft login needed).
        name_filled = False
        for selector in [
            'input[data-tid="prejoin-display-name-input"]',
            'input[placeholder*="Type your name" i]',
            'input[aria-label*="Type your name" i]',
            'input[placeholder*="Enter name" i]',
        ]:
            try:
                locator = target.locator(selector).first
                await locator.wait_for(state="visible", timeout=8000)
                await locator.fill(_TEAMS_BOT_NAME)
                name_filled = True
                self.log.info("Filled Teams guest name field")
                break
            except Exception:
                continue
        if not name_filled:
            self.log.debug("Teams name field not found — may already be authenticated")

        # Step 4: ensure mic/camera off on the pre-join screen.
        await self._ensure_teams_av_off(target)

        # Step 5: click the final "Join now" button.
        joined = await self._click_teams_join_now(target)
        if not joined:
            try:
                fail_path = (
                    Path(tempfile.gettempdir())
                    / f"teams_join_failed_{self.session_id}.png"
                )
                await page.screenshot(path=str(fail_path), full_page=True)
                self.log.error(
                    "Teams 'Join now' button not found. Failure screenshot: %s",
                    fail_path,
                )
            except Exception:
                pass
            raise RuntimeError("Could not click the real Teams Join now button")
        self.log.info("Teams join action submitted")
        await self._verify_teams_join_request_sent(target)

    async def _click_teams_join_now(self, target) -> bool:
        """Click the real enabled Teams "Join now" button."""
        selectors = [
            'button[data-tid="prejoin-join-button"]:not([disabled])',
            'button:has-text("Join now"):not([disabled])',
            '[role="button"]:has-text("Join now")',
            'button:has-text("Join meeting"):not([disabled])',
        ]

        for selector in selectors:
            try:
                locator = target.locator(selector).last
                await locator.wait_for(state="visible", timeout=5000)
                await locator.scroll_into_view_if_needed()
                await locator.click(timeout=5000, force=True)
                self.log.info("Clicked Teams Join button: %s", selector)
                return True
            except Exception:
                continue

        try:
            clicked = await target.evaluate(
                """
                () => {
                    const visible = (el) => {
                        const rect = el.getBoundingClientRect();
                        const style = getComputedStyle(el);
                        return rect.width > 0 &&
                            rect.height > 0 &&
                            style.visibility !== 'hidden' &&
                            style.display !== 'none';
                    };

                    const buttons = [...document.querySelectorAll('button, [role="button"]')];

                    for (const btn of buttons) {
                        const text = (
                            btn.innerText ||
                            btn.getAttribute('aria-label') ||
                            ''
                        ).toLowerCase();
                        const disabled = btn.disabled || btn.getAttribute('aria-disabled') === 'true';

                        if (!disabled && visible(btn) &&
                            (text.includes('join now') || text.includes('join meeting'))) {
                            btn.click();
                            return true;
                        }
                    }

                    return false;
                }
                """
            )
            if clicked:
                self.log.info("Clicked Teams Join button using JS fallback")
                return True
        except Exception as exc:
            self.log.warning("Teams JS Join click failed: %s", exc)

        return False

    async def _teams_join_state(self, target) -> str:
        """Return `prejoin`, `lobby`, `in_call`, `ended`, or `unknown`."""
        try:
            return await target.evaluate(
                """
                () => {
                    const text = (document.body.innerText || '').toLowerCase();
                    const has = (...items) => items.some((item) => text.includes(item));

                    if (has(
                        'you left the meeting',
                        'meeting ended',
                        'call ended',
                        'you have been removed'
                    )) {
                        return 'ended';
                    }

                    if (document.querySelector(
                        '[aria-label*="Leave"], #hangup-button, [data-tid="hangup-leave-btn"]'
                    )) {
                        return 'in_call';
                    }

                    if (has(
                        'someone in the meeting should let you in',
                        'when someone lets you in',
                        'waiting for someone to let you in',
                        'you are in the lobby',
                        'you’re in the lobby',
                        'you will join when someone lets you in',
                        'we will let people know you are waiting',
                        'we’ll let people know you’re waiting'
                    )) {
                        return 'lobby';
                    }

                    if (
                        document.querySelector('input[data-tid="prejoin-display-name-input"]') ||
                        document.querySelector('button[data-tid="prejoin-join-button"]') ||
                        has('type your name', 'join now', 'video options')
                    ) {
                        return 'prejoin';
                    }

                    return 'unknown';
                }
                """
            )
        except Exception as exc:
            self.log.warning("Teams join-state check failed: %s", exc)
            return "unknown"

    async def _verify_teams_join_request_sent(self, target) -> None:
        """Verify the Join click actually moved Teams out of pre-join."""
        page = self.page
        assert page is not None

        for attempt in range(1, 8):
            state = await self._teams_join_state(target)

            if state in ("lobby", "in_call"):
                self.log.info("Teams join request confirmed: state=%s", state)
                return

            if state == "ended":
                raise RuntimeError(
                    "Teams ended the join flow before reaching the lobby or call."
                )

            if state == "prejoin":
                self.log.warning(
                    "Teams still on pre-join screen after Join click; retrying Join now (%d/7)",
                    attempt,
                )
                await self._click_teams_join_now(target)
                await page.wait_for_timeout(2500)
                continue

            self.log.info(
                "Teams join state unclear after Join click; waiting (%d/7)",
                attempt,
            )
            await page.wait_for_timeout(2500)

        fail_path = Path(tempfile.gettempdir()) / f"teams_join_not_sent_{self.session_id}.png"
        try:
            await page.screenshot(path=str(fail_path), full_page=True)
            self.log.error("Teams join request was not sent. Screenshot: %s", fail_path)
        except Exception:
            pass

        raise RuntimeError(
            "Teams Join Now did not leave the pre-join screen. "
            "The host will not receive an approval request until this succeeds."
        )

    async def _ensure_teams_av_off(self, target) -> None:
        """Turn off mic/camera, if currently on (Teams pre-join or in-call).

        Two distinct UI patterns observed in practice:

        Pre-join screen (teams.live.com anonymous launcher):
          - Camera and mic/mute are <input type="checkbox"> "switch" controls,
            identified via data-tid="toggle-video" / data-tid="toggle-mute".
            State lives in the `checked` property, NOT aria-pressed. ON means
            checked=true; we must uncheck (click) to turn it off.

        In-call screen:
          - id="video-button" with aria-label "Turn camera off" (camera ON)
            vs "Turn camera on" (camera OFF).
          - id="mic-button" with aria-label "Mute mic" (mic ON / unmuted)
            vs "Unmute mic" (mic OFF / muted).
          Note the label describes the ACTION the button performs, not the
          current state — "Turn camera off" / "Mute mic" means the
          camera/mic is currently ON and clicking will turn it off.

        Each check clicks then re-evaluates to confirm the off-state was
        reached, retrying a few times since Teams can be slow to update.
        """
        await self._dump_av_controls(target)

        # --- Phase 1: pre-join checkbox switches -------------------------
        for kind, tid in (("camera", "toggle-video"), ("microphone", "toggle-mute")):
            selector = f'input[type="checkbox"][data-tid="{tid}"]'
            try:
                el = await target.query_selector(selector)
                if el is None:
                    continue  # not on the pre-join screen
                for attempt in range(3):
                    is_checked = await el.is_checked()
                    if not is_checked:
                        self.log.info("Teams %s (pre-join switch) confirmed off", kind)
                        break
                    await el.click()
                    await target.wait_for_timeout(500) if hasattr(target, "wait_for_timeout") else None
                else:
                    self.log.warning(
                        "Could not uncheck Teams %s pre-join switch after retries", kind
                    )
            except Exception as exc:
                self.log.info("Teams %s pre-join switch check failed: %s", kind, exc)

        # --- Phase 2: in-call buttons -------------------------------------
        checks = (
            ("camera", "Turn camera off", "Turn camera on", "#video-button"),
            ("microphone", "Mute mic", "Unmute mic", "#mic-button"),
        )
        for kind, on_label, off_label, button_id in checks:
            confirmed_off = False
            for attempt in range(3):
                try:
                    el = await target.query_selector(f'{button_id}[aria-label="{on_label}"]')
                    if el is None:
                        already_off = await target.query_selector(
                            f'{button_id}[aria-label="{off_label}"]'
                        )
                        if already_off is not None or attempt > 0:
                            self.log.info("Teams %s (in-call) confirmed off", kind)
                            confirmed_off = True
                        else:
                            self.log.info(
                                "Teams %s (in-call) button not present yet", kind
                            )
                            confirmed_off = True  # nothing to do on this screen
                        break
                    await el.click()
                    await target.wait_for_timeout(600) if hasattr(target, "wait_for_timeout") else None
                    self.log.info(
                        "Teams %s (in-call) clicked '%s' (attempt %d)", kind, on_label, attempt + 1
                    )
                except Exception as exc:
                    self.log.info("Teams %s in-call toggle attempt %d failed: %s", kind, attempt + 1, exc)
            if not confirmed_off:
                self.log.warning("Could not confirm Teams %s is off after retries", kind)

    async def _dump_av_controls(self, target) -> None:
        """Log every element on the page whose aria-label/id mentions
        camera, mic(rophone), video, or mute — along with its aria-pressed,
        aria-label, and (for checkbox inputs) checked state — so selector
        mismatches show up directly in the run logs instead of requiring a
        fresh screenshot.
        """
        try:
            controls = await target.evaluate(
                """
                () => Array.from(document.querySelectorAll(
                    '[aria-label], [id], input[type="checkbox"]'
                )).filter(el => {
                    const id = (el.id || '').toLowerCase();
                    const label = (el.getAttribute('aria-label') || '').toLowerCase();
                    const tid = (el.getAttribute('data-tid') || '').toLowerCase();
                    const hay = id + ' ' + label + ' ' + tid;
                    return hay.includes('camera') || hay.includes('mic')
                        || hay.includes('video') || hay.includes('mute');
                }).slice(0, 20).map(el => ({
                    tag: el.tagName,
                    id: el.id || null,
                    aria_label: el.getAttribute('aria-label') || null,
                    aria_pressed: el.getAttribute('aria-pressed') || null,
                    data_tid: el.getAttribute('data-tid') || null,
                    checked: el.type === 'checkbox' ? el.checked : null,
                }))
                """
            )
            if controls:
                self.log.info("Teams AV-related controls on page: %s", controls)
            else:
                self.log.info("Teams AV-related controls on page: none found")
        except Exception as exc:
            self.log.debug("Could not dump AV controls: %s", exc)

    async def _safe_click_on(self, target, selectors: list[str], timeout: int) -> bool:
        """Like _safe_click but operates on a given Page or Frame `target`."""
        per_selector = max(800, timeout // max(1, len(selectors)))
        for selector in selectors:
            try:
                locator = target.locator(selector).first
                await locator.wait_for(state="visible", timeout=per_selector)
                await locator.click()
                self.log.debug("Clicked (phase 1, target): %s", selector)
                return True
            except Exception:
                continue

        deadline = asyncio.get_event_loop().time() + (timeout / 1000)
        retry_interval = 1.0
        while asyncio.get_event_loop().time() < deadline:
            for selector in selectors:
                try:
                    locator = target.locator(selector)
                    count = await locator.count()
                    if count == 0:
                        continue
                    await locator.first.click(timeout=2000, force=True)
                    self.log.debug("Clicked (phase 2, force, target): %s", selector)
                    return True
                except Exception:
                    continue
            try:
                await asyncio.sleep(retry_interval)
            except asyncio.CancelledError:
                break
        return False

    async def wait_until_admitted(self, timeout_seconds: int = 120) -> None:
        """Wait until the host admits the bot from the lobby.

        After clicking "Ask to join" (Meet) or "Join now" (Teams), the
        platform may place the bot in a waiting lobby. This method polls
        until the in-call UI appears (the "Leave call" hang-up button on
        Meet, or "Leave"/"Hang up" on Teams), or until the timeout expires,
        or until the meeting disappears entirely.

        Once admitted, mic and camera are forcefully turned off again —
        both platforms sometimes re-enable them on entry.
        """
        assert self.page is not None, "start() must be called first"
        self.log.info("Waiting to be admitted (timeout=%ds)...", timeout_seconds)

        deadline = asyncio.get_event_loop().time() + timeout_seconds
        poll_interval = 3

        in_call_selectors = (
            '[aria-label*="Leave call"], [aria-label*="Leave (Ctrl+Shift+H)"], '
            'button[aria-label*="Leave"], #hangup-button, [data-tid="hangup-leave-btn"]'
            if self.platform == "teams"
            else '[aria-label*="Leave call"]'
        )

        while asyncio.get_event_loop().time() < deadline:
            # Admitted check: a "Leave/hang up" control only appears once inside the meeting.
            try:
                el = await self.page.query_selector(in_call_selectors)
                if el is not None:
                    self.log.info("Admitted into the meeting.")
                    # Platforms sometimes re-enable cam/mic on admission — force off again.
                    if self.platform == "teams":
                        await self._ensure_teams_av_off(self.page)
                    else:
                        await self._ensure_camera_off()
                        await self._ensure_mic_off()
                    return
            except Exception:
                pass

            # Meeting-ended / URL-changed check while still in lobby.
            try:
                page_text = (await self.page.inner_text("body")).lower()
                if (
                    "meeting not found" in page_text
                    or "no longer available" in page_text
                    or "you have been removed" in page_text
                    or "the meeting has ended" in page_text
                    or "link is invalid" in page_text
                ):
                    raise RuntimeError(
                        "Meeting ended or bot was removed while waiting to be admitted."
                    )

                url = self.page.url or ""
                if "meet.google.com" in url:
                    path = url.split("meet.google.com")[-1].strip("/").split("?")[0]
                    if not path or path.startswith("_") or path.startswith("lookup"):
                        raise RuntimeError(
                            "Redirected away from meeting while waiting to be admitted."
                        )
            except RuntimeError:
                raise
            except Exception:
                pass

            await asyncio.sleep(poll_interval)

        raise RuntimeError(
            f"Timed out after {timeout_seconds}s waiting to be admitted. "
            "The host may not have approved the join request."
        )

    async def _ensure_camera_off(self) -> None:
        """Make sure camera is off. Tries button click, then keyboard shortcut.

        Google Meet's camera toggle has two possible states:
          - Camera is ON  → button says "Turn off camera"  → we click it
          - Camera is OFF → button says "Turn on camera"   → already off, skip

        Falls back to 'e' keyboard shortcut (Meet's built-in camera toggle)
        if the button is not found.
        """
        assert self.page is not None

        # Check if camera is currently ON (button offers to turn it off).
        try:
            el = await self.page.query_selector(
                '[aria-label*="Turn off camera"], [aria-label*="turn off camera"]'
            )
            if el is None:
                # Camera already off — nothing to do.
                self.log.debug("Camera already off")
                return
        except Exception:
            return

        # Camera is on — click the button to turn it off.
        clicked = await self._safe_click(
            [
                '[aria-label*="Turn off camera"]',
                'button[aria-label*="camera"]',
                'div[role="button"][aria-label*="camera"]',
                '[data-tooltip*="camera"]',
            ],
            timeout=5000,
        )

        if not clicked:
            # Fallback: 'e' is Google Meet's keyboard shortcut for camera toggle.
            try:
                await self.page.keyboard.press("e")
                await self.page.wait_for_timeout(800)
                self.log.debug("Camera toggled via keyboard shortcut 'e'")
            except Exception as exc:
                self.log.debug("Camera keyboard shortcut failed: %s", exc)
            return

        # Verify camera is now off.
        await self.page.wait_for_timeout(500)
        try:
            still_on = await self.page.query_selector(
                '[aria-label*="Turn off camera"]'
            )
            if still_on:
                self.log.warning("Camera may still be on after click attempt")
            else:
                self.log.info("Camera confirmed off")
        except Exception:
            pass

    async def _ensure_mic_off(self) -> None:
        """Make sure microphone is off. Tries button click, then keyboard shortcut.

        Same logic as _ensure_camera_off but for the microphone.
        Keyboard fallback is 'd' (Meet's built-in mic toggle).
        """
        assert self.page is not None

        try:
            el = await self.page.query_selector(
                '[aria-label*="Turn off microphone"], [aria-label*="turn off microphone"]'
            )
            if el is None:
                self.log.debug("Microphone already off")
                return
        except Exception:
            return

        clicked = await self._safe_click(
            [
                '[aria-label*="Turn off microphone"]',
                'button[aria-label*="microphone"]',
                'div[role="button"][aria-label*="microphone"]',
                '[data-tooltip*="microphone"]',
            ],
            timeout=5000,
        )

        if not clicked:
            try:
                await self.page.keyboard.press("d")
                await self.page.wait_for_timeout(800)
                self.log.debug("Mic toggled via keyboard shortcut 'd'")
            except Exception as exc:
                self.log.debug("Mic keyboard shortcut failed: %s", exc)
            return

        await self.page.wait_for_timeout(500)
        try:
            still_on = await self.page.query_selector(
                '[aria-label*="Turn off microphone"]'
            )
            if still_on:
                self.log.warning("Microphone may still be on after click attempt")
            else:
                self.log.info("Microphone confirmed off")
        except Exception:
            pass

    async def turn_on_captions(self) -> None:
        """Enable live captions so the caption listener has data to read.

        Strategy: click the captions toggle, then VERIFY it worked (the
        button flips to "Turn off captions"/"Hide live captions"). If
        clicking failed — both Meet and Teams frequently rename/move this
        button — fall back to Meet's "c" keyboard shortcut (Teams has no
        equivalent shortcut, so it is skipped on Teams).
        """
        assert self.page is not None

        if self.platform == "teams":
            await self._turn_on_teams_captions()
            return

        await self._safe_click(
            [
                'button[aria-label*="Turn on captions"]',
                '[aria-label*="Turn on captions"]',
                'button[aria-label*="captions"]',
            ],
            timeout=8000,
        )
        if await self._captions_enabled():
            self.log.info("Captions enabled (button)")
            return
        try:
            await self.page.keyboard.press("c")
            await self.page.wait_for_timeout(1500)
        except Exception as exc:
            self.log.debug("Caption shortcut press failed: %s", exc)
        if await self._captions_enabled():
            self.log.info("Captions enabled (keyboard shortcut)")
        else:
            self.log.warning(
                "Could not verify captions are ON — caption capture may be empty"
            )

    async def _turn_on_teams_captions(self) -> None:
        """Enable Teams live captions via the in-call "More" menu.

        Modern Teams web has no standalone captions button on the toolbar.
        The reliable path is: More (...) -> "Captions" (or, on some builds,
        "Language and speech" -> "Show live captions"). A keyboard shortcut
        is tried first as a fast path. Verified working against the anonymous
        teams.live.com web client.
        """
        page = self.page
        assert page is not None

        # Fast path: keyboard shortcut.
        try:
            await page.keyboard.press("Control+Shift+Alt+KeyC")
            await page.wait_for_timeout(2500)
            if await self._captions_enabled():
                self.log.info("Teams captions enabled (keyboard shortcut)")
                return
        except Exception as exc:
            self.log.debug("Teams caption shortcut failed: %s", exc)

        more_selectors = [
            'button[id="callingButtons-showMoreBtn"]',
            'button[data-tid="toggle-more-menu"]',
            'button[aria-label="More"]',
            'button[aria-label*="More options" i]',
        ]

        for attempt in range(3):
            try:
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(800)

                opened = await self._safe_click(more_selectors, timeout=6000)
                if not opened:
                    await page.wait_for_timeout(1500)
                    continue
                await page.wait_for_timeout(2000)

                # Layout A: a direct "Captions" menu item.
                direct = await self._safe_click(
                    [
                        'div[role="menuitem"]:has-text("Captions")',
                        '[role="menuitem"]:has-text("Captions")',
                    ],
                    timeout=4000,
                )
                if direct:
                    await page.wait_for_timeout(2000)
                    # Some builds then show a "Show live captions" sub-item.
                    await self._safe_click(
                        [
                            '[role="menuitemcheckbox"]:has-text("Show live captions")',
                            '[role="menuitem"]:has-text("Show live captions")',
                        ],
                        timeout=3000,
                    )
                    await page.wait_for_timeout(2000)
                    self.log.info("Teams captions enabled (Captions menu)")
                    return

                # Layout B: "Language and speech" -> hover -> "Show live captions".
                hovered = False
                for sel in [
                    'div[role="menuitem"]:has-text("Language and speech")',
                    '[role="menuitem"]:has-text("Language and speech")',
                ]:
                    try:
                        loc = page.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            await loc.hover()
                            hovered = True
                            break
                    except Exception:
                        continue

                if hovered:
                    await page.wait_for_timeout(2000)
                    done = await self._safe_click(
                        [
                            '[role="menuitem"]:has-text("Show live captions")',
                            '[role="menuitem"]:has-text("Turn on live captions")',
                        ],
                        timeout=4000,
                    )
                    if done:
                        await page.wait_for_timeout(2500)
                        self.log.info(
                            "Teams captions enabled (Language and speech menu)"
                        )
                        return
            except Exception as exc:
                self.log.debug("Teams caption attempt %s failed: %s", attempt, exc)
            await page.wait_for_timeout(1500)

        self.log.warning(
            "Could not verify Teams captions are ON — caption capture may be empty"
        )

    # Google Meet caption-menu labels keyed by the meeting/UI language code.
    # Each code maps to a LIST of candidate labels because Meet shows the menu
    # in the BROWSER UI language. Since we run with locale bn-BD the menu is
    # usually in Bangla ("বাংলা"), but on an English UI it is "Bengali" — so we
    # try every variant until one matches. "mixed" -> Bengali: for Bangla-
    # English code-switching the Bengali model captures both best.
    _CAPTION_LANG_LABELS = {
        "bn": ["Bengali (Bangladesh)", "বাংলা (বাংলাদেশ)", "বাংলা", "Bengali", "Bangla"],
        "en": ["English", "English (United States)", "ইংরেজি"],
        "mixed": ["Bengali (Bangladesh)", "বাংলা (বাংলাদেশ)", "বাংলা", "Bengali", "Bangla"],
    }

    async def configure_captions(
        self,
        spoken_language: Optional[str] = None,
        translation_language: Optional[str] = None,
    ) -> bool:
        """Set Google Meet's spoken caption language after captions appear.

        The language selector is participant-local and only renders after Meet
        has created the live-caption surface.  Keep this routine non-blocking
        (it runs in a Session background task) and use short DOM probes rather
        than the general _safe_click helper, whose per-selector waits are too
        slow for a dynamic caption UI.
        """
        del translation_language

        if self.page is None or self.platform == "teams":
            return False

        code = (spoken_language or "").strip().lower()
        candidates = self._CAPTION_LANG_LABELS.get(code)
        if not candidates:
            default = self._settings.meeting_caption_language
            candidates = (
                [default, "Bengali (Bangladesh)", "বাংলা (বাংলাদেশ)", "বাংলা"]
                if default.lower().startswith(("beng", "bang"))
                else [default]
            )
        candidates = [label for label in candidates if label]
        if not candidates:
            return False

        # CaptionListener commonly enables captions 20-40 seconds after the
        # join flow.  Keep trying, but use asyncio.sleep so cancellation is
        # immediate when the call ends.
        deadline = asyncio.get_running_loop().time() + 90.0
        last_wait_log = 0.0

        while asyncio.get_running_loop().time() < deadline:
            page = self.page
            if page is None or page.is_closed():
                return False

            # Menu may already be open from a previous attempt.
            picked = await self._pick_visible_caption_language(candidates)
            if picked:
                self.log.info("Caption language set to %s", picked)
                return True

            opened, control = await self._open_caption_language_dropdown()
            if opened:
                self.log.info("Opened Meet caption-language dropdown via %s", control)
                await asyncio.sleep(0.35)

                picked = await self._pick_visible_caption_language(candidates)
                if picked:
                    self.log.info("Caption language set to %s", picked)
                    return True

            now = asyncio.get_running_loop().time()
            if now - last_wait_log >= 10.0:
                self.log.info(
                    "Waiting for Meet caption-language dropdown (spoken_language=%s)",
                    code or "default",
                )
                last_wait_log = now

            await asyncio.sleep(0.75)

        self.log.warning(
            "Could not set Meet caption language for %s; tried %s",
            code or "default",
            ", ".join(candidates),
        )
        return False

    async def _open_caption_language_dropdown(self) -> tuple[bool, str]:
        """Click the compact globe + current-language control.

        On the current Meet UI this control can be a plain ``div`` rather than
        a semantic button.  Find the smallest visible node whose rendered text
        is exactly the current language, then click its closest usable parent.
        """
        page = self.page
        if page is None or page.is_closed():
            return False, "page-unavailable"

        try:
            result = await page.evaluate(
                r"""() => {
                    const normalize = (value) => (value || '')
                        .replace(/\s+/g, ' ')
                        .trim()
                        .toLocaleLowerCase();

                    const visible = (el) => {
                        const style = getComputedStyle(el);
                        const rect = el.getBoundingClientRect();
                        return style.display !== 'none' &&
                            style.visibility !== 'hidden' &&
                            style.opacity !== '0' &&
                            rect.width > 0 &&
                            rect.height > 0;
                    };

                    const currentLabels = new Set([
                        'english', 'english (united states)',
                        'বাংলা', 'bengali', 'bangla'
                    ]);

                    const all = [...document.querySelectorAll('body *')];
                    const matches = all.filter((el) => {
                        if (!visible(el)) return false;
                        const text = normalize(el.innerText);
                        if (!currentLabels.has(text)) return false;

                        const rect = el.getBoundingClientRect();
                        // The compact selector is small. Avoid a large page
                        // container that happens to include "English".
                        if (rect.width > 420 || rect.height > 110) return false;

                        // Use the deepest exact-text node.
                        return ![...el.children].some(
                            (child) => normalize(child.innerText) === text && visible(child)
                        );
                    });

                    for (const node of matches) {
                        let target = node.closest(
                            '[role="button"], [role="combobox"], button, ' +
                            '[aria-haspopup], [tabindex]:not([tabindex="-1"])'
                        );

                        if (!target) {
                            let parent = node;
                            for (let depth = 0; depth < 4 && parent; depth += 1) {
                                const rect = parent.getBoundingClientRect();
                                if (visible(parent) && rect.width <= 460 && rect.height <= 130) {
                                    target = parent;
                                }
                                parent = parent.parentElement;
                            }
                        }

                        target = target || node;
                        try {
                            target.click();
                            return {
                                clicked: true,
                                text: normalize(node.innerText),
                                tag: target.tagName,
                                role: target.getAttribute('role') || '',
                                aria: target.getAttribute('aria-label') || '',
                            };
                        } catch (_) {
                            // Try the exact node once if a parent had a handler
                            // that rejected the synthetic click.
                            try {
                                node.click();
                                return {
                                    clicked: true,
                                    text: normalize(node.innerText),
                                    tag: node.tagName,
                                    role: node.getAttribute('role') || '',
                                    aria: node.getAttribute('aria-label') || '',
                                };
                            } catch (_) {}
                        }
                    }
                    return {clicked: false, count: matches.length};
                }"""
            )
        except Exception as exc:
            self.log.debug("Caption-language control scan failed: %s", exc)
            return False, "scan-error"

        if result and result.get("clicked"):
            descriptor = (
                f"{result.get('tag', '?')} text={result.get('text', '?')!r} "
                f"role={result.get('role', '')!r} aria={result.get('aria', '')!r}"
            )
            return True, descriptor
        return False, f"no-control(count={result.get('count', 0) if result else 0})"

    async def _pick_visible_caption_language(self, candidates: list[str]) -> Optional[str]:
        """Pick a language row from the visible dropdown.

        Meet's rows are not consistently roles/options; a Bengali row may be a
        plain div with text ``Bengali (Bangladesh) BETA``.  Search all visible,
        reasonably-sized DOM nodes and choose the deepest matching row.
        """
        page = self.page
        if page is None or page.is_closed():
            return None

        try:
            result = await page.evaluate(
                r"""(labels) => {
                    const normalize = (value) => (value || '')
                        .replace(/\s+/g, ' ')
                        .trim()
                        .toLocaleLowerCase();

                    const visible = (el) => {
                        const style = getComputedStyle(el);
                        const rect = el.getBoundingClientRect();
                        return style.display !== 'none' &&
                            style.visibility !== 'hidden' &&
                            style.opacity !== '0' &&
                            rect.width > 0 &&
                            rect.height > 0;
                    };

                    const wanted = labels.map(normalize);
                    const matchesLabel = (text) => wanted.find((label) => {
                        return text === label ||
                            text === `${label} beta` ||
                            text.startsWith(`${label} `);
                    });

                    const all = [...document.querySelectorAll('body *')];
                    const matches = all.map((el) => {
                        const text = normalize(el.innerText);
                        return {el, text, label: matchesLabel(text)};
                    }).filter(({el, label}) => {
                        if (!label || !visible(el)) return false;
                        const rect = el.getBoundingClientRect();
                        if (rect.width > 650 || rect.height > 130) return false;

                        // Use the deepest node with the same matching text.
                        return ![...el.children].some((child) => {
                            const childText = normalize(child.innerText);
                            return matchesLabel(childText) && visible(child);
                        });
                    });

                    for (const {el, text, label} of matches) {
                        let target = el.closest(
                            '[role="option"], [role="menuitem"], [role="menuitemradio"], ' +
                            '[role="button"], button, [tabindex]:not([tabindex="-1"])'
                        );
                        target = target || el;
                        try {
                            target.click();
                            return {
                                label,
                                text,
                                tag: target.tagName,
                                role: target.getAttribute('role') || '',
                            };
                        } catch (_) {
                            try {
                                el.click();
                                return {
                                    label,
                                    text,
                                    tag: el.tagName,
                                    role: el.getAttribute('role') || '',
                                };
                            } catch (_) {}
                        }
                    }
                    return null;
                }""",
                candidates,
            )
        except Exception as exc:
            self.log.debug("Caption-language option scan failed: %s", exc)
            return None

        if result:
            self.log.info(
                "Clicked Meet caption-language row: %s (text=%r tag=%s role=%s)",
                result.get("label"),
                result.get("text"),
                result.get("tag"),
                result.get("role"),
            )
            return str(result.get("label"))
        return None

    async def _captions_enabled(self) -> bool:
        """True if the toggle now shows the 'turn off' state (captions are ON)."""
        if self.page is None:
            return False
        try:
            if self.platform == "teams":
                el = await self.page.query_selector(
                    '[aria-label*="Turn off live captions"], '
                    '[aria-label*="Hide live captions"], '
                    '[data-tid="closed-caption-text"], '
                    '[data-tid="closed-captions-renderer"]'
                )
            else:
                el = await self.page.query_selector('[aria-label*="Turn off captions"]')
            return el is not None
        except Exception:
            return False

    async def leave(self) -> None:
        """Click the hang-up button to leave the call gracefully."""
        if self.page is None:
            return
        if self.platform == "teams":
            await self._safe_click(
                [
                    '[aria-label*="Leave"]',
                    'button[aria-label*="Leave"]',
                    '#hangup-button',
                    '[data-tid="hangup-leave-btn"]',
                ],
                timeout=5000,
            )
        else:
            await self._safe_click(
                [
                    '[aria-label*="Leave call"]',
                    'button[aria-label*="Leave call"]',
                ],
                timeout=5000,
            )
        self.log.info("Left the meeting")

    async def teams_participant_count(self) -> Optional[int]:
        """Best-effort count of people currently in a Teams call.

        Returns the number of participants (including the bot) or None if the
        count could not be determined. Teams exposes participant video tiles
        and roster entries with stable data-tid / data-cid attributes; we take
        the largest reliable signal available. Used only for Teams; Meet has
        its own tile-counting path in ParticipantTracker.
        """
        page = self.page
        if page is None or page.is_closed():
            return None

        # The roster count label only exists while the People panel is open.
        # Ensure it is open (idempotent). If the roster header is already
        # present we skip clicking; otherwise click the People button once.
        try:
            header = await page.query_selector(
                '[data-tid="roster-title-section-count"]'
            )
            has_header = header is not None
            if not has_header:
                # Also treat the presence of "In this meeting" text as open.
                has_header = await page.evaluate(
                    """() => /in this meeting/i.test(document.body.innerText)"""
                )
            if not has_header:
                for sel in [
                    'button[aria-label*="People" i]',
                    'button[data-tid="roster-button"]',
                    'button[aria-label*="Participants" i]',
                    '#roster-button',
                ]:
                    try:
                        btn = page.locator(sel).first
                        if await btn.count() > 0 and await btn.is_visible():
                            await btn.click(timeout=2000)
                            await page.wait_for_timeout(1500)
                            break
                    except Exception:
                        continue
        except Exception:
            pass

        try:
            count = await page.evaluate(
                """
                () => {
                    // Only trust EXPLICIT, unambiguous participant counts.
                    // Tile-counting proved unreliable (menus/avatars inflate
                    // the number), so we read the roster's own count label and
                    // otherwise return -1 to let the caller fall back to the
                    // caption-inactivity signal.

                    // 1) Roster header "In this meeting (N)".
                    const headings = [...document.querySelectorAll(
                        'span, div, h2, h3, [role="heading"]'
                    )];
                    for (const el of headings) {
                        const t = (el.textContent || '').trim();
                        const m = t.match(/in this meeting\\s*\\((\\d+)\\)/i);
                        if (m) return parseInt(m[1], 10);
                    }

                    // 2) Dedicated roster count label.
                    const counter = document.querySelector(
                        '[data-tid="roster-title-section-count"], ' +
                        '[data-tid="people-count"]'
                    );
                    if (counter) {
                        const m = (counter.textContent || '').match(/\\d+/);
                        if (m) return parseInt(m[0], 10);
                    }

                    // 3) Named calling roster cells (real participant rows).
                    const roster = document.querySelectorAll(
                        '[data-tid="calling-roster-cell"], ' +
                        '[data-tid="roster-participant"]'
                    );
                    if (roster.length > 0) return roster.length;

                    return -1;
                }
                """
            )
            if count is None or count < 0:
                self.log.debug("Teams participant count: unreadable")
                return None
            self.log.debug("Teams participant count: %d", int(count))
            return int(count)
        except Exception as exc:
            self.log.debug("Teams participant count failed: %s", exc)
            return None

    async def is_still_in_call(self) -> bool:
        """Are we still in the call?

        For Meet: Only returns False for strong evidence that the call ended (URL
        changed, meeting code changed, end/rejoin screen detected). Does NOT
        require "Leave call" button to be present, since Meet may hide it during
        an active call.

        For Teams: Maintains original behavior (check for end messages and
        hang-up button presence).
        """
        if self.page is None or self.page.is_closed():
            return False

        page = self.page

        if self.platform == "teams":
            # Original Teams detection (unchanged)
            try:
                url = page.url or ""
                ended = await page.evaluate(
                    """
                    () => {
                        const txt = (document.body.innerText || '').toLowerCase();
                        if (txt.includes('return to home screen') ||
                            txt.includes('you left the meeting') ||
                            txt.includes('the meeting has ended') ||
                            txt.includes('you have been removed') ||
                            txt.includes('left the meeting') ||
                            txt.includes('call ended')) return true;
                        const rejoin = document.querySelector(
                            '[aria-label*="Rejoin"], button[jsname*="rejoin"]'
                        );
                        return !!(rejoin && rejoin.offsetParent !== null);
                    }
                    """
                )
                if ended:
                    return False

                # In the Teams "light" web client the Leave button is often
                # off-screen or renamed, so its absence must NOT be treated as
                # having left. Instead, confirm we are still in-call by the
                # presence of ANY in-meeting toolbar control (mic, camera,
                # captions, People, etc.). Only if none of these exist do we
                # consider ourselves out of the call.
                in_meeting = await page.query_selector(
                    '[aria-label*="Leave" i], #hangup-button, '
                    '[data-tid="hangup-leave-btn"], '
                    '#mic-button, #video-button, '
                    '[aria-label*="mic" i], [aria-label*="camera" i], '
                    '[aria-label*="live captions" i], '
                    '[data-tid="toggle-more-menu"], '
                    'button[aria-label*="People" i]'
                )
                return in_meeting is not None
            except Exception:
                # On a transient evaluation error, assume we are still in the
                # call rather than tearing the session down prematurely.
                return True
        else:
            # Google Meet detection (new implementation)
            try:
                url = page.url or ""
                meeting_code = self.meet_url.rstrip("/").split("/")[-1].split("?")[0]

                # Strong signal 1: browser left Google Meet or the meeting code changed.
                if "meet.google.com" not in url:
                    self.log.info("Meeting check: browser left Meet URL: %s", url)
                    return False

                current_code = (
                    url.split("meet.google.com/", 1)[-1]
                    .split("?", 1)[0]
                    .split("/", 1)[0]
                )
                if current_code and current_code != meeting_code:
                    self.log.info(
                        "Meeting check: Meet code changed (%s -> %s)",
                        meeting_code,
                        current_code,
                    )
                    return False

                # Strong signal 2: a real post-call / removed / ended screen.
                ended = await page.evaluate(
                    """
                    () => {
                        const text = (document.body?.innerText || '').toLowerCase();

                        const endedTexts = [
                            'you left the meeting',
                            'the meeting has ended',
                            'you have been removed',
                            'return to home screen',
                            'meeting ended',
                            'আপনি মিটিং ছেড়ে গেছেন',
                            'মিটিং শেষ হয়েছে',
                            'আপনাকে সরিয়ে দেওয়া হয়েছে'
                        ];

                        if (endedTexts.some(x => text.includes(x))) return true;

                        const visible = (el) => {
                            const r = el.getBoundingClientRect();
                            const s = getComputedStyle(el);
                            return r.width > 0 && r.height > 0 &&
                                s.visibility !== 'hidden' &&
                                s.display !== 'none';
                        };

                        if ([...document.querySelectorAll('button, [role="button"]')]
                            .some(el => {
                                const label = (
                                    el.getAttribute('aria-label') || el.innerText || ''
                                ).toLowerCase();

                                return visible(el) &&
                                    (label.includes('rejoin') ||
                                     label.includes('return to home'));
                            })) return true;

                        // Kicked/disconnected back to the PRE-JOIN lobby screen.
                        // Modern Meet doesn't always show "you left the meeting"
                        // text — instead it silently drops the bot back onto the
                        // same "Ready to join?" screen it started from, complete
                        // with a "Join now" / "Ask to join" button. That screen
                        // looks nothing like an in-call page, so it must be
                        // treated as "no longer in the call" or the session
                        // loops forever thinking it's still connected.
                        const preJoinHeading = [...document.querySelectorAll('h1, h2, div, span')]
                            .some(el => visible(el) &&
                                (el.innerText || '').trim().toLowerCase() === 'ready to join?');
                        const preJoinButton = [...document.querySelectorAll('button, [role="button"]')]
                            .some(el => {
                                const label = (
                                    el.getAttribute('aria-label') || el.innerText || ''
                                ).toLowerCase();
                                return visible(el) &&
                                    (label.includes('join now') ||
                                     label.includes('ask to join'));
                            });
                        if (preJoinHeading && preJoinButton) return true;

                        return false;
                    }
                    """
                )

                if ended:
                    self.log.info("Meeting check: end/rejoin/pre-join screen detected")
                    return False

                # Do NOT require "Leave call" to be present.
                # Meet may hide or re-render this control during an active meeting.
                return True

            except Exception as exc:
                # A temporary DOM or React render failure must not end the session.
                self.log.warning(
                    "Meeting health check failed; keeping session alive: %s",
                    exc,
                )
                return True

    async def stop(self) -> None:
        """Tear down the context/browser and remove the temp profile copy."""
        try:
            if self._context is not None:
                await self._context.close()
            if self._browser is not None and self._settings.browser_connect_mode != "cdp":
                await self._browser.close()
            if self._pw is not None:
                await self._pw.stop()
        finally:
            if self._temp_profile and self._temp_profile.exists():
                shutil.rmtree(self._temp_profile, ignore_errors=True)
            self.page = None
            self.log.info("Browser context stopped")

    async def _safe_click(self, selectors: list[str], timeout: int) -> bool:
        """Try a list of selectors; click the first that appears.

        Two-phase approach to handle Google Meet's delayed React renders:
          Phase 1 — normal Playwright wait-for-visible + click (fast path).
          Phase 2 — retry loop that checks element *existence* (not visibility)
                    and force-clicks. Catches buttons that are in the DOM but
                    still animating, temporarily detached, or behind an overlay
                    that Playwright's visibility heuristic rejects.

        Never raises.
        """
        assert self.page is not None

        per_selector = max(800, timeout // max(1, len(selectors)))
        for selector in selectors:
            try:
                locator = self.page.locator(selector).first
                await locator.wait_for(state="visible", timeout=per_selector)
                await locator.click()
                self.log.debug("Clicked (phase 1): %s", selector)
                return True
            except Exception:
                continue

        self.log.debug(
            "Phase 1 missed all selectors; retrying with force-click (%d ms budget)",
            timeout,
        )
        deadline = asyncio.get_event_loop().time() + (timeout / 1000)
        retry_interval = 1.0

        while asyncio.get_event_loop().time() < deadline:
            for selector in selectors:
                try:
                    locator = self.page.locator(selector)
                    count = await locator.count()
                    if count == 0:
                        continue
                    await locator.first.click(timeout=2000, force=True)
                    self.log.debug("Clicked (phase 2, force): %s", selector)
                    return True
                except Exception:
                    continue
            try:
                await asyncio.sleep(retry_interval)
            except asyncio.CancelledError:
                break

        return False
