"""Trial29 display policy. All coordinates are in the fixed apron-facing S frame."""

import math
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def target(plan, cal):
    n = plan["target_stop_id"]
    require(type(n) is int and n > 0, "bad stop id")
    require(
        isinstance(plan["planned_type"], str) and plan["planned_type"].strip(),
        "bad plan",
    )
    line = f"S{n}"
    (row,) = (s for s in cal["stand_line"]["stops"] if s["stop_line_id"] == line)
    require(finite(row["template_y_m"]), "missing template")
    return {
        "planned_type": plan["planned_type"],
        "active_stop_line_id": line,
        "display_line": f"L{n}",
        "y_stop_m": row["template_y_m"],
        "observed_y_m": row.get("observed_y_m"),
        "reference_id": "NLG_CONTACT",
        "target_source": "PLAN_TEMPLATE",
    }


def display_distance(d):
    if d <= 0 or d > 25:
        return None, None
    step = Decimal("0.1") if d <= 3 else Decimal(1)
    dist = Decimal(str(d)).quantize(step, rounding=ROUND_CEILING)
    return float(dist), f"{dist} m"


def lateral_text(e):
    if e == 0:
        return "0.00 m"
    sign = "L" if e < 0 else "R"
    value = "<0.01" if abs(e) < 0.01 else f"{abs(e):.2f}"
    return f"{sign} {value} m"


@dataclass
class Display:
    arrow: str = "NONE"
    centered: int | None = None
    slow: bool = False
    limit: int | None = None
    below: int | None = None

    def direction(self, e, d, now):
        start = 0.25 + 0.01 * min(25, max(d, 0))
        if abs(e) > start:
            self.arrow = "LEFT" if e > 0 else "RIGHT"
            self.centered = None
        elif abs(e) <= start - 0.05:
            if self.centered is None:
                self.centered = now
            if now - self.centered >= 1000:
                self.arrow = "NONE"
        else:
            self.centered = None
        return self.arrow

    def speed(self, v, d, now):
        cap = next(
            (s for lo, hi, s in ((0, 10, 2), (10, 20, 3), (20, 25, 4)) if lo < d <= hi),
            None,
        )
        if cap != self.limit:
            self.below = None
            self.limit = cap
        if cap is None or v is None:
            self.below = None
            self.slow = False
        elif v >= cap:
            self.slow = True
            self.below = None
        elif self.slow and v < cap - 0.1:
            if self.below is None:
                self.below = now
            if now - self.below >= 1000:
                self.slow = False
        else:
            self.below = None
        return self.slow

    def draw(self, s, intent, now):
        stop = intent == "STOP"
        active = intent in ("GUIDE", "AZIMUTH")
        title = s["planned_type"]
        out = {
            "template": intent,
            "title": title,
            "primary": "STOP" if stop else title,
            "secondary": "WAIT" if intent == "WAIT" else None,
            "color": "RED" if stop else "YELLOW",
            "symbol": "STOP"
            if stop
            else "AIRCRAFT"
            if active or intent == "CAPTURE"
            else "NONE",
            "distance_text": None,
            "display_distance_m": None,
            "lateral_text": None,
            "x_norm": None,
            "y_norm": None,
            "bar_ratio": None,
            "arrow": "NONE",
            "advisory": None,
        }
        if active:
            d, e = s["distance_raw_m"], s["lateral_pilot"]
            r = max(0.0, min(1.0, d / 25))
            dist, txt = display_distance(d)
            slow = self.speed(s["approach_speed_mps"], d, now)
            if slow:
                s["reason_codes"].append("G206")
            out.update(
                x_norm=0.5 + 0.30 * max(-1.0, min(1.0, e)),
                y_norm=0.34 + 0.4 * r,
                bar_ratio=r,
                display_distance_m=dist,
                distance_text=txt,
                lateral_text=lateral_text(e),
                arrow=self.direction(e, d, now),
                advisory="SLOW" if slow else None,
                secondary=txt,
            )
        s.update(screen_intent=intent, screen=out)
        return s


def sample_error(r):
    src = r["source"]
    if r["status"] not in ("PARTIAL", "OK") or not r["track_id"]:
        return r["status"]
    c = (r.get("nose_gear") or {}).get("contact") or {}
    p = c.get("point_s_m")
    if (
        c.get("state") != "MEASURED"
        or not isinstance(p, list)
        or len(p) != 3
        or not all(map(finite, p))
    ):
        return "NO_MEASURED_CONTACT"
    ns = int(src["scan_end_ns"])
    if (
        not src.get("video_frame_id")
        or src.get("exposure_ns") is None
        or abs(ns - int(src["exposure_ns"])) > 35000000
    ):
        return "PAIR_INVALID"
    at = ns // 1000000
    obs = r["preview"]
    if (
        src.get("clock_valid") is False
        or obs.get("position_at_ms") != at
        or obs.get("position_expires_ms") != at + 100
        or not 0 <= r["at"] - at <= 100
        or r["at"] >= r["expires"]
    ):
        return "G215"
    return None


def measured(r, y):
    p = r["nose_gear"]["contact"]["point_s_m"]
    d = float(Decimal(str(p[1])) - Decimal(str(y)))
    heading = r["aircraft"].get("heading_deg")
    motion = r["preview"].get("motion") or {}
    v = motion.get("approach_speed_mps")
    vel = motion.get("velocity_s_mps")
    if not (
        finite(v)
        and vel
        and len(vel) >= 2
        and finite(vel[1])
        and math.isclose(-vel[1], v, abs_tol=1e-6)
    ):
        v = None
    return {
        "valid": True,
        "contact_s_m": p,
        "distance_raw_m": d,
        "over_m": max(0.0, -d),
        "lateral_pilot": -p[0],
        "rel_heading_deg": (heading + 270) % 360 - 180 if finite(heading) else None,
        "approach_speed_mps": v,
        "approach_speed_valid": v is not None,
        "position_at_ms": r["preview"]["position_at_ms"],
        "expires": min(r["expires"], r["preview"]["position_expires_ms"] + 1),
    }


@dataclass
class Guidance:
    line: dict
    display: Display = field(default_factory=Display)
    latches: dict = field(default_factory=dict)
    stops: dict = field(default_factory=dict)
    close: bool = False
    last: dict | None = None
    previous: dict | None = None

    def latch(self, r, d):
        tc = r["target_check"]
        now = r["at"]
        valid = (
            tc["valid"]
            and tc.get("evidence_id")
            and tc["evidence_at_ms"] <= now < tc["valid_until_ms"]
        )
        mismatch = valid and tc["status"] in ("MISMATCH_BY_TYPE", "MISMATCH_BY_CONTOUR")
        if mismatch:
            code = "G202"
        elif (
            d is not None
            and d <= 25
            and not (
                valid and tc["status"] == "MATCH" and tc.get("match_level") == "SUBTYPE"
            )
        ):
            code = "G203"
        else:
            return
        self.latches.setdefault(
            code,
            {
                "reason": code,
                "latched_at_ms": now,
                "preview_only": True,
                "preview_distance_m": d,
                "turn_id": r.get("turn_id"),
                "arrival_id": r.get("arrival_id"),
                "track_id": r["track_id"],
                "seq": r["seq"],
                "evidence_id": tc.get("evidence_id"),
            },
        )

    def protect(self, r):
        zone = (r.get("safety_observation") or {}).get("obstruction") or {}
        if zone.get("blocked") is True or r.get("stop_required") is True:
            self.stops.setdefault(
                zone.get("evidence_id") or "stop",
                {"seq": r["seq"], "at": r["at"], "observation": zone},
            )

    def empty(self, r):
        src = r["source"]
        return dict(
            **self.line,
            source="simulation",
            preview_only=True,
            approved=False,
            valid=False,
            source_seq=r["seq"],
            held=False,
            track_id=r["track_id"],
            sync_frame_id=src.get("sync_frame_id"),
            lidar_scan_id=src.get("lidar_scan_id"),
            video_frame_id=src.get("video_frame_id"),
            position_at_ms=None,
            expires=r["expires"],
            contact_s_m=None,
            distance_raw_m=None,
            over_m=None,
            lateral_pilot=None,
            rel_heading_deg=None,
            approach_speed_mps=None,
            approach_speed_valid=False,
            reason_codes=[],
        )

    def step(self, r, expired=False):
        now = r["at"]
        self.protect(r)
        if expired:
            now = self.previous["expires"]
        elif (
            not self.stops
            and not r["source"].get("lidar_scan_id")
            and "NO_NEW_SCAN" in r.get("reasons", [])
            and self.previous
            and self.previous["valid"]
            and now < self.previous["expires"]
        ):
            return {**self.previous, "held": True}
        s = self.empty(r)
        if expired:
            s.update(
                expired_position_at_ms=self.previous["position_at_ms"],
                expired_at_ms=now,
            )
        err = "G215" if expired else sample_error(r)
        if not err:
            s.update(measured(r, self.line["y_stop_m"]))
            if (
                self.last is None
                or self.last["track_id"] != r["track_id"]
                or now - self.last["at"] > 101
            ):
                self.display = Display()
            d = s["distance_raw_m"]
            self.last = {"track_id": r["track_id"], "at": now, "distance_raw_m": d}
            self.close |= d <= 2
            if d <= 2 and abs(s["lateral_pilot"]) > 0.50:
                s["reason_codes"].append("G214")
            if d <= 0:
                s["reason_codes"].append("AT_OR_BEYOND_LINE")
            intent = (
                "STOP"
                if d <= 0 or "G214" in s["reason_codes"]
                else "GUIDE"
                if d <= 25
                else "AZIMUTH"
                if d <= 40
                else "CAPTURE"
                if d <= 80
                else "WAIT"
            )
        else:
            self.display = Display()
            s["reason_codes"].append(err)
            if self.last or err == "G215":
                code = "G213" if self.close else "G215"
                if code != err:
                    s["reason_codes"].append(code)
                intent = "STOP"
            else:
                intent = "WAIT"
        self.latch(r, s["distance_raw_m"])
        if self.stops or "G202" in self.latches:
            s["reason_codes"].append("EXTERNAL_STOP" if self.stops else "G202")
            intent = "STOP"
        self.previous = self.display.draw(s, intent, now)
        return self.previous
