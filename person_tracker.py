"""Single-person detection and ByteTrack continuity tracker (no facial recognition)."""

from __future__ import annotations

import threading
from typing import Any, Dict, List


class PersonTracker:
    """Tracks people per interview session with consecutive-frame confirmation."""

    def __init__(self, confirm_frames: int = 2):
        self.confirm_frames = confirm_frames
        self._lock = threading.Lock()
        self._state: Dict[str, Dict[str, Any]] = {}

    def evaluate(self, session_id: str, yolo_result: Any, frame_w: int, frame_h: int) -> Dict[str, Any]:
        boxes_out: List[Dict[str, Any]] = []
        tracking_ids: List[int] = []

        if yolo_result is not None and yolo_result.boxes is not None:
            boxes = yolo_result.boxes
            cls_list = boxes.cls.tolist() if boxes.cls is not None else []
            conf_list = boxes.conf.tolist() if boxes.conf is not None else []
            xyxy_list = boxes.xyxy.tolist() if boxes.xyxy is not None else []
            id_list = boxes.id.tolist() if boxes.id is not None else [None] * len(cls_list)

            for cls_id, conf, xyxy, tid in zip(cls_list, conf_list, xyxy_list, id_list):
                if int(cls_id) != 0:  # COCO 0 = person
                    continue
                tid_int = int(tid) if tid is not None else -1
                if tid_int >= 0:
                    tracking_ids.append(tid_int)
                x1, y1, x2, y2 = xyxy
                boxes_out.append({
                    "label": "Candidate" if len(boxes_out) == 0 else "Person",
                    "trackId": tid_int,
                    "confidence": round(float(conf), 2),
                    "bboxNorm": [
                        round(x1 / max(frame_w, 1), 4),
                        round(y1 / max(frame_h, 1), 4),
                        round(x2 / max(frame_w, 1), 4),
                        round(y2 / max(frame_h, 1), 4),
                    ],
                })

        raw_count = len(boxes_out)
        with self._lock:
            st = self._state.setdefault(
                session_id,
                {"zeroStreak": 0, "multiStreak": 0, "confirmed": "ONE_PERSON", "disappearances": 0},
            )
            if raw_count == 0:
                st["zeroStreak"] += 1
                st["multiStreak"] = 0
                if st["zeroStreak"] >= self.confirm_frames:
                    if st["confirmed"] != "ZERO_PEOPLE":
                        st["disappearances"] += 1
                    st["confirmed"] = "ZERO_PEOPLE"
            elif raw_count > 1:
                st["multiStreak"] += 1
                st["zeroStreak"] = 0
                if st["multiStreak"] >= self.confirm_frames:
                    st["confirmed"] = "MULTIPLE_PEOPLE"
            else:
                st["zeroStreak"] = 0
                st["multiStreak"] = 0
                st["confirmed"] = "ONE_PERSON"

            confirmed_state = st["confirmed"]
            disappearances = st["disappearances"]

        if confirmed_state == "ZERO_PEOPLE":
            msg = "Candidate not detected. Please return to the frame."
        elif confirmed_state == "MULTIPLE_PEOPLE":
            msg = "Multiple people detected. Please ensure that you are alone."
        else:
            msg = "Single candidate detected. Monitoring active."

        return {
            "personCount": raw_count,
            "confirmedState": confirmed_state,
            "trackingIds": tracking_ids,
            "boxes": boxes_out,
            "disappearances": disappearances,
            "statusMessage": msg,
        }

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._state.pop(session_id, None)


person_tracker = PersonTracker()
