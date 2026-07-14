#!/usr/bin/env python
"""List all available audio input devices for PyAudio.

Use this to find the index of your VB-CABLE (or other virtual input device)
for setting AUDIO_INPUT_DEVICE_INDEX in .env.
"""

import sys

try:
    import pyaudio
except ImportError:
    print("PyAudio not installed! Install with: pip install pyaudio")
    sys.exit(1)

audio = pyaudio.PyAudio()

print("Available input devices:")
print("-" * 80)

for i in range(audio.get_device_count()):
    info = audio.get_device_info_by_index(i)
    if info.get("maxInputChannels", 0) > 0:
        name = info.get("name", "Unknown")
        print(f"  Index {i}: {name}")
        print(f"    Input channels: {info['maxInputChannels']}")
        print(f"    Default sample rate: {int(info['defaultSampleRate'])}")
        print()

audio.terminate()
