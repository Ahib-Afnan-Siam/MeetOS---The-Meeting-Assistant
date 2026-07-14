"""Session: the isolated runtime for a single meeting.

A Session owns every component needed for one meeting and runs the full
pipeline end to end:

    join (Playwright) -> live capture (tracker + captions + recorder)
        -> leave -> transcribe (Whisper) -> summarize (DeepSeek) -> persist

Each Session is fully self-contained: its own browser context, its own
collectors, its own output directory, its own logger. Nothing is shared with
other sessions, which is what makes running many meetings in parallel safe.
The Session also exposes a live `state` and a `snapshot()` for the dashboard.
"""

# ======================================================================== #
# CORE ENGINE - DO NOT MODIFY BEHAVIOR DURING RESTRUCTURE                 #
# This file is the orchestration core. Changes here can break Playwright   #
# timing, async flow, and session state. Treat as untouchable logic core.  #
# ======================================================================== #

from __future__ import annotations

import asyncio
from typing import Optional

from app.core.sessions.event_log import SessionEvent, SessionEventLog
from app.services.automation.playwright_bot import PlaywrightBot
from app.services.captions.caption_listener import CaptionListener
from app.infrastructure.config import get_settings
from app.services.metadata.metadata_collector import MetadataCollector
from app.services.recorder.audio_recorder import AudioRecorder
from app.infrastructure.storage.base import StorageBackend
from app.services.summary.summary_service import SummaryService
from app.services.tracker.participant_tracker import ParticipantTracker
from app.services.transcriber.whisper_service import WhisperService
from app.infrastructure.utils.language import resolve_report_language
from app.infrastructure.utils.logger import session_logger
from app.infrastructure.utils.models import MeetingSummary, ScheduledMeeting, SessionState, Transcript
from app.infrastructure.utils.models import utcnow


class Session:
    """Runs and tracks one Google Meet meeting from join to summary."""

    def __init__(self, meeting: ScheduledMeeting, storage: StorageBackend, user_id: Optional[int] = None) -> None:
        self.meeting = meeting
        self.session_id = meeting.id
        self.storage = storage
        self.user_id = user_id
        self.log = session_logger(__name__, self.session_id)
        self._settings = get_settings()

        self.state: SessionState = SessionState.PENDING
        self.error: Optional[str] = None

        self._dir = self._settings.session_dir(self.session_id)
        self._dir.mkdir(parents=True, exist_ok=True)

        # -- Observability (Phase 5A) -------------------------------- #
        self._event_log = SessionEventLog(self._dir)
        self._stage_started_at: Optional[object] = None   # datetime | None
        self._last_progress_at: Optional[object] = None   # datetime | None
        self._stage_history: dict[str, float] = {}        # stage -> seconds spent

        # Components (constructed on demand so a cancelled session is cheap).
        self._bot: Optional[PlaywrightBot] = None
        self._tracker: Optional[ParticipantTracker] = None
        self._captions: Optional[CaptionListener] = None
        self._recorder: Optional[AudioRecorder] = None
        self._metadata = MetadataCollector(
            self.session_id, meeting.title, meeting.meet_url,
            spoken_language=meeting.spoken_language,
            report_language=meeting.report_language,
        )
        self._metadata.scheduled_start = meeting.start_time

        self._stop_requested = asyncio.Event()
        self._caption_language_task: Optional[asyncio.Task] = None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    async def run(self) -> None:
        """Execute the complete pipeline. Never raises to the caller."""
        self._emit_event("INFO", {"message": "Session started", "title": self.meeting.title})
        # Start the watchdog background task (log-only, never blocks pipeline).
        watchdog_task: Optional[asyncio.Task] = None
        if self._settings.watchdog_enabled:
            watchdog_task = asyncio.create_task(
                self._watchdog_loop(), name=f"watchdog-{self.session_id}"
            )
        try:
            await self._join_and_capture()
            transcript = await self._transcribe()
            await self._summarize(transcript)
            self._set_state(SessionState.COMPLETED)
        except asyncio.CancelledError:
            self._set_state(SessionState.CANCELLED)
            self._emit_event("INFO", {"message": "Session cancelled"})
            raise
        except Exception as exc:  # pipeline must fail closed, never crash the manager
            self.error = str(exc)
            self.log.exception("Session failed: %s", exc)
            self._set_state(SessionState.FAILED)
            self._emit_event("ERROR", {"message": str(exc), "type": type(exc).__name__})
        finally:
            if watchdog_task is not None:
                watchdog_task.cancel()
                await asyncio.gather(watchdog_task, return_exceptions=True)
            await self._safe_teardown()
            await self._persist_metadata()
            self._emit_event("INFO", {"message": "Session ended", "final_state": self.state.value})

    def request_stop(self) -> None:
        """Ask the session to leave the meeting at the next opportunity."""
        self.log.info("Stop requested")
        self._stop_requested.set()

    def snapshot(self) -> dict:
        """Lightweight live status for the dashboard."""
        return {
            "session_id": self.session_id,
            "title": self.meeting.title,
            "state": self.state.value,
            "participants": self._tracker.unique_participants if self._tracker else [],
            "peak_participants": self._tracker.peak_count if self._tracker else 0,
            "captions": len(self._captions.captions) if self._captions else 0,
            "error": self.error,
            # -- Observability (Phase 5A) --
            "stage_started_at": self._stage_started_at.isoformat() if self._stage_started_at else None,
            "last_progress_at": self._last_progress_at.isoformat() if self._last_progress_at else None,
            "stage_durations": dict(self._stage_history),
        }

    def caption_entries(self) -> list:
        """Captions captured so far (live, in-memory), for the dashboard."""
        return list(self._captions.captions) if self._captions else []

    # ------------------------------------------------------------------ #
    # Pipeline stages
    # ------------------------------------------------------------------ #
    async def _join_and_capture(self) -> None:
        self._set_state(SessionState.JOINING)
        self._bot = PlaywrightBot(self.session_id, self.meeting.meet_url)
        try:
            page = await self._bot.start()
            await self._bot.join()
            self._emit_event("STAGE_PROGRESS", {"step": "join_requested"})
            # "Ask to join" only puts us in the lobby — wait until the host
            # actually admits the bot so actual_start and the meeting timer
            # reflect real in-meeting time, not lobby waiting time.
            await self._bot.wait_until_admitted(
                timeout_seconds=self._settings.join_timeout_seconds * 2
            )
            await self._bot.turn_on_captions()
            self._emit_event("STAGE_PROGRESS", {"step": "admitted_and_captions_on"})

            self._metadata.mark_started()
            self._set_state(SessionState.ACTIVE)

            # Spin up the live collectors. Each runs as its own task.
            self._tracker = ParticipantTracker(self.session_id, page)
            self._captions = CaptionListener(self.session_id, page)
            # Caption-only mode: no audio recorder, no audio.wav, no Whisper.
            self._recorder = (
                AudioRecorder(self.session_id, self._dir / "audio.wav")
                if self._settings.audio_recording_enabled else None
            )

            self.log.info(
                "Collector configuration: audio_recording_enabled=%s, audio_input_device_index=%s",
                self._settings.audio_recording_enabled,
                getattr(self._settings, "audio_input_device_index", "<missing>"),
            )

            self.log.info("Starting participant tracker...")
            self._tracker.start()
            self.log.info("Participant tracker started successfully")

            self.log.info("Starting caption listener...")
            self._captions.start()
            self.log.info("Caption listener started successfully")

            if self._recorder:
                # IMPORTANT: if Python exits after this exact log line, the
                # native PyAudio/PortAudio layer is terminating the process.
                # A Python try/except cannot catch a native process abort.
                self.log.warning("Starting AudioRecorder now...")
                await self._recorder.start()
                self.log.info("AudioRecorder started successfully")
            else:
                self.log.warning("AudioRecorder is disabled by configuration")

            self._emit_event("STAGE_PROGRESS", {
                "step": "collectors_started",
                "tracker": True, "captions": True,
                "recorder": self._recorder is not None,
            })

            if self.meeting.spoken_language:
                self._caption_language_task = asyncio.create_task(
                    self._configure_caption_language_when_ready(),
                    name=f"caption-language-{self.session_id}",
                )

            await self._wait_for_meeting_end()

            # The language picker runs in the background. It must be cancelled
            # before the page/context is closed, otherwise it can resume after
            # PlaywrightBot.stop() has set self.page to None.
            await self._cancel_caption_language_task()

            # Leave and stop collectors in a safe order.
            self._set_state(SessionState.LEAVING)
            self._emit_event("STAGE_PROGRESS", {
                "step": "capture_done",
                "participants": self._tracker.unique_participants if self._tracker else [],
                "peak_participants": self._tracker.peak_count if self._tracker else 0,
                "captions_count": len(self._captions.captions) if self._captions else 0,
            })
            if self._recorder:
                await self._recorder.stop()
            await self._captions.stop()
            # Merge caption speaker names into the participant roster. The DOM
            # tracker can miss people (People panel closed, selector drift), but
            # anyone who spoke appears in the captions with their real name.
            self._tracker.add_known_names(
                [c.speaker for c in self._captions.captions]
            )
            await self._tracker.stop()
            await self._bot.leave()
            await self._bot.stop()
            self._metadata.mark_ended()
            self._set_state(SessionState.RECORDING_DONE)
        except Exception:
            # Session.run() owns teardown in its finally block. Keeping cleanup
            # in one place avoids duplicate leave/stop calls.
            raise

        # Save metadata first to satisfy Oracle FK constraints
        metadata = self._metadata.build(self._tracker, self.state, self.error)
        await self.storage.save_metadata(self.session_id, metadata, user_id=self.user_id)

        # Persist the live-captured artifacts immediately.
        await self.storage.save_participants(self.session_id, self._tracker.events)
        await self.storage.save_captions(self.session_id, self._captions.captions)
        
        # Save audio file metadata to storage if backend supports it
        if hasattr(self.storage, "save_file") and self._recorder and self._recorder.has_audio:
            try:
                await self.storage.save_file(self.session_id, self._dir / "audio.wav", "audio")
            except Exception as e:
                self.log.warning("Failed to save audio file metadata: %s", e)

    async def _wait_for_meeting_end(self) -> None:
        """Block until the meeting ends, max duration elapses, or stop is asked."""
        assert self._bot is not None
        max_seconds = min(
            self.meeting.duration_minutes, self._settings.max_meeting_minutes
        ) * 60
        elapsed = 0
        check_interval = 10
        # "Everyone left" auto-leave: once the meeting has actually had other
        # people (peak >= 2), and then BOTH independent signals agree that
        # only the bot remains — (a) a fresh People-panel roster showing <= 1
        # person, and (b) <= 1 visible video tile — for a continuous grace
        # period, the bot leaves on its own instead of sitting alone until
        # the max-duration timeout.
        ALONE_GRACE_SECONDS = 60
        alone_seconds = 0
        # Teams-only guard: only start counting "alone" after the bot has seen
        # at least 2 participants at some point. Prevents an immediate leave if
        # the bot is admitted a moment before the other person's tile renders.
        self._teams_seen_others = False
        # Teams caption-inactivity fallback bookkeeping.
        self._last_caption_count = 0
        self._last_caption_growth_at = 0
        while elapsed < max_seconds:
            if self._stop_requested.is_set():
                self.log.info("Ending capture: stop requested")
                return
            if not await self._bot.is_still_in_call():
                self.log.info("Ending capture: no longer in call (host ended / removed)")
                return
            # Keep the live roster complete: fold caption speaker names into
            # the tracker as the meeting runs (not only at the end).
            if self._tracker and self._captions:
                try:
                    self._tracker.add_known_names(
                        [c.speaker for c in self._captions.captions]
                    )
                except Exception:
                    pass
            # ── Alone detection ────────────────────────────────────────
            # Teams uses a dedicated participant counter (the Meet tile/roster
            # DOM path does not apply to Teams). When the count drops to <= 1
            # (only the bot remains) for the grace period, leave. As a fallback
            # for the "light" Teams client (where the roster count can be
            # unreadable), also leave if captions have been completely idle for
            # a longer period after others were previously present.
            if self._bot.platform == "teams":
                try:
                    tcount = await self._bot.teams_participant_count()
                    caption_count = (
                        len(self._captions.captions) if self._captions else 0
                    )
                    now_ts = elapsed  # seconds since capture loop started

                    # Remember once we have positively seen other people, via
                    # either the participant count OR any caption (a caption can
                    # only appear if a human spoke).
                    if tcount is not None and tcount >= 2:
                        self._teams_seen_others = True
                    if caption_count > 0:
                        self._teams_seen_others = True

                    # Track caption growth to detect inactivity.
                    if caption_count > self._last_caption_count:
                        self._last_caption_count = caption_count
                        self._last_caption_growth_at = now_ts

                    # Primary signal: participant count says we are alone.
                    alone_by_count = tcount is not None and tcount <= 1

                    # Periodically surface what the counter sees (every ~60s)
                    # so behaviour is diagnosable from INFO logs.
                    if now_ts % 60 < check_interval:
                        self.log.info(
                            "Teams presence: count=%s captions=%d seen_others=%s",
                            tcount, caption_count, self._teams_seen_others,
                        )

                    # Fallback signal: captions have gone completely idle for a
                    # while after we had seen activity. Handles the "light"
                    # Teams client where the roster count can be unreadable.
                    CAPTION_IDLE_LEAVE = 180  # 3 minutes
                    idle_for = now_ts - self._last_caption_growth_at
                    alone_by_caption = (
                        self._teams_seen_others
                        and caption_count > 0
                        and idle_for >= CAPTION_IDLE_LEAVE
                    )

                    if alone_by_count:
                        alone_seconds += check_interval
                        self.log.info(
                            "Alone in Teams meeting for %ds (leave at %ds, "
                            "count=%s)",
                            alone_seconds, ALONE_GRACE_SECONDS, tcount,
                        )
                        if alone_seconds >= ALONE_GRACE_SECONDS:
                            self.log.info(
                                "Ending capture: everyone else left the meeting"
                            )
                            return
                    elif alone_by_caption:
                        self.log.info(
                            "Ending capture: no caption activity for %ds "
                            "(everyone likely left)", int(idle_for),
                        )
                        return
                    elif tcount is not None and tcount >= 2:
                        # Others are definitively present again — reset.
                        alone_seconds = 0
                    # If tcount is None (count unreadable), keep the current
                    # alone_seconds instead of resetting, so an occasional
                    # unreadable poll cannot prevent the leave from firing.
                except Exception:
                    alone_seconds = 0
            elif self._tracker and self._tracker.peak_count >= 2:
                try:
                    roster_fresh = (
                        self._tracker.roster_age_seconds is not None
                        and self._tracker.roster_age_seconds < 30
                    )
                    roster_alone = self._tracker.dom_present_count <= 1
                    tiles = await self._tracker.visible_tile_count()
                    tiles_alone = tiles is not None and tiles <= 1
                    # The video-tile count is queried directly against
                    # [data-participant-id] and does NOT depend on the
                    # People panel being open at all — unlike the DOM
                    # roster, it can never go stale just because a selector
                    # or button-label match failed. Treat it as the primary
                    # trustworthy signal: require it to say "alone", and use
                    # the roster only to CONFIRM when it's actually fresh —
                    # never to veto tiles_alone just because the roster
                    # happens to be stale. Requiring roster_fresh as a hard
                    # AND condition here previously meant a single broken
                    # panel-open attempt could freeze the roster forever and
                    # block this whole feature from ever firing.
                    if tiles_alone and (not roster_fresh or roster_alone):
                        alone_seconds += check_interval
                        self.log.info(
                            "Alone in meeting for %ds (leave at %ds)",
                            alone_seconds, ALONE_GRACE_SECONDS,
                        )
                        if alone_seconds >= ALONE_GRACE_SECONDS:
                            self.log.info(
                                "Ending capture: everyone else left the meeting"
                            )
                            return
                    else:
                        alone_seconds = 0
                except Exception:
                    alone_seconds = 0
            try:
                await asyncio.wait_for(self._stop_requested.wait(), timeout=check_interval)
            except asyncio.TimeoutError:
                pass
            elapsed += check_interval
        self.log.info("Ending capture: max duration reached")

    async def _transcribe(self) -> Transcript:
        self._set_state(SessionState.TRANSCRIBING)
        
        has_captions = bool(self._captions and self._captions.captions)
        mode = self.meeting.transcript_source
        
        transcript = None
        
        if mode in ("captions_first", "captions_only") and has_captions:
            self.log.info("Using captions as transcript source")
            from app.services.captions.caption_transcript_builder import CaptionTranscriptBuilder
            builder = CaptionTranscriptBuilder()
            transcript = builder.build(self._captions.captions)
            self._metadata.transcript_source = "captions"
            self._emit_event("STAGE_PROGRESS", {
                "step": "captions_done",
                "segments": len(transcript.segments),
                "source": "captions"
            })
        elif mode == "captions_only":
            raise RuntimeError(
                "No captions were captured in captions-only mode. Nothing to transcribe. "
                "Check that Meet captions actually turned on and the caption language is set."
            )
        else:
            if not self._settings.audio_recording_enabled:
                raise RuntimeError(
                    "Audio recording is disabled, and no captions were captured. Nothing to transcribe."
                )
            self.log.info("Using Whisper for transcription")
            whisper = WhisperService(self.session_id)
            audio_path = self._dir / "audio.wav"
            
            # Validate audio first
            from app.services.recorder.audio_validator import validate_audio
            audio_validation = validate_audio(audio_path)
            self.log.info(
                "Audio validation: rms=%.4f, duration=%.2fs, silent=%s",
                audio_validation["rms"],
                audio_validation["duration_seconds"],
                audio_validation["is_silent"],
            )
            
            # Save audio validation metadata
            self._metadata.audio_rms = audio_validation["rms"]
            self._metadata.audio_duration = audio_validation["duration_seconds"]
            self._metadata.audio_is_silent = audio_validation["is_silent"]

            if audio_validation["is_silent"]:
                self.log.warning("Audio is mostly silent")
            else:
                self.log.info("Audio looks good, starting transcription")

            transcript = await whisper.transcribe(audio_path, language=self.meeting.spoken_language)
            self._metadata.transcript_source = "whisper"
            self._emit_event("STAGE_PROGRESS", {
                "step": "whisper_done",
                "segments": len(transcript.segments),
                "language": transcript.language,
                "audio_rms": audio_validation["rms"],
                "audio_silent": audio_validation["is_silent"],
            })

        # Record the detected language
        self._metadata.detected_language = transcript.language
        self.log.info(
            "Detected meeting language: %s", transcript.language or "unknown"
        )

        await self.storage.save_transcript(self.session_id, transcript)
        return transcript

    async def _summarize(self, transcript: Transcript) -> MeetingSummary:
        self._set_state(SessionState.SUMMARIZING)
        # The report must follow the meeting's language. An explicit user
        # choice (e.g. forced English/Bangla) wins; otherwise we use the
        # language Whisper detected from the audio. This is what makes an
        # English meeting produce an English report.
        #
        # Caption-based transcripts have no detected language (Meet captions
        # carry no language tag), so `transcript.language` is None whenever
        # transcript_source is captions_first/captions_only. Without a
        # fallback, resolve_report_language() would silently default every
        # caption-based "auto" meeting to English, ignoring the language the
        # user actually chose when configuring the meeting. Fall back to the
        # meeting's configured spoken_language in that case.
        detected_or_spoken = transcript.language or self.meeting.spoken_language
        report_language = resolve_report_language(
            self.meeting.report_language, detected_or_spoken
        )
        self.log.info(
            "Report language resolved to '%s' (requested=%s, detected=%s, spoken=%s)",
            report_language, self.meeting.report_language, transcript.language,
            self.meeting.spoken_language,
        )
        summary = await SummaryService(
            self.session_id, language=report_language
        ).summarize(transcript)
        await self.storage.save_summary(self.session_id, summary)
        
        # Generate insights from captions
        if self._captions and self._captions.captions:
            from app.services.insights.insights_service import InsightsService
            insights = InsightsService(self.session_id).generate(self._captions.captions)
            await self.storage.save_insights(self.session_id, insights)
            self.log.info("Insights generated and saved")
        
        # Render the human-readable management report next to summary.json.
        try:
            from app.services.summary.report_builder import build_report

            metadata = self._metadata.build(self._tracker, self.state, self.error)
            report_md = build_report(
                metadata,
                summary,
                participant_events=self._tracker.events if self._tracker else None,
            )
            report_md_path = self._dir / "report.md"
            report_md_path.write_text(report_md, encoding="utf-8")
            self.log.info("Management report written to %s", report_md_path)
            
            # Save report.md metadata if backend supports it
            if hasattr(self.storage, "save_file"):
                try:
                    await self.storage.save_file(self.session_id, report_md_path, "report_md")
                except Exception as e:
                    self.log.warning("Failed to save report.md metadata: %s", e)
        except Exception as exc:
            self.log.error("Failed to write report.md: %s", exc)
        # Render the management PDF so the dashboard can serve it instantly.
        # Failure here must never fail the session.
        try:
            from app.services.report.report_service import ReportService

            metadata = self._metadata.build(self._tracker, self.state, self.error)
            report_pdf_path = self._dir / "report.pdf"
            await ReportService().build(
                metadata,
                summary,
                report_pdf_path,
                participant_events=self._tracker.events if self._tracker else None,
            )
            
            # Save report.pdf metadata if backend supports it
            if hasattr(self.storage, "save_file"):
                try:
                    await self.storage.save_file(self.session_id, report_pdf_path, "report_pdf")
                except Exception as e:
                    self.log.warning("Failed to save report.pdf metadata: %s", e)
        except Exception as exc:
            self.log.warning("PDF report generation failed: %s", exc)
        return summary

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _set_state(self, state: SessionState) -> None:
        now = utcnow()
        # Record how long the previous stage lasted.
        if self._stage_started_at is not None and self.state is not None:
            elapsed = (now - self._stage_started_at).total_seconds()
            self._stage_history[self.state.value] = elapsed
        self.state = state
        self._stage_started_at = now
        self._last_progress_at = now
        self.log.info("State -> %s", state.value)
        self._emit_event("STATE_CHANGE", {"to": state.value})

    def _emit_event(self, event_type: str, payload: dict) -> None:
        """Write a structured event to the persistent JSONL log.

        Fire-and-forget: OSError is swallowed so logging never breaks
        the pipeline.
        """
        self._event_log.emit(SessionEvent(
            session_id=self.session_id,
            stage=self.state.value if self.state else None,
            event_type=event_type,
            payload=payload,
        ))

    async def _configure_caption_language_when_ready(self) -> None:
        """Set the Meet spoken-caption language without delaying recording."""
        if self._bot is None or not self.meeting.spoken_language:
            return
        try:
            self.log.info(
                "Waiting for Meet caption UI before selecting spoken language: %s",
                self.meeting.spoken_language,
            )
            selected = await self._bot.configure_captions(
                spoken_language=self.meeting.spoken_language,
                translation_language=self.meeting.caption_translation_language,
            )
            if not selected:
                self.log.warning(
                    "Meet caption language could not be set; captions will use Meet's current language"
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.log.warning("Caption-language configuration failed: %s", exc)

    async def _cancel_caption_language_task(self) -> None:
        """Stop the background caption-language picker before closing Chrome."""
        task = self._caption_language_task
        self._caption_language_task = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            self.log.debug("Caption-language task cancelled")
        except Exception as exc:
            self.log.debug("Caption-language task ended during teardown: %s", exc)

    async def _persist_metadata(self) -> None:
        try:
            metadata = self._metadata.build(self._tracker, self.state, self.error)
            await self.storage.save_metadata(self.session_id, metadata, user_id=self.user_id)
        except Exception as exc:
            self.log.error("Failed to persist metadata: %s", exc)

    async def _safe_teardown(self) -> None:
        """Best-effort teardown used on cancellation."""
        await self._cancel_caption_language_task()
        for closer in (
            self._recorder.stop if self._recorder else None,
            self._captions.stop if self._captions else None,
            self._tracker.stop if self._tracker else None,
            self._bot.leave if self._bot else None,
            self._bot.stop if self._bot else None,
        ):
            if closer is None:
                continue
            try:
                await closer()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # Watchdog (Phase 5A — log-only, never blocks pipeline)             #
    # ------------------------------------------------------------------ #
    _TERMINAL_STATES = frozenset({
        SessionState.COMPLETED, SessionState.FAILED, SessionState.CANCELLED,
    })

    async def _watchdog_loop(self) -> None:
        """Background task: periodically check for stalled stages."""
        while True:
            try:
                await asyncio.sleep(self._settings.watchdog_check_interval)
            except asyncio.CancelledError:
                return
            if self._stage_started_at is None or self.state in self._TERMINAL_STATES:
                continue
            elapsed = (utcnow() - self._stage_started_at).total_seconds()
            threshold = self._watchdog_threshold_for(self.state)
            if threshold is not None and elapsed > threshold:
                self._emit_event("WATCHDOG_ALERT", {
                    "stage": self.state.value,
                    "elapsed_seconds": round(elapsed, 1),
                    "threshold_seconds": threshold,
                })
                self.log.warning(
                    "Watchdog: %s stalled for %.0fs (threshold=%ds)",
                    self.state.value, elapsed, threshold,
                )

    def _watchdog_threshold_for(self, state: SessionState) -> Optional[int]:
        """Return the watchdog threshold in seconds for a given stage."""
        return {
            SessionState.JOINING: self._settings.watchdog_join_timeout,
            SessionState.ACTIVE: self._settings.watchdog_active_stall,
            SessionState.TRANSCRIBING: self._settings.watchdog_transcribe_timeout,
            SessionState.SUMMARIZING: self._settings.watchdog_summarize_timeout,
        }.get(state)