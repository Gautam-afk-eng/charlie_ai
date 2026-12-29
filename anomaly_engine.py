"""Rule-based monitoring anomaly engine (kept strictly separate from technical scoring)."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
import time
from typing import Any, Dict, List


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AnomalyEngine:
    """Classifies monitoring observations into Normal, Warning, Potential Anomaly, or Confirmed Event."""

    def __init__(self):
        self._lock = threading.Lock()
        self._events: Dict[str, List[Dict[str, Any]]] = {}
        self._cooldowns: Dict[str, Dict[str, float]] = {}

    def _record(self, session_id: str, event_type: str, severity: str, message: str, cooldown_sec: float = 8.0, meta: Dict[str, Any] | None = None) -> bool:
        now = time.time()
        with self._lock:
            cd = self._cooldowns.setdefault(session_id, {})
            if (now - cd.get(event_type, 0.0)) < cooldown_sec:
                return False
            cd[event_type] = now
            self._events.setdefault(session_id, []).append({
                "timestamp": _iso_now(),
                "type": event_type,
                "severity": severity,
                "message": message,
                "meta": meta or {},
            })
            return True

    def process_frame_observation(
        self,
        session_id: str,
        person_info: Dict[str, Any],
        object_info: Dict[str, Any],
    ) -> Dict[str, Any]:
        confirmed = person_info.get("confirmedState", "ONE_PERSON")
        disappearances = person_info.get("disappearances", 0)
        new_obj_alerts = object_info.get("newAlerts", [])
        active_objs = object_info.get("objects", [])

        level = "Normal"
        warnings: List[str] = []

        if confirmed == "ZERO_PEOPLE":
            sev = "Potential Anomaly" if disappearances >= 2 else "Warning"
            level = sev
            msg = (
                "Repeated candidate absence detected. Please remain visible in frame."
                if disappearances >= 2
                else person_info["statusMessage"]
            )
            warnings.append(msg)
            self._record(
                session_id,
                "repeated_disappearance" if disappearances >= 2 else "candidate_absence",
                sev,
                msg,
                cooldown_sec=8.0,
                meta={"disappearances": disappearances},
            )
        elif confirmed == "MULTIPLE_PEOPLE":
            level = "Confirmed Event"
            msg = person_info["statusMessage"]
            warnings.append(msg)
            self._record(
                session_id,
                "multiple_people",
                "Confirmed Event",
                msg,
                cooldown_sec=7.0,
                meta={"personCount": person_info.get("personCount", 2)},
            )

        for obj in new_obj_alerts:
            cat = obj["category"]
            conf = obj["confidence"]
            sev = "Confirmed Event" if conf >= 0.65 else "Potential Anomaly"
            if level == "Normal":
                level = sev
            msg = f"Secondary device visible ({cat}, {int(conf * 100)}% confidence). Keep only your primary interview device in view."
            warnings.append(msg)
            self._record(
                session_id,
                f"prohibited_object_{cat}",
                sev,
                msg,
                cooldown_sec=10.0,
                meta=obj,
            )

        if active_objs and not warnings:
            level = "Warning"
            warnings.append(f"Visible device in frame: {', '.join(o['category'] for o in active_objs)}.")

        return {
            "anomalyLevel": level,
            "warnings": warnings,
            "events": self.get_events(session_id),
        }

    def record_system_event(self, session_id: str, event_type: str, message: str) -> List[Dict[str, Any]]:
        self._record(session_id, event_type, "Warning", message, cooldown_sec=5.0)
        return self.get_events(session_id)

    def get_events(self, session_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events.get(session_id, []))

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._events.pop(session_id, None)
            self._cooldowns.pop(session_id, None)


anomaly_engine = AnomalyEngine()
