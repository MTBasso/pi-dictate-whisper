#!/usr/bin/env python3
"""pi-dictate-whisper: local batch transcription for pi-dictate.

Replaces pi-dictate's Deepgram streaming backend. Invoked once per dictation,
after recording stops: `pi-dictate-whisper.py <path-to-wav>` prints the
transcript to stdout and exits 0, or prints an error to stderr and exits
non-zero.

Runs on CPU by design (int8, matching the physical core count, not
hyperthreads) so it never competes with llama-router's GPU-resident model for
VRAM -- dictation and local-LLM subagent work can happen at the same time.
"""

import os
import sys
import wave

import numpy as np

MODEL_SIZE = os.environ.get("PI_DICTATE_WHISPER_MODEL", "base")
CPU_THREADS = int(os.environ.get("PI_DICTATE_WHISPER_THREADS", "6"))


def _load_pcm16_mono(wav_path: str) -> np.ndarray:
    """Decode a 16-bit PCM WAV to a float32 array in [-1, 1], resampled to 16kHz.

    Bypasses faster-whisper's default PyAV-based decode path entirely: the
    PyAV build available for this Python/ffmpeg combination (av 19.x) dropped
    the `metadata_errors` kwarg faster-whisper 1.2.1 still passes, and older
    PyAV versions fail to build from source against this system's newer
    ffmpeg headers. pi-dictate always writes 16kHz/16-bit/mono PCM, so decoding
    with the stdlib `wave` module avoids the dependency entirely.
    """
    with wave.open(wav_path, "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError(f"expected 16-bit PCM, got {wf.getsampwidth() * 8}-bit")
        channels = wf.getnchannels()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != 16000:
        # Simple linear resample -- pi-dictate always records at 16000, so this
        # is a safety net, not the common path.
        duration = len(audio) / rate
        target_len = int(duration * 16000)
        audio = np.interp(
            np.linspace(0, len(audio), target_len, endpoint=False),
            np.arange(len(audio)),
            audio,
        ).astype(np.float32)
    return audio


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: pi-dictate-whisper.py <wav-path>", file=sys.stderr)
        return 2

    wav_path = sys.argv[1]
    if not os.path.exists(wav_path):
        print(f"no such file: {wav_path}", file=sys.stderr)
        return 1

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print(
            "faster-whisper not installed in "
            "~/.local/share/pi-dictate-whisper/.venv",
            file=sys.stderr,
        )
        return 1

    model = WhisperModel(
        MODEL_SIZE,
        device="cpu",
        compute_type="int8",
        cpu_threads=CPU_THREADS,
    )
    audio = _load_pcm16_mono(wav_path)
    segments, _info = model.transcribe(
        audio,
        vad_filter=True,  # Silero VAD strips silence before inference
        word_timestamps=False,
    )
    text = " ".join(segment.text.strip() for segment in segments).strip()
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
