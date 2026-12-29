"""Audio stream decoding, Voice Activity Detection (VAD), and per-session buffering."""

from __future__ import annotations

import base64
import io
import threading
import time
import wave
from typing import Any, Dict, List, Optional, Tuple

try:
    import numpy as np
except Exception:
    np = None

try:
    import webrtcvad
except Exception:
    webrtcvad = None

_SILERO_MODEL = None
_SILERO_LOCK = threading.Lock()
_SILERO_TRIED = False


def _get_silero_vad():
    """Lazily load Silero VAD once if silero_vad + torch are installed."""
    global _SILERO_MODEL, _SILERO_TRIED
    if _SILERO_TRIED:
        return _SILERO_MODEL
    with _SILERO_LOCK:
        if _SILERO_TRIED:
            return _SILERO_MODEL
        _SILERO_TRIED = True
        try:
            from silero_vad import load_silero_vad
            _SILERO_MODEL = load_silero_vad(onnx=True)
        except Exception:
            try:
                from silero_vad import load_silero_vad
                _SILERO_MODEL = load_silero_vad()
            except Exception:
                _SILERO_MODEL = None
        return _SILERO_MODEL


def decode_wav_base64(audio_b64: str) -> Tuple[Any, int]:
    """Decode base64 WAV or raw int16 PCM into float32 mono 16kHz numpy array."""
    if np is None:
        raise RuntimeError("numpy is required for audio decoding.")
    raw = base64.b64decode(audio_b64.split(",")[-1])
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sampwidth == 2:
            arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif sampwidth == 4:
            arr = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            arr = np.frombuffer(frames, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
        if n_channels > 1:
            arr = arr.reshape(-1, n_channels).mean(axis=1)
        if sr != 16000 and len(arr) > 0:
            new_len = max(1, int(round(len(arr) * 16000 / sr)))
            arr = np.interp(np.linspace(0, len(arr) - 1, new_len), np.arange(len(arr)), arr).astype(np.float32)
        return arr, 16000

    # Fallback: treat as 16kHz int16 PCM
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return arr, 16000


def detect_voice_activity(pcm_f32: Any, sample_rate: int = 16000, rms_threshold: float = 0.012) -> Dict[str, float | bool | str]:
    """Run fast frame-level VAD (Silero VAD -> webrtcvad -> RMS energy) on 16kHz mono float32 audio."""
    t0 = time.perf_counter()
    if np is None or pcm_f32 is None or getattr(pcm_f32, "size", 0) == 0:
        return {"isSpeech": False, "speechRatio": 0.0, "rms": 0.0, "vadMs": 0, "vadEngine": "none"}

    rms = float(np.sqrt(np.mean(np.square(pcm_f32))))
    peak = float(np.max(np.abs(pcm_f32)))

    speech_ratio = 0.0
    vad_engine = "rms"

    silero = _get_silero_vad() if sample_rate == 16000 else None
    if silero is not None and pcm_f32.size >= 512:
        try:
            import torch
            win = 512  # 32 ms at 16kHz
            total_win = len(pcm_f32) // win
            if total_win > 0:
                probs = []
                for i in range(total_win):
                    chunk = torch.from_numpy(pcm_f32[i * win : (i + 1) * win].copy())
                    probs.append(float(silero(chunk, 16000).item()))
                voiced = sum(1 for p in probs if p >= 0.45)
                speech_ratio = voiced / total_win
                vad_engine = "silero-vad"
        except Exception:
            speech_ratio = 0.0
            vad_engine = "rms"

    if vad_engine == "rms" and webrtcvad is not None and sample_rate in (8000, 16000, 32000, 48000):
        vad = webrtcvad.Vad(2)
        frame_samples = int(sample_rate * 0.02)  # 20 ms
        pcm_i16 = np.clip(pcm_f32 * 32767.0, -32768, 32767).astype(np.int16)
        total_frames = len(pcm_i16) // frame_samples
        if total_frames > 0:
            voiced = 0
            for i in range(total_frames):
                chunk = pcm_i16[i * frame_samples : (i + 1) * frame_samples].tobytes()
                try:
                    if vad.is_speech(chunk, sample_rate):
                        voiced += 1
                except Exception:
                    pass
            speech_ratio = voiced / total_frames
            vad_engine = "webrtcvad"

    is_speech = (rms >= rms_threshold) or (speech_ratio >= 0.12 and peak >= 0.02)
    vad_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "isSpeech": bool(is_speech),
        "speechRatio": round(float(speech_ratio), 3),
        "rms": round(rms, 5),
        "vadMs": vad_ms,
        "vadEngine": vad_engine,
    }


class AudioStreamBuffer:
    """Thread-safe per-session audio chunk accumulator for streaming segmentation."""

    def __init__(self):
        self._lock = threading.Lock()
        self._buffers: Dict[str, List[Any]] = {}
        self._last_text: Dict[str, str] = {}

    def append(self, session_id: str, chunk: Any) -> int:
        with self._lock:
            buf = self._buffers.setdefault(session_id, [])
            buf.append(chunk)
            return sum(len(x) for x in buf)

    def get_all(self, session_id: str) -> Any:
        with self._lock:
            buf = self._buffers.get(session_id, [])
            if np is None:
                return []
            if not buf:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(buf)

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._buffers.pop(session_id, None)
            self._last_text.pop(session_id, None)


audio_buffer = AudioStreamBuffer()
