from __future__ import annotations

import json
import time
from psyflow import StimUnit, next_trial_id, set_trial_context

from .utils import build_trial_plan, compute_sync_metrics, compute_continuation_metrics


def run_trial(win, kb, settings, condition, stim_bank, trigger_runtime, block_id, block_idx,
              block_seed, block_role, block_trial_offset, block_trial_count):
    """A fixed capture window per beat. Only synchronization windows play the tone."""
    trial_id = int(next_trial_id())
    started = time.perf_counter()
    plan = build_trial_plan(condition=condition, block_idx=block_idx, trial_index=trial_id-1-block_trial_offset,
                            overall_seed=block_seed, settings=settings)
    practice = plan["is_practice"]
    tempo = plan["tempo_s"]
    key = plan["tap_key"]
    markers = settings.triggers
    row = {k: plan[k] for k in ("condition_id", "trial_kind", "tempo_ms", "is_practice", "sync_beats",
                                 "continuation_beats", "tone_frequency_hz", "tone_duration_s", "tap_key",
                                 "start_key", "trial_seed")}
    row.update(trial_id=trial_id, block_id=block_id, block_idx=block_idx, block_role=block_role,
               subject_id=settings.subject_id, run_mode=settings.run_mode, schedule_seed=block_seed,
               block_seed=block_seed, overall_seed=settings.overall_seed, tempo_s_nominal=tempo,
               practice_trials=settings.practice_trials, test_trials=settings.test_trials,
               sync_duration_s_nominal=plan["sync_duration_s"],
               continuation_duration_s_nominal=plan["continuation_duration_s"],
               total_tapping_duration_s_nominal=plan["total_phase_duration_s"])

    def separator(phase, stim_id, duration):
        unit = StimUnit(phase, win, kb, runtime=trigger_runtime).add_stim(stim_bank.get(stim_id))
        set_trial_context(unit, trial_id=trial_id, phase=phase, deadline_s=duration, valid_keys=[],
                          block_id=block_id, condition_id=condition, stim_id=stim_id,
                          task_factors=dict(block_role=block_role, stage=phase))
        unit.show(duration=duration, onset_trigger=markers[phase+"_onset"]).to_dict(row)

    ready = "practice_ready" if practice else "test_ready"
    separator(ready, ready+"_text", settings.ready_duration_s)
    starts = []
    for part in ("sync", "continuation"):
        phase = ("practice_" if practice else "") + part + "_tapping"
        paced = part == "sync"
        taps, beats = [], []
        count = plan[part+"_beats"]
        for idx in range(count):
            label = f"{phase}_beat_{idx+1:02d}"
            unit = StimUnit(label, win, kb, runtime=trigger_runtime).add_stim(stim_bank.get("fixation"))
            if paced:
                unit.add_stim(stim_bank.get("metronome_tone"))
            set_trial_context(unit, trial_id=trial_id, phase=phase, deadline_s=tempo, valid_keys=[key],
                              block_id=block_id, condition_id=condition,
                              stim_id="fixation+metronome_tone" if paced else "fixation",
                              task_factors=dict(phase_kind=part+"_tapping", beat_index=idx, tempo_ms=plan["tempo_ms"],
                                                block_role=block_role, is_practice=practice))
            unit.capture_response(keys=[key], duration=tempo, count_responses=True, terminate_on_response=False,
                                  onset_trigger=markers[phase+"_onset"] if not idx else None,
                                  response_trigger={key:markers["tap_press"]}).to_dict(row)
            onset = unit.get_state("flip_time")
            if onset is None:
                onset = unit.clock.getLastResetTime()
            if not idx:
                starts.append(onset)
            offset = onset-starts[-1]
            beats.append(offset)
            taps.extend(offset+rt for rt in unit.get_state("response_times", []))
        period = unit.get_state("duration")
        row["tempo_s_runtime"] = period
        row[part+"_duration_s_runtime"] = beats[-1]+period
        if paced:
            metrics = compute_sync_metrics(tap_times_s=taps, beat_times_s=beats)
        else:
            row["continuation_window_onsets_s_json"] = json.dumps(beats)
            metrics = compute_continuation_metrics(tap_times_s=taps, beat_times_s=[i*period for i in range(count)])
        row.update({part+"_"+k:v for k,v in metrics.items()})

    if practice:
        separator("practice_break","practice_break_text",settings.break_duration_s)
    else:
        separator("test_iti","fixation",settings.iti_duration_s)

    first = row["sync_first_tap_rt_s"]
    if first is None and row["continuation_first_tap_rt_s"] is not None:
        first = starts[1]-starts[0]+row["continuation_first_tap_rt_s"]
    row.update(tap_count=row["sync_tap_count"]+row["continuation_tap_count"],
               expected_tap_count=plan["sync_beats"]+plan["continuation_beats"],
               miss_count=row["sync_omission_count"]+row["continuation_omission_count"],
               total_tapping_duration_s_runtime=starts[1]-starts[0]+row["continuation_duration_s_runtime"],
               response_received=first is not None, response_label=key if first is not None else None,
               response_rt_s=first, trial_elapsed_s=time.perf_counter()-started)
    return row
