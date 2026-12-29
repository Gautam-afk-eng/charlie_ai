"""High-speed Speech-to-Text engine using faster-whisper + CTranslate2 + VAD."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, Optional

try:
    import numpy as np
except Exception:
    np = None

from audio_stream import audio_buffer, decode_wav_base64, detect_voice_activity


class SpeechEngine:
    """Singleton thread-safe faster-whisper ASR engine with automatic hardware selection."""

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or os.environ.get("CHARLIE_WHISPER_MODEL", "base.en")
        self._lock = threading.Lock()
        self._model = None
        self.device = "cpu"
        self.compute_type = "int8"
        self.load_ms = 0
        self.last_error: Optional[str] = None
        self.stats: Dict[str, Any] = {
            "calls": 0,
            "avgVadMs": 0,
            "avgSttMs": 0,
            "avgTotalMs": 0,
        }

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            t0 = time.perf_counter()
            import ctranslate2
            from faster_whisper import WhisperModel

            cuda_ok = False
            try:
                cuda_ok = ctranslate2.get_cuda_device_count() > 0
            except Exception:
                cuda_ok = False

            if cuda_ok:
                try:
                    self._model = WhisperModel(self.model_name, device="cuda", compute_type="float16")
                    self.device = "cuda"
                    self.compute_type = "float16"
                except Exception as exc:
                    # Fallback cleanly to CPU INT8 if CUDA runtime libs (e.g. cuDNN) are missing
                    self.last_error = f"CUDA fallback to CPU INT8: {exc}"
                    self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8", cpu_threads=4)
                    self.device = "cpu"
                    self.compute_type = "int8"
            else:
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8", cpu_threads=4)
                self.device = "cpu"
                self.compute_type = "int8"

            self.load_ms = int((time.perf_counter() - t0) * 1000)
            return self._model

    def transcribe_pcm(
        self,
        pcm_f32: Any,
        *,
        is_partial: bool = False,
        session_id: Optional[str] = None,
        append_to_buffer: bool = False,
        initial_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        t_start = time.perf_counter()
        if np is None:
            return {
                "ok": False,
                "error": "numpy is not installed. Install dependencies from requirements.txt.",
                "text": "",
                "isPartial": is_partial,
                "isSpeech": False,
                "speechRatio": 0.0,
                "vadMs": 0,
                "sttMs": 0,
                "totalMs": 0,
                "device": self.device,
                "computeType": self.compute_type,
                "model": self.model_name,
            }
        vad_info = detect_voice_activity(pcm_f32, 16000)

        if session_id and append_to_buffer and pcm_f32.size > 0:
            audio_buffer.append(session_id, pcm_f32)
            pcm_to_run = audio_buffer.get_all(session_id)
        else:
            pcm_to_run = pcm_f32

        # Keep partial streaming fast by bounding sliding window to last 8 seconds
        if is_partial and pcm_to_run.size > 128000:
            pcm_to_run = pcm_to_run[-128000:]

        if pcm_to_run.size < 3200:  # < 0.2s
            return {
                "ok": True,
                "text": "",
                "isPartial": is_partial,
                "isSpeech": vad_info["isSpeech"],
                "speechRatio": vad_info["speechRatio"],
                "vadMs": vad_info["vadMs"],
                "sttMs": 0,
                "totalMs": int((time.perf_counter() - t_start) * 1000),
                "device": self.device,
                "computeType": self.compute_type,
                "model": self.model_name,
            }

        # Skip Whisper inference if the entire buffer is silence
        overall_vad = vad_info if pcm_to_run is pcm_f32 else detect_voice_activity(pcm_to_run, 16000)
        if not overall_vad["isSpeech"] and overall_vad["rms"] < 0.006:
            return {
                "ok": True,
                "text": "",
                "isPartial": is_partial,
                "isSpeech": False,
                "speechRatio": overall_vad["speechRatio"],
                "vadMs": overall_vad["vadMs"],
                "sttMs": 0,
                "totalMs": int((time.perf_counter() - t_start) * 1000),
                "device": self.device,
                "computeType": self.compute_type,
                "model": self.model_name,
            }

        try:
            model = self._ensure_model()
        except Exception as exc:
            self.last_error = str(exc)
            return {
                "ok": False,
                "error": f"Speech engine unavailable ({exc}). Install faster-whisper and ctranslate2.",
                "text": "",
                "isPartial": is_partial,
                "isSpeech": overall_vad["isSpeech"],
                "speechRatio": overall_vad["speechRatio"],
                "vadMs": overall_vad["vadMs"],
                "vadEngine": overall_vad.get("vadEngine", "rms"),
                "sttMs": 0,
                "totalMs": int((time.perf_counter() - t_start) * 1000),
                "device": self.device,
                "computeType": self.compute_type,
                "model": self.model_name,
            }
        t_stt = time.perf_counter()
        with self._lock:
            kwargs: Dict[str, Any] = {
                "language": "en",
                "beam_size": 1 if is_partial else 3,
                "best_of": 1 if is_partial else 2,
                "temperature": 0.0,
                "vad_filter": True,
                "vad_parameters": {"min_silence_duration_ms": 380},
                "condition_on_previous_text": not is_partial,
            }
            if initial_prompt:
                kwargs["initial_prompt"] = str(initial_prompt)[:320]
            segments, _info = model.transcribe(pcm_to_run, **kwargs)
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        stt_ms = int((time.perf_counter() - t_stt) * 1000)
        total_ms = int((time.perf_counter() - t_start) * 1000)

        if not is_partial and session_id:
            audio_buffer.clear(session_id)

        n = self.stats["calls"]
        self.stats["calls"] = n + 1
        self.stats["avgVadMs"] = round((self.stats["avgVadMs"] * n + overall_vad["vadMs"]) / (n + 1))
        self.stats["avgSttMs"] = round((self.stats["avgSttMs"] * n + stt_ms) / (n + 1))
        self.stats["avgTotalMs"] = round((self.stats["avgTotalMs"] * n + total_ms) / (n + 1))

        return {
            "ok": True,
            "text": text,
            "isPartial": is_partial,
            "isSpeech": overall_vad["isSpeech"],
            "speechRatio": overall_vad["speechRatio"],
            "vadMs": overall_vad["vadMs"],
            "vadEngine": overall_vad.get("vadEngine", "rms"),
            "sttMs": stt_ms,
            "totalMs": total_ms,
            "device": self.device,
            "computeType": self.compute_type,
            "model": self.model_name,
        }

    def transcribe_base64(
        self,
        audio_b64: str,
        *,
        is_partial: bool = False,
        session_id: Optional[str] = None,
        append_to_buffer: bool = False,
        initial_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        pcm_f32, _ = decode_wav_base64(audio_b64)
        return self.transcribe_pcm(
            pcm_f32,
            is_partial=is_partial,
            session_id=session_id,
            append_to_buffer=append_to_buffer,
            initial_prompt=initial_prompt,
        )

    def availability(self) -> Dict[str, Any]:
        try:
            if np is None:
                raise ImportError("numpy is missing")
            import ctranslate2
            import faster_whisper  # noqa: F401
            cuda_ok = False
            try:
                cuda_ok = ctranslate2.get_cuda_device_count() > 0
            except Exception:
                cuda_ok = False
            return {
                "available": True,
                "model": self.model_name,
                "loaded": self._model is not None,
                "device": self.device if self._model else ("cuda" if cuda_ok else "cpu"),
                "computeType": self.compute_type,
                "loadMs": self.load_ms,
                "stats": self.stats,
            }
        except Exception as exc:
            return {
                "available": False,
                "model": self.model_name,
                "loaded": False,
                "error": str(exc),
            }

    def benchmark(self) -> Dict[str, Any]:
        if np is None:
            return {"ok": False, "error": "numpy is missing", "model": self.model_name}
        try:
            model = self._ensure_model()
        except Exception as exc:
            return {"ok": False, "error": str(exc), "model": self.model_name}
        # Run a quick 1-second synthetic silence/tone benchmark to measure warm inference overhead
        t0 = time.perf_counter()
        dummy = np.zeros(16000, dtype=np.float32)
        with self._lock:
            list(model.transcribe(dummy, language="en", beam_size=1, vad_filter=False)[0])
        warm_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "model": self.model_name,
            "device": self.device,
            "computeType": self.compute_type,
            "loadMs": self.load_ms,
            "warm1sMs": warm_ms,
            "stats": self.stats,
            "note": self.last_error,
        }


speech_engine = SpeechEngine()
