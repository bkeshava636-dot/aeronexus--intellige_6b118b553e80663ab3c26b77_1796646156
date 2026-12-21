"""Deterministic disruption severity classification (Task 2.2.2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from app.models.disruption import DISRUPTION_SEVERITIES
from app.services.disruption.config import DisruptionThresholds

SEVERITY_ORDER: tuple[str, ...] = ("none", *DISRUPTION_SEVERITIES)
SEVERITY_RANK: dict[str, int] = {level: idx for idx, level in enumerate(SEVERITY_ORDER)}

# Baseline severity for non-delay operational events when delay_minutes is below thresholds.
NON_DELAY_BASE_SEVERITY: dict[str, tuple[str, str]] = {
    "crew_shortage": ("high", "RULE_CREW_SHORTAGE"),
    "gate_conflict": ("medium", "RULE_GATE_CONFLICT"),
    "weather": ("medium", "RULE_WEATHER_DISRUPTION"),
    "technical": ("high", "RULE_TECHNICAL_ISSUE"),
    "atc_hold": ("low", "RULE_ATC_HOLD"),
    "baggage_issue": ("low", "RULE_BAGGAGE_ISSUE"),
}


@dataclass(frozen=True)
class SeverityClassification:
    """Structured severity classification with explicit rule traceability."""

    severity: str
    delay_category: str
    rule_triggered: str
    rationale: str
    factors: tuple[str, ...] = ()
    is_override: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "delay_category": self.delay_category,
            "rule_triggered": self.rule_triggered,
            "rationale": self.rationale,
            "factors": list(self.factors),
            "is_override": self.is_override,
        }


def _escalate(severity: str, steps: int = 1) -> str:
    idx = SEVERITY_RANK.get(severity, 0)
    max_idx = len(SEVERITY_ORDER) - 1
    return SEVERITY_ORDER[min(max_idx, max(1, idx + steps))]


def _delay_category(delay_minutes: int, disruption_type: str, thresholds: DisruptionThresholds) -> str:
    if disruption_type == "cancellation":
        return "cancellation"
    if disruption_type == "diversion" or delay_minutes >= thresholds.delay_critical_minutes:
        return "major"
    if delay_minutes >= thresholds.delay_high_minutes:
        return "major"
    if delay_minutes >= thresholds.delay_medium_minutes:
        return "moderate"
    if delay_minutes >= thresholds.delay_low_minutes:
        return "minor"
    return "none"


def derive_weather_severity(weather_data: Mapping[str, Any] | None) -> str | None:
    """Deterministically map normalised airport weather data to a severity tier.

    Returns ``None`` for benign/missing weather so normal conditions do not
    trigger spurious disruption escalations.
    """
    if not weather_data:
        return None

    condition = str(weather_data.get("condition") or "").strip().lower()
    raw_wind = weather_data.get("wind_kph")
    raw_vis = weather_data.get("visibility_km")

    wind_kph = float(raw_wind) if isinstance(raw_wind, (int, float)) else None
    vis_km = float(raw_vis) if isinstance(raw_vis, (int, float)) else None

    severe_keywords = ("thunderstorm", "cyclone", "hurricane", "squall", "tornado", "blizzard")
    high_keywords = ("storm", "heavy rain", "dense fog", "dust", "sand", "gale", "freezing")
    medium_keywords = ("fog", "mist", "haze", "rain", "shower", "snow")

    if any(kw in condition for kw in severe_keywords):
        return "critical"
    if (vis_km is not None and vis_km < 0.8) or (wind_kph is not None and wind_kph >= 65.0):
        return "critical"
    if any(kw in condition for kw in high_keywords):
        return "high"
    if (vis_km is not None and vis_km < 1.5) or (wind_kph is not None and wind_kph >= 45.0):
        return "high"
    if (vis_km is not None and vis_km < 4.0) or (wind_kph is not None and wind_kph >= 30.0):
        return "medium"
    if any(kw in condition for kw in medium_keywords):
        return "low"
    return None


def classify_severity(
    *,
    disruption_type: str = "delay",
    delay_minutes: int = 0,
    connecting_passengers: int = 0,
    gate_conflict: bool = False,
    crew_fdtl_risk: bool = False,
    weather_severity: str | None = None,
    bags_at_risk: int = 0,
    severity_override: str | None = None,
    thresholds: DisruptionThresholds | None = None,
) -> SeverityClassification:
    """Classify disruption severity using explicit, configurable rules.

    Parameters match fields tracked by M3 models and M2/M5 contracts.
    Returns ``severity="none"`` only when no threshold or operational rule fires.
    """
    cfg = thresholds or DisruptionThresholds()
    if delay_minutes < 0:
        raise ValueError(f"delay_minutes cannot be negative, got {delay_minutes}.")

    normalized_type = (disruption_type or "delay").strip().lower()
    normalized_weather = weather_severity.strip().lower() if weather_severity else None
    category = _delay_category(delay_minutes, normalized_type, cfg)
    factors: list[str] = []

    if severity_override is not None:
        normalized_override = severity_override.strip().lower()
        if normalized_override not in DISRUPTION_SEVERITIES:
            raise ValueError(
                f"Invalid severity_override {severity_override!r}; "
                f"expected one of {DISRUPTION_SEVERITIES}."
            )
        factors.append(f"manual_override={normalized_override}")
        return SeverityClassification(
            severity=normalized_override,
            delay_category=category,
            rule_triggered="MANUAL_SEVERITY_OVERRIDE",
            rationale=(
                f"Severity manually overridden to '{normalized_override}' "
                f"(type={normalized_type}, delay={delay_minutes} min)."
            ),
            factors=tuple(factors),
            is_override=True,
        )

    # 1. Hard critical flight states.
    if normalized_type == "cancellation":
        factors.append("flight_cancelled")
        return SeverityClassification(
            severity="critical",
            delay_category="cancellation",
            rule_triggered="RULE_FLIGHT_CANCELLED",
            rationale="Flight cancellation triggers immediate critical recovery priority.",
            factors=tuple(factors),
        )

    if normalized_type == "diversion":
        factors.append("flight_diverted")
        return SeverityClassification(
            severity="critical",
            delay_category="major",
            rule_triggered="RULE_FLIGHT_DIVERTED",
            rationale="Flight diversion triggers critical operational recovery priority.",
            factors=tuple(factors),
        )

    # 2. Primary delay-threshold classification.
    base_severity = "none"
    rule_triggered = "RULE_WITHIN_THRESHOLD"

    if delay_minutes >= cfg.delay_critical_minutes:
        base_severity = "critical"
        rule_triggered = "RULE_DELAY_GT_90_OR_CONN_RISK"
        factors.append(f"delay_minutes={delay_minutes}>={cfg.delay_critical_minutes}")
    elif delay_minutes >= cfg.delay_high_minutes:
        base_severity = "high"
        rule_triggered = "RULE_DELAY_GTE_60"
        factors.append(f"delay_minutes={delay_minutes}>={cfg.delay_high_minutes}")
    elif delay_minutes >= cfg.delay_medium_minutes:
        base_severity = "medium"
        rule_triggered = "RULE_DELAY_GTE_30"
        factors.append(f"delay_minutes={delay_minutes}>={cfg.delay_medium_minutes}")
    elif delay_minutes >= cfg.delay_low_minutes:
        base_severity = "low"
        rule_triggered = "RULE_DELAY_GTE_15"
        factors.append(f"delay_minutes={delay_minutes}>={cfg.delay_low_minutes}")

    # 3. Non-delay disruption baseline when delay itself is below low threshold.
    if base_severity == "none" and normalized_type in NON_DELAY_BASE_SEVERITY:
        base_severity, rule_triggered = NON_DELAY_BASE_SEVERITY[normalized_type]
        factors.append(f"disruption_type={normalized_type}")

    # 4. Compound risk checks / escalation criteria.
    conn_risk = (
        delay_minutes >= cfg.connection_risk_delay_minutes
        and connecting_passengers >= cfg.connection_risk_passenger_threshold
    )
    if conn_risk:
        factors.append(
            f"connecting_passengers={connecting_passengers}>={cfg.connection_risk_passenger_threshold}"
        )
    if gate_conflict:
        factors.append("gate_conflict=true")
    if crew_fdtl_risk:
        factors.append("crew_fdtl_risk=true")
    if normalized_weather in {"high", "critical", "severe"}:
        factors.append(f"weather_severity={normalized_weather}")
    if bags_at_risk > 0:
        factors.append(f"bags_at_risk={bags_at_risk}")

    # Operational risk factors can surface a disruption even if delay < 15 min.
    if base_severity == "none" and (gate_conflict or crew_fdtl_risk or bags_at_risk > 0):
        if crew_fdtl_risk:
            base_severity = "high"
            rule_triggered = "RULE_CREW_FDTL_RISK"
        elif gate_conflict:
            base_severity = "medium"
            rule_triggered = "RULE_GATE_CONFLICT"
        else:
            base_severity = "low"
            rule_triggered = "RULE_BAGGAGE_AT_RISK"

    if base_severity == "none":
        return SeverityClassification(
            severity="none",
            delay_category="none",
            rule_triggered="RULE_WITHIN_THRESHOLD",
            rationale=(
                f"Delay of {delay_minutes} min is below detection threshold "
                f"({cfg.delay_low_minutes} min) with no active disruption flags."
            ),
            factors=tuple(factors),
        )

    final_severity = base_severity
    extra_crew_fdtl = crew_fdtl_risk and rule_triggered != "RULE_CREW_SHORTAGE"
    extra_gate_conflict = gate_conflict and rule_triggered != "RULE_GATE_CONFLICT"

    # High delay + significant connecting passengers, FDTL risk, or severe weather + gate conflict escalates to critical.
    if base_severity == "high" and (
        conn_risk
        or extra_crew_fdtl
        or (extra_gate_conflict and normalized_weather in {"high", "critical", "severe"})
    ):
        final_severity = "critical"
        rule_triggered = "RULE_DELAY_GT_90_OR_CONN_RISK"
    elif base_severity in {"low", "medium"} and (
        extra_crew_fdtl or (extra_gate_conflict and normalized_weather in {"high", "critical", "severe"})
    ):
        final_severity = _escalate(base_severity, steps=1)
        rule_triggered = f"{rule_triggered}_ESCALATED"
    elif base_severity in {"low", "medium"} and (conn_risk or extra_gate_conflict):
        final_severity = _escalate(base_severity, steps=1)
        rule_triggered = f"{rule_triggered}_ESCALATED"

    rationale = (
        f"Classified as '{final_severity}' under {rule_triggered} "
        f"(type={normalized_type}, delay={delay_minutes} min"
        f"{', escalated from ' + base_severity if final_severity != base_severity else ''})."
    )
    return SeverityClassification(
        severity=final_severity,
        delay_category=category,
        rule_triggered=rule_triggered,
        rationale=rationale,
        factors=tuple(factors),
    )
