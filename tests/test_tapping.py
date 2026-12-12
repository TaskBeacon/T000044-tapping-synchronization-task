import json
import wave
from pathlib import Path
import yaml
import pytest

from src.utils import compute_sync_metrics, compute_continuation_metrics, summarizeOverall


def test_missing_and_extra_are_separate():
    r = compute_sync_metrics(tap_times_s=[.04, .1, 1.19], beat_times_s=[0, .6, 1.2])
    assert r["omission_count"] == r["extra_tap_count"] == 1
    assert json.loads(r["paired_beat_indices_json"]) == [0, 2]
    assert r["mean_abs_asynchrony_ms"] == pytest.approx(25)


def test_continuation():
    r = compute_continuation_metrics(tap_times_s=[.02, .52, 1.22], beat_times_s=[0, .6, 1.2])
    assert r["mean_iti_ms"] == pytest.approx(600)
    assert r["iti_cv"] == pytest.approx(1/6)


def test_no_taps():
    r = compute_continuation_metrics(tap_times_s=[], beat_times_s=[0,.6])
    assert r["omission_count"] == 2 and r["mean_iti_ms"] is r["iti_cv"] is None
    assert r["mean_abs_asynchrony_ms"] is None


def test_summary_excludes_practice():
    row = dict(block_role="test", expected_tap_count=10, miss_count=2, trial_elapsed_s=2,
               sync_mean_abs_asynchrony_ms=None, continuation_mean_iti_ms=None, continuation_iti_cv=None)
    r = summarizeOverall([row, dict(row, block_role="practice", miss_count=0)])
    assert r["miss_rate"] == .2 and r["mean_sync_abs_asynchrony_ms"] is None


def test_profiles_and_asset():
    root = Path(__file__).resolve().parents[1]
    for path in (root/"config").glob("config*.yaml"):
        cfg = yaml.safe_load(path.read_text("utf8"))
        t = cfg["task"]
        assert t["total_trials"] == t["practice_trials"] + t["test_trials"]
        assert t["test_trials"] % len(t["tempo_levels_ms"]) == 0
        with wave.open(str(root / cfg["stimuli"]["metronome_tone"]["file"])) as wav:
            assert wav.getnframes()/wav.getframerate() == pytest.approx(.1)
