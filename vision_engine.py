"""Ultralytics YOLO vision engine with thread-safe model caching and GPU/CPU support."""

from __future__ import annotations

import base64
import os
import threading
import time
from typing import Any, Dict, Optional

try:
    import cv2
except Exception:
    cv2 = None

try:
    import numpy as np
except Exception:
    np = None


class VisionEngine:
    """Singleton YOLO model manager + frame decoder for proctoring pipelines."""

    def __init__(self, weights: Optional[str] = None):
        self.weights = weights or os.environ.get("CHARLIE_YOLO_WEIGHTS", "yolov8n.pt")
        self._lock = threading.Lock()
        self._model = None
        self.device = "cpu"
        self.load_ms = 0
        self.last_error: Optional[str] = None

    def availability(self) -> Dict[str, Any]:
        try:
            import ultralytics  # noqa: F401
            import torch
            if cv2 is None or np is None:
                raise ImportError("opencv-python or numpy is missing")
            return {
                "available": True,
                "weights": self.weights,
                "loaded": self._model is not None,
                "device": self.device if self._model else ("cuda:0" if torch.cuda.is_available() else "cpu"),
                "loadMs": self.load_ms,
            }
        except Exception as exc:
            return {
                "available": False,
                "weights": self.weights,
                "loaded": False,
                "error": str(exc),
            }

    def ensure_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            t0 = time.perf_counter()
            import torch
            from ultralytics import YOLO

            self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
            self._model = YOLO(self.weights)
            try:
                self._model.to(self.device)
            except Exception:
                self.device = "cpu"
            self.load_ms = int((time.perf_counter() - t0) * 1000)
            return self._model

    @staticmethod
    def decode_frame_b64(frame_b64: str) -> Optional[Any]:
        if not frame_b64 or cv2 is None or np is None:
            return None
        raw = base64.b64decode(frame_b64.split(",")[-1])
        arr = np.frombuffer(raw, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return frame

    def track_and_detect(
        self,
        frame: Any,
        *,
        conf: float = 0.35,
        classes: Optional[list[int]] = None,
    ):
        model = self.ensure_model()
        with self._lock:
            results = model.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                conf=conf,
                classes=classes,
                verbose=False,
                device=self.device,
            )
        return results[0] if results else None


vision_engine = VisionEngine()
