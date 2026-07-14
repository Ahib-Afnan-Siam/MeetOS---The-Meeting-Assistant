"""Markdown report builder.

Turns a MeetingMetadata + MeetingSummary into a human-readable
markdown management report (report.md).  The PDF is built separately
by report.report_service using this same data.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.infrastructure.utils.models import (
    MeetingMetadata,
    MeetingSummary,
    ParticipantAction,
    ParticipantEvent,
)


def _fmt_duration(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s"


def _fmt_dt(dt) -> str:
    if not dt:
        return "—"
    return dt.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")


def _fmt_time(dt: Optional[datetime]) -> str:
    if not dt:
        return "—"
    return dt.astimezone(timezone.utc).strftime("%H:%M:%S")


def build_attendance_rows(
    events: list[ParticipantEvent],
    meeting_end: Optional[datetime] = None,
) -> list[dict]:
    """Fold the join/leave event timeline into one row per participant.

    Returns, in first-join order, dicts with:
      name          display name
      first_join    datetime of the first JOIN
      last_leave    datetime of the last LEAVE, or None if present till end
      total_seconds time actually spent in the meeting (sums re-joins)
      rejoined      True if the person joined more than once

    Dedupe is case-insensitive ("sayem biswas" == "Sayem Biswas"). A JOIN
    with no matching LEAVE is closed at meeting_end when provided, so the
    duration column is still meaningful for people who stayed till the end.
    """
    rows: dict[str, dict] = {}
    order: list[str] = []
    for e in events:
        key = e.name.lower()
        row = rows.get(key)
        if row is None:
            row = {
                "name": e.name,
                "first_join": None,
                "last_leave": None,
                "total_seconds": 0.0,
                "rejoined": False,
                "_open": None,
                "_joins": 0,
            }
            rows[key] = row
            order.append(key)
        if e.action == ParticipantAction.JOIN:
            if row["_open"] is None:
                row["_open"] = e.timestamp
                row["_joins"] += 1
                if row["first_join"] is None:
                    row["first_join"] = e.timestamp
        else:  # LEAVE
            if row["_open"] is not None:
                row["total_seconds"] += max(
                    0.0, (e.timestamp - row["_open"]).total_seconds()
                )
                row["_open"] = None
            row["last_leave"] = e.timestamp
    for key in order:
        row = rows[key]
        if row["_open"] is not None:
            # Still in the meeting when tracking stopped.
            if meeting_end is not None:
                row["total_seconds"] += max(
                    0.0, (meeting_end - row["_open"]).total_seconds()
                )
            row["last_leave"] = None  # present till the end
        row["rejoined"] = row["_joins"] > 1
        row.pop("_open")
        row.pop("_joins")
    return [rows[k] for k in order]


def build_report(
    metadata: MeetingMetadata,
    summary: MeetingSummary,
    participant_events: Optional[list[ParticipantEvent]] = None,
) -> str:
    """Return a markdown string for the meeting report."""
    lines: list[str] = []

    # ── Header ──────────────────────────────────────────────────────────
    lines.append(f"# Meeting Report: {metadata.title}\n")
    lines.append(f"**Date:** {_fmt_dt(metadata.actual_start)}")
    lines.append(f"**Duration:** {_fmt_duration(metadata.duration_seconds)}")
    lines.append(f"**Total Attendees:** {len(metadata.unique_participants)}")
    lines.append(
        f"**Overall tone:** {(summary.sentiment or '—').capitalize()}"
    )
    lines.append("\n---\n")

    # ── Meeting Objective ───────────────────────────────────────────────
    if summary.meeting_objective:
        lines.append("## Meeting Objective")
        lines.append(summary.meeting_objective)
        lines.append("\n")

    # ── Executive Summary ────────────────────────────────────────────────
    lines.append("## Executive Summary")
    lines.append(summary.overview or "—")

    # ── Key Discussion Points ────────────────────────────────────────────
    if summary.key_points:
        lines.append("\n## Key Discussion Points")
        for p in summary.key_points:
            lines.append(f"- {p}")

    # ── Decisions ───────────────────────────────────────────────────────
    if summary.decisions:
        lines.append("\n## Decisions Made")
        for d in summary.decisions:
            lines.append(f"- {d}")

    # ── Action Items ─────────────────────────────────────────────────────
    if summary.action_items:
        lines.append("\n## Action Items")
        lines.append("| # | Action | Owner | Due |")
        lines.append("|---|--------|-------|-----|")
        for i, a in enumerate(summary.action_items, start=1):
            lines.append(
                f"| {i} | {a.description} | {a.owner or '—'} | {a.due or '—'} |"
            )

    # ── Risks & Open Questions ───────────────────────────────────────────
    if summary.risks:
        lines.append("\n## Risks & Open Questions")
        for r in summary.risks:
            lines.append(f"- {r}")

    # ── Next Steps ───────────────────────────────────────────────────────
    if summary.next_steps:
        lines.append("\n## Next Steps")
        for n in summary.next_steps:
            lines.append(f"- {n}")

    # ── Participants ─────────────────────────────────────────────────────
    # Everyone present in the meeting, whether they spoke or not. When the
    # join/leave event timeline is available it is rendered as a full table
    # (who joined, when, when they left, and how long they were present —
    # re-joins are summed). Otherwise fall back to the plain roster list.
    attendance_rows = (
        build_attendance_rows(participant_events, metadata.actual_end)
        if participant_events
        else []
    )
    if attendance_rows:
        lines.append(f"\n## Participants ({len(attendance_rows)})")
        lines.append("| # | Name | Joined | Left | Time in meeting |")
        lines.append("|---|------|--------|------|-----------------|")
        for i, row in enumerate(attendance_rows, start=1):
            name = row["name"] + (" ↺" if row["rejoined"] else "")
            left = (
                _fmt_time(row["last_leave"])
                if row["last_leave"] is not None
                else "till end"
            )
            lines.append(
                f"| {i} | {name} | {_fmt_time(row['first_join'])} | {left} | "
                f"{_fmt_duration(row['total_seconds'])} |"
            )
        lines.append("\n*All times UTC. ↺ = rejoined during the meeting.*")
    elif metadata.unique_participants:
        lines.append(f"\n## Attendance ({len(metadata.unique_participants)})")
        for name in metadata.unique_participants:
            lines.append(f"- {name}")

    # ── Footer ───────────────────────────────────────────────────────────
    lines.append(
        f"\n---\n*Generated automatically by Meeting AI Assistant · "
        f"session `{metadata.session_id}`*"
    )

    return "\n".join(lines)