from collections import defaultdict
from typing import Optional

from app.infrastructure.utils.logger import session_logger
from app.infrastructure.utils.models import CaptionEntry, MeetingInsights, SpeakerStats


class InsightsService:
    """Generates caption-based analytics and insights for meetings."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.log = session_logger(__name__, session_id)

    def generate(self, captions: list[CaptionEntry]) -> MeetingInsights:
        """Generate insights from caption entries."""
        if not captions:
            self.log.warning("No captions available; returning empty insights")
            return MeetingInsights(
                session_id=self.session_id,
                speaker_stats=[],
                top_speaker=None,
                total_captions=0,
                total_characters=0
            )

        # Calculate speaker stats
        speaker_char_counts: defaultdict[str, int] = defaultdict(int)
        speaker_caption_counts: defaultdict[str, int] = defaultdict(int)
        total_characters = 0

        for caption in captions:
            text_length = len(caption.text)
            speaker_char_counts[caption.speaker] += text_length
            speaker_caption_counts[caption.speaker] += 1
            total_characters += text_length

        # Build speaker stats list
        speaker_stats_list: list[SpeakerStats] = []
        for speaker in speaker_char_counts.keys():
            char_count = speaker_char_counts[speaker]
            caption_count = speaker_caption_counts[speaker]
            participation_percentage = (char_count / total_characters) * 100 if total_characters > 0 else 0.0
            speaker_stats_list.append(
                SpeakerStats(
                    speaker=speaker,
                    total_characters=char_count,
                    caption_count=caption_count,
                    participation_percentage=participation_percentage
                )
            )

        # Sort by character count descending
        speaker_stats_list.sort(key=lambda x: x.total_characters, reverse=True)

        # Determine top speaker
        top_speaker = speaker_stats_list[0].speaker if speaker_stats_list else None

        self.log.info(
            "Generated insights: %d speakers, %d captions, %d total characters",
            len(speaker_stats_list),
            len(captions),
            total_characters
        )

        return MeetingInsights(
            session_id=self.session_id,
            speaker_stats=speaker_stats_list,
            top_speaker=top_speaker,
            total_captions=len(captions),
            total_characters=total_characters
        )
