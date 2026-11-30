"""Blocking WAV and PCM playback that another thread can stop (CAP-0167 C §4).

Audio is written in 50 ms blocks (``playback_control``) and every playback has its own
stop flag: ``stop_playback`` sets them, and the playing thread aborts and closes its own
stream. ``sounddevice.stop()`` from another thread closed the stream a second time while
``sd.play(blocking=True)`` closed it too, which corrupted the heap (native-e2e C-03).
"""

from __future__ import annotations

import threading
import wave
from pathlib import Path

import numpy as np

from lianiq.audio.playback_control import play_pcm_interruptible, write_blocks

_ACTIVE: set[threading.Event] = set()
_ACTIVE_LOCK = threading.Lock()


def play_wav(path: Path, output_device: int | None = None, *, auto_convert: bool = False) -> None:
    """Play a 16-bit WAV, blocking; ``auto_convert`` opens a WASAPI index (CAP-0168 §4).

    With ``auto_convert`` WASAPI shared mode converts the WAV rate; a device that rejects
    it gets the audio resampled to its own rate by ``resampler.py`` (spec §9 T3).
    """
    try:
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError("sounddevice is not installed") from exc
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    if sample_width != 2:
        raise RuntimeError(f"Unsupported WAV sample width: {sample_width * 8} bit")
    audio = np.frombuffer(frames, dtype=np.int16)
    if channels > 1:
        audio = audio.reshape(-1, channels)
    _play(sd, audio, sample_rate, output_device, auto_convert)


def play_pcm(
    audio: np.ndarray, sample_rate: int, output_device: int | None = None, *, auto_convert=False
) -> None:
    """Play in-memory 16-bit PCM (frames or frames-by-channels), blocking; no file is read.

    The CAP-0177 meeting plays synthesised speech this way, so no audio file is written.
    """
    try:
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError("sounddevice is not installed") from exc
    _play(sd, np.asarray(audio, dtype=np.int16), sample_rate, output_device, auto_convert)


def stop_playback() -> None:
    """End every blocking ``play_wav`` or ``play_pcm`` from another thread (CAP-0167 C §4);
    each returns normally within one block."""
    with _ACTIVE_LOCK:
        for stop in _ACTIVE:
            stop.set()


def _play(sd, audio: np.ndarray, sample_rate: int, output_device, auto_convert: bool) -> None:
    stop = threading.Event()
    with _ACTIVE_LOCK:
        _ACTIVE.add(stop)
    try:
        if auto_convert and output_device is not None:
            play_pcm_interruptible(audio, sample_rate, output_device, stop)
            return
        frames = audio.reshape(-1, 1) if audio.ndim == 1 else audio
        write_blocks(sd, frames, sample_rate, output_device, None, stop)
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE.discard(stop)
