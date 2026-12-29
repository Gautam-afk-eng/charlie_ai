"""Configurable prohibited object detector built on YOLO detections."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

# COCO class IDs relevant to secondary electronic device detection
DEFAULT_PROHIBITED_COCO = {
    67: "Mobile Phone",
    63: "Laptop / Tablet",
    65: "Remote / Handheld Device",
}


class ProhibitedObjectDetector:
    """Detects secondary devices while allowing the candidate's primary interview computer."""

    def __init__(self, conf_threshold: float = 0.42, cooldown_sec: float = 8.0, allow_primary_laptop: bool = True):
        self.conf_threshold = conf_threshold
        self.cooldown_sec = cooldown_sec
        self.allow_primary_laptop = allow_primary_laptop
        self._lock = threading.Lock()
        self._last_alert_ts: Dict[str, Dict[str, float]] = {}

    def detect(
        self,
        session_id: str,
        yolo_result: Any,
        frame_w: int,
        frame_h: int,
        allow_primary_laptop: Optional[bool] = None,
    ) -> Dict[str, Any]:
        detected: List[Dict[str, Any]] = []
        laptop_hits: List[Dict[str, Any]] = []
        allow_laptop = self.allow_primary_laptop if allow_primary_laptop is None else bool(allow_primary_laptop)

        if yolo_result is not None and yolo_result.boxes is not None:
            boxes = yolo_result.boxes
            cls_list = boxes.cls.tolist() if boxes.cls is not None else []
            conf_list = boxes.conf.tolist() if boxes.conf is not None else []
            xyxy_list = boxes.xyxy.tolist() if boxes.xyxy is not None else []

            for cls_id, conf, xyxy in zip(cls_list, conf_list, xyxy_list):
                cid = int(cls_id)
                if cid not in DEFAULT_PROHIBITED_COCO or float(conf) < self.conf_threshold:
                    continue
                x1, y1, x2, y2 = xyxy
                entry = {
                    "classId": cid,
                    "category": DEFAULT_PROHIBITED_COCO[cid],
                    "confidence": round(float(conf), 2),
                    "bboxNorm": [
                        round(x1 / max(frame_w, 1), 4),
                        round(y1 / max(frame_h, 1), 4),
                        round(x2 / max(frame_w, 1), 4),
                        round(y2 / max(frame_h, 1), 4),
                    ],
                }
                if cid == 63:
                    laptop_hits.append(entry)
                else:
                    detected.append(entry)

        # Primary computer is allowed; flag only additional laptop(s)
        if laptop_hits:
            if not allow_laptop:
                detected.extend(laptop_hits)
            elif len(laptop_hits) > 1:
                for extra in laptop_hits[1:]:
                    extra["category"] = "Secondary Laptop / Tablet"
                    detected.append(extra)

        now = time.time()
        new_alerts: List[Dict[str, Any]] = []
        with self._lock:
            sess_alerts = self._last_alert_ts.setdefault(session_id, {})
            for item in detected:
                cat = item["category"]
                last_t = sess_alerts.get(cat, 0.0)
                if (now - last_t) >= self.cooldown_sec:
                    sess_alerts[cat] = now
                    new_alerts.append(item)

        return {
            "objects": detected,
            "newAlerts": new_alerts,
        }

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._last_alert_ts.pop(session_id, None)


object_detector = ProhibitedObjectDetector()
