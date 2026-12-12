from __future__ import annotations


import json
import math
from statistics import fmean, pstdev
from typing import Any

DEFAULT_CONDITIONS = ("practice_600", "tempo_450", "tempo_600", "tempo_750")
DEFAULT_TEMPO_LEVELS_MS = (450, 600, 750)
DEFAULT_PRACTICE_CONDITION = "practice_600"
DEFAULT_PRACTICE_TEMPO_MS = 600
DEFAULT_SYNC_BEATS = 10
DEFAULT_CONTINUATION_BEATS = 30
DEFAULT_TONE_FREQUENCY_HZ = 1319
DEFAULT_TONE_DURATION_S = 0.1
DEFAULT_TAP_KEY = "space"
DEFAULT_START_KEY = "space"


def _get_setting(settings: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if hasattr(settings, name):
            value = getattr(settings, name)
            if value is not None:
                return value
    return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def resolve_block_role(block_idx: int) -> str:
    return "practice" if int(block_idx) <= 0 else "test"


def resolve_block_trial_count(settings: Any, block_role: str) -> int:
    role = str(block_role).strip().lower()
    if role == "practice":
        return _as_int(_get_setting(settings, "practice_trials", default=1), 1)
    if role == "test":
        return _as_int(_get_setting(settings, "test_trials", default=6), 6)
    raise ValueError(f"Unsupported block role: {block_role!r}")


def parse_condition(condition: Any) -> dict[str, Any]:
    """Normalize a tapping condition token into a structured dict."""
    if isinstance(condition, dict):
        raw = (
            condition.get("condition")
            or condition.get("condition_id")
            or condition.get("trial_kind")
            or condition.get("label")
        )
    else:
        raw = condition

    token = str(raw or "").strip().lower()
    token = token.replace(" ", "_")
    if not token:
        raise ValueError("Condition token is missing.")

    if token.startswith("practice_"):
        parts = token.split("_", 1)
        tempo_ms = _as_int(parts[1] if len(parts) > 1 else DEFAULT_PRACTICE_TEMPO_MS, DEFAULT_PRACTICE_TEMPO_MS)
        return {
            "condition_id": token,
            "block_role": "practice",
            "trial_kind": token,
            "tempo_ms": tempo_ms,
            "is_practice": True,
        }

    if token.startswith("tempo_"):
        parts = token.split("_", 1)
        tempo_ms = _as_int(parts[1] if len(parts) > 1 else DEFAULT_PRACTICE_TEMPO_MS, DEFAULT_PRACTICE_TEMPO_MS)
        return {
            "condition_id": token,
            "block_role": "test",
            "trial_kind": token,
            "tempo_ms": tempo_ms,
            "is_practice": False,
        }

    raise ValueError(f"Unsupported tapping condition: {condition!r}")


def build_trial_plan(
    *,
    condition: Any,
    block_idx: int,
    trial_index: int,
    overall_seed: int,
    settings: Any,
) -> dict[str, Any]:
    """Resolve all tempo and tap-plan parameters for one trial."""
    parsed = parse_condition(condition)
    block_role = str(parsed["block_role"])
    tempo_ms = _as_int(parsed["tempo_ms"], DEFAULT_PRACTICE_TEMPO_MS)
    if block_role == "practice":
        tempo_ms = _as_int(_get_setting(settings, "practice_tempo_ms", default=tempo_ms), tempo_ms)

    sync_beats = _as_int(_get_setting(settings, "sync_beats", default=DEFAULT_SYNC_BEATS), DEFAULT_SYNC_BEATS)
    continuation_beats = _as_int(
        _get_setting(settings, "continuation_beats", default=DEFAULT_CONTINUATION_BEATS),
        DEFAULT_CONTINUATION_BEATS,
    )
    tone_frequency_hz = _as_int(
        _get_setting(settings, "tone_frequency_hz", default=DEFAULT_TONE_FREQUENCY_HZ),
        DEFAULT_TONE_FREQUENCY_HZ,
    )
    tone_duration_s = _as_float(_get_setting(settings, "tone_duration_s", default=DEFAULT_TONE_DURATION_S), DEFAULT_TONE_DURATION_S)
    tap_key = str(_get_setting(settings, "tap_key", default=DEFAULT_TAP_KEY) or DEFAULT_TAP_KEY).strip().lower()
    start_key = str(_get_setting(settings, "start_key", default=DEFAULT_START_KEY) or DEFAULT_START_KEY).strip().lower()

    tempo_s = float(tempo_ms) / 1000.0
    sync_duration_s = float(sync_beats) * tempo_s
    continuation_duration_s = float(continuation_beats) * tempo_s
    total_phase_duration_s = sync_duration_s + continuation_duration_s

    trial_seed = overall_seed + trial_index
    sync_beat_times_s = [round(i * tempo_s, 6) for i in range(sync_beats)]
    continuation_beat_times_s = [round(i * tempo_s, 6) for i in range(continuation_beats)]

    return {
        "condition_id": parsed["condition_id"],
        "block_role": block_role,
        "trial_kind": parsed["trial_kind"],
        "tempo_ms": tempo_ms,
        "tempo_s": tempo_s,
        "sync_beats": sync_beats,
        "continuation_beats": continuation_beats,
        "sync_duration_s": sync_duration_s,
        "continuation_duration_s": continuation_duration_s,
        "total_phase_duration_s": total_phase_duration_s,
        "tone_frequency_hz": tone_frequency_hz,
        "tone_duration_s": tone_duration_s,
        "tap_key": tap_key,
        "start_key": start_key,
        "trial_seed": trial_seed,
        "sync_beat_times_s": sync_beat_times_s,
        "continuation_beat_times_s": continuation_beat_times_s,
        "is_practice": bool(parsed["is_practice"]),
    }


def _mean(values):
    values = [x for x in values if x is not None]
    return fmean(values) if values else None


def compute_sync_metrics(*, tap_times_s, beat_times_s):
    """Each beat can be assigned at most one tap, with nearest-beat midpoint boundaries."""
    beats = list(beat_times_s)
    taps = list(tap_times_s)
    offsets = {}
    for tap in taps:
        if not beats:
            break
        idx = min(range(len(beats)), key=lambda k: abs(tap - beats[k]))
        error = tap - beats[idx]
        if len(beats) > 1 and idx == len(beats)-1 and error > (beats[-1]-beats[-2])/2:
            continue
        if abs(error) < abs(offsets.get(idx, math.inf)):
            offsets[idx] = error
    errors = [x * 1000 for x in offsets.values()]
    return dict(tap_count=len(taps), expected_tap_count=len(beats), paired_tap_count=len(errors),
                omission_count=len(beats)-len(errors), extra_tap_count=len(taps)-len(errors),
                first_tap_rt_s=taps[0] if taps else None, mean_asynchrony_ms=_mean(errors),
                mean_abs_asynchrony_ms=_mean(map(abs, errors)), tap_times_s_json=json.dumps(taps),
                paired_beat_indices_json=json.dumps(list(offsets)), beat_times_s_json=json.dumps(beats),
                asynchronies_ms_json=json.dumps(errors))


def compute_continuation_metrics(*, tap_times_s, beat_times_s):
    taps = list(tap_times_s)
    result = compute_sync_metrics(tap_times_s=taps, beat_times_s=beat_times_s)
    intervals = [b-a for a,b in zip(taps,taps[1:])]
    avg = _mean(intervals)
    result.update(intervals_s_json=json.dumps(intervals), mean_iti_ms=avg*1000 if avg is not None else None,
                  iti_cv=pstdev(intervals)/avg if len(intervals)>1 and avg else None)
    return result


def summarizeOverall(rows):
    scored = [r for r in rows if r["block_role"]=="test"]
    expected = sum(r["expected_tap_count"] for r in scored)
    return dict(trial_count=len(rows), test_trials=len(scored), practice_trials=len(rows)-len(scored),
                mean_sync_abs_asynchrony_ms=_mean(r["sync_mean_abs_asynchrony_ms"] for r in scored),
                mean_continuation_iti_ms=_mean(r["continuation_mean_iti_ms"] for r in scored),
                continuation_iti_cv=_mean(r["continuation_iti_cv"] for r in scored),
                total_elapsed_min=sum(r["trial_elapsed_s"] for r in rows)/60,
                miss_rate=sum(r["miss_count"] for r in scored)/expected if expected else 0.0)
