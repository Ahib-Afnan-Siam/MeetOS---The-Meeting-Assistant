from app.infrastructure.utils.models import CaptionEntry, Transcript, TranscriptSegment


class CaptionTranscriptBuilder:
    """Builds a Transcript from caption entries."""

    def build(self, captions: list[CaptionEntry]) -> Transcript:
        """
        Convert caption entries into a Transcript object.
        Preserves speaker labels for better LLM performance.

        Meet's caption listener commits a line every time a speaker pauses
        for ~2.5s, so a single continuous turn often arrives as several
        short, fragmented CaptionEntry objects for the same speaker
        ("Rahim: Hi", "Rahim: how are you", "Rahim: today"). Feeding the LLM
        one choppy line per fragment makes the transcript harder to read and
        pushes the summary toward generic, disjointed output. Merge
        consecutive entries from the same speaker into a single coherent
        segment before handing the transcript to the summary service.
        """
        segments: list[TranscriptSegment] = []
        for c in captions:
            text = (c.text or "").strip()
            if not text:
                continue
            if segments and segments[-1].speaker == c.speaker:
                segments[-1].text = f"{segments[-1].text} {text}".strip()
            else:
                segments.append(
                    TranscriptSegment(
                        start=0.0,
                        end=0.0,
                        text=f"{c.speaker}: {text}",
                        speaker=c.speaker,
                    )
                )
        return Transcript(
            segments=segments,
            language=None
        )