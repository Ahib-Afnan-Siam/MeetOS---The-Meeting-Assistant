"""Audio validation for meeting recordings."""

import wave
import struct
import numpy as np
from pathlib import Path
from typing import Dict, Tuple


def validate_audio(audio_path: Path) -> Dict[str, any]:
    """Validate audio file by checking RMS and silence.

    Returns:
        dict with keys:
            - rms: root mean square of audio amplitude
            - duration_seconds: total duration of audio
            - is_silent: bool indicating if audio is mostly silent
            - sample_rate: sample rate of audio
            - channels: number of channels
    """
    if not audio_path.exists():
        return {
            "rms": 0.0,
            "duration_seconds": 0.0,
            "is_silent": True,
            "sample_rate": 0,
            "channels": 0,
            "error": "Audio file not found"
        }

    try:
        with wave.open(str(audio_path), 'rb') as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            num_frames = wf.getnframes()
            duration = num_frames / sample_rate if sample_rate > 0 else 0

            if num_frames == 0:
                return {
                    "rms": 0.0,
                    "duration_seconds": 0.0,
                    "is_silent": True,
                    "sample_rate": sample_rate,
                    "channels": channels,
                    "error": "Empty audio file"
                }

            frames = wf.readframes(num_frames)

            # Convert bytes to numpy array
            if sample_width == 2:
                dtype = np.int16
            elif sample_width == 4:
                dtype = np.int32
            else:
                # Default to 16-bit
                dtype = np.int16

            audio = np.frombuffer(frames, dtype=dtype)

            # Handle stereo by converting to mono
            if channels > 1:
                audio = audio.reshape(-1, channels).mean(axis=1)

            # Normalize to [-1, 1] for RMS calculation
            max_val = np.iinfo(dtype).max
            audio = audio.astype(np.float64) / max_val

            # Calculate RMS
            rms = np.sqrt(np.mean(np.square(audio)))

            # Check if audio is silent (threshold may need tuning)
            silence_threshold = 0.002
            is_silent = rms < silence_threshold

            return {
                "rms": float(rms),
                "duration_seconds": float(duration),
                "is_silent": bool(is_silent),
                "sample_rate": int(sample_rate),
                "channels": int(channels),
                "error": None
            }
    except Exception as e:
        return {
            "rms": 0.0,
            "duration_seconds": 0.0,
            "is_silent": True,
            "sample_rate": 0,
            "channels": 0,
            "error": str(e)
        }
