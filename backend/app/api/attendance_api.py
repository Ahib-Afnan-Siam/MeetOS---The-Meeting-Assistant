"""Attendance Excel report endpoint.

Registers GET /meetings/{session_id}/attendance.xlsx which builds (on
demand) and downloads an Excel attendance sheet for a finished meeting:
one row per participant with joined/left times and time-in-meeting,
folded from participant_timeline.json (re-joins are summed).

Wire-up (one line inside create_app() in dashboard_api.py, anywhere after
the helpers are defined):

    from app.api.attendance_api import register_attendance_routes
    register_attendance_routes(app, manager, settings, get_current_user, _get_scheduled_meeting)
"""

from __future__ import annotations

import json
from datetime import timezone
from typing import Callable, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.infrastructure.utils.models import ParticipantEvent
from app.services.summary.report_builder import build_attendance_rows


def _fmt_hms(dt) -> str:
    if not dt:
        return "-"
    return dt.astimezone(timezone.utc).strftime("%H:%M:%S")


def _fmt_dur(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s"


def _build_attendance_xlsx(path, meta, events: list[ParticipantEvent]) -> None:
    """Write the attendance workbook to `path`."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    FONT = "Arial"
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"

    title = getattr(meta, "title", None) or "Meeting"
    start = getattr(meta, "actual_start", None)
    duration = getattr(meta, "duration_seconds", 0) or 0

    # ── Header block ────────────────────────────────────────────────
    ws["A1"] = "Attendance Report"
    ws["A1"].font = Font(name=FONT, size=14, bold=True)
    ws["A2"] = "Meeting:"
    ws["B2"] = title
    ws["A3"] = "Date:"
    ws["B3"] = (
        start.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC") if start else "-"
    )
    ws["A4"] = "Duration:"
    ws["B4"] = _fmt_dur(duration)
    ws["A5"] = "Total attendees:"
    for r in (2, 3, 4, 5):
        ws[f"A{r}"].font = Font(name=FONT, bold=True)
        ws[f"B{r}"].font = Font(name=FONT)

    # ── Table ───────────────────────────────────────────────────────
    header_row = 7
    headers = ["#", "Name", "Joined (UTC)", "Left (UTC)", "Time in meeting"]
    head_fill = PatternFill("solid", start_color="1F3864")
    thin = Side(style="thin", color="B9C4D0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col, text in enumerate(headers, start=1):
        c = ws.cell(row=header_row, column=col, value=text)
        c.font = Font(name=FONT, bold=True, color="FFFFFF")
        c.fill = head_fill
        c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center")

    rows = build_attendance_rows(events, getattr(meta, "actual_end", None))
    r = header_row
    for i, row in enumerate(rows, start=1):
        r = header_row + i
        left = _fmt_hms(row["last_leave"]) if row["last_leave"] is not None else "till end"
        values = [
            i,
            row["name"],
            _fmt_hms(row["first_join"]),
            left,
            _fmt_dur(row["total_seconds"]),
        ]
        for col, v in enumerate(values, start=1):
            c = ws.cell(row=r, column=col, value=v)
            c.font = Font(name=FONT)
            c.border = border
            if col in (1, 3, 4, 5):
                c.alignment = Alignment(horizontal="center")

    # Attendee count derives from the table itself, so the sheet stays
    # correct if rows are ever edited by hand.
    if rows:
        ws["B5"] = f"=COUNTA(B{header_row + 1}:B{r})"
    else:
        ws["B5"] = 0
    ws["B5"].font = Font(name=FONT)

    widths = {1: 5, 2: 32, 3: 14, 4: 14, 5: 17}
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    wb.save(path)


def register_attendance_routes(
    app: FastAPI,
    manager,
    settings,
    get_current_user: Callable,
    get_scheduled_meeting: Callable[[str, Optional[int]], object],
) -> None:
    @app.get("/meetings/{session_id}/attendance.xlsx")
    async def get_attendance_xlsx(session_id: str, current_user=Depends(get_current_user)):
        """Download the attendance Excel report; built on demand."""
        user_id = current_user.get("user_id")
        if get_scheduled_meeting(session_id, user_id) is not None:
            raise HTTPException(
                status_code=404, detail="Attendance not available for scheduled meeting"
            )
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")

        session_dir = settings.session_dir(session_id)

        # Load the join/leave timeline. Primary source: the timeline file
        # written by the tracker. Fallback: metadata's unique_participants
        # (names only, no times) so the report still works for old meetings.
        events: list[ParticipantEvent] = []
        timeline_path = session_dir / "participant_timeline.json"
        if timeline_path.exists():
            try:
                raw = json.loads(timeline_path.read_text(encoding="utf-8"))
                events = [ParticipantEvent(**e) for e in raw if isinstance(e, dict)]
            except Exception:
                events = []

        meta = await manager.storage.load_metadata(session_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="Meeting metadata not found")

        if not events and getattr(meta, "unique_participants", None):
            # Names-only fallback: synthesise a bare join per participant so
            # at least the roster appears (times will show as "-"/"till end").
            events = [ParticipantEvent(name=n, action="join") for n in meta.unique_participants]
        if not events:
            raise HTTPException(status_code=404, detail="No participant data for this meeting")

        xlsx_path = session_dir / "attendance.xlsx"
        try:
            _build_attendance_xlsx(xlsx_path, meta, events)
        except ImportError:
            raise HTTPException(
                status_code=500,
                detail="openpyxl is not installed on the server (pip install openpyxl)",
            )

        if hasattr(manager.storage, "save_file"):
            try:
                await manager.storage.save_file(session_id, xlsx_path, "attendance_xlsx")
            except Exception:
                pass

        return FileResponse(
            path=str(xlsx_path),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=f"attendance-{session_id}.xlsx",
        )