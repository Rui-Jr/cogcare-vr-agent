"""
Reference implementation of the analysis rules in docs/vr-cogcare-brd.md (section 6).

PURPOSE: an answer key. Run it to see the results the agent SHOULD produce, then
compare with what your Bob-built tools return. Do not @mention this file to Bob
unless Bob's tools keep failing and you want it to follow this logic exactly.

Usage:  python answer_key/reference_rules.py            (from the workspace root)
"""
import json, os, statistics

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")

# ---- thresholds (must match BRD section 6) ----
HESITATION_MS = 3000          # a trial counts as "hesitant" above this
MIN_VALID_RT_SHARE = 0.70     # below this the session is INSUFFICIENT_DATA
FATIGUE_RT_INCREASE = 0.25    # last-third RT at least 25% slower than first third
FATIGUE_ACC_DROP = 0.15       # and accuracy at least 15 points lower
TREND = 0.03                  # 3 accuracy points per session
MIN_LEVEL, MAX_LEVEL = 1, 5


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _slope(ys):
    n = len(ys)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx, my = statistics.mean(xs), statistics.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def session_metrics(s):
    t = s["trials"]
    n = len(t)
    valid_rt = [x["response_time_ms"] for x in t if x["response_time_ms"] is not None]
    valid_hes = [x["hesitation_ms"] for x in t if x["hesitation_ms"] is not None]
    valid_share = len(valid_rt) / n if n else 0
    third = max(1, n // 3)
    first, last = t[:third], t[-third:]
    acc = sum(x["correct"] for x in t) / n
    acc_first = sum(x["correct"] for x in first) / len(first)
    acc_last = sum(x["correct"] for x in last) / len(last)
    rt_first = _mean([x["response_time_ms"] for x in first])
    rt_last = _mean([x["response_time_ms"] for x in last])
    rt_increase = (rt_last / rt_first - 1) if (rt_first and rt_last) else None
    quality = "OK" if valid_share >= MIN_VALID_RT_SHARE else "INSUFFICIENT_DATA"
    fatigue = bool(quality == "OK" and rt_increase is not None
                   and rt_increase >= FATIGUE_RT_INCREASE and (acc_first - acc_last) >= FATIGUE_ACC_DROP)
    return {
        "session_id": s["session_id"], "date": s["date"], "level": s["difficulty_level"],
        "trials_attempted": n, "completion_rate": round(n / s["planned_trials"], 2),
        "accuracy": round(acc, 2),
        "mean_response_time_s": round(_mean(valid_rt) / 1000, 2) if valid_rt else None,
        "hesitation_rate": round(sum(h > HESITATION_MS for h in valid_hes) / len(valid_hes), 2) if valid_hes else None,
        "rt_increase_last_vs_first_third": round(rt_increase, 2) if rt_increase is not None else None,
        "accuracy_drop_last_vs_first_third": round(acc_first - acc_last, 2),
        "within_session_fatigue": fatigue,
        "dropout": not s["completed"], "dropout_reason": s["dropout_reason"],
        "data_quality": quality,
        "mood_1to5": s["post_session_mood_1to5"],
    }


def assess(patient, sessions):
    ms = [session_metrics(s) for s in sorted(sessions, key=lambda x: x["date"])]
    valid = [m for m in ms if m["data_quality"] == "OK"]
    recent = valid[-4:]
    acc_slope = _slope([m["accuracy"] for m in recent])
    rt_slope = _slope([m["mean_response_time_s"] for m in recent])
    dropouts_recent = sum(m["dropout"] for m in ms[-4:])
    fatigue_recent = sum(m["within_session_fatigue"] for m in valid[-3:])
    latest = valid[-1]
    if acc_slope <= -TREND or dropouts_recent >= 2:
        state = "NEEDS_THERAPIST_REVIEW"
    elif fatigue_recent >= 2 or ms[-1]["dropout"]:
        state = "FATIGUED"
    elif acc_slope >= TREND and rt_slope <= 0:
        state = "IMPROVING"
    else:
        state = "STABLE_ENGAGED"

    L = patient["current_difficulty_level"]
    acc_latest = latest["accuracy"]
    note = ""
    if state == "NEEDS_THERAPIST_REVIEW":
        new = max(MIN_LEVEL, L - 1); note = "Lower one level and flag for therapist review before next session."
    elif state == "FATIGUED":
        new = max(MIN_LEVEL, L - 1) if acc_latest < 0.5 else L
        note = "Shorten session to 15 min with 2 rest breaks."
    elif state == "IMPROVING":
        new = min(MAX_LEVEL, L + 1) if (acc_latest >= 0.80 and (latest["hesitation_rate"] or 0) <= 0.25) else L
    else:
        new = min(MAX_LEVEL, L + 1) if acc_latest >= 0.85 else max(MIN_LEVEL, L - 1) if acc_latest < 0.5 else L
    action = "INCREASE" if new > L else "DECREASE" if new < L else "KEEP"
    return {
        "patient_id": patient["patient_id"], "name": patient["display_name"],
        "state": state, "accuracy_slope_per_session": round(acc_slope, 3),
        "rt_slope_s_per_session": round(rt_slope, 3), "dropouts_last_4": dropouts_recent,
        "fatigue_sessions_last_3_valid": fatigue_recent,
        "excluded_sessions": [m["session_id"] for m in ms if m["data_quality"] != "OK"],
        "current_level": L, "recommended_level": new, "action": action, "note": note,
        "status": "PENDING_THERAPIST_APPROVAL", "sessions": ms,
    }


if __name__ == "__main__":
    patients = json.load(open(os.path.join(DATA, "patients.json"), encoding="utf-8"))
    sessions = json.load(open(os.path.join(DATA, "vr_sessions.json"), encoding="utf-8"))
    for p in patients:
        r = assess(p, [s for s in sessions if s["patient_id"] == p["patient_id"]])
        print(f"\n=== {r['patient_id']} {r['name']} ===")
        print(f"state={r['state']}  level {r['current_level']} -> {r['recommended_level']} ({r['action']})  {r['note']}")
        print(f"acc_slope={r['accuracy_slope_per_session']}  rt_slope={r['rt_slope_s_per_session']}  "
              f"dropouts_last4={r['dropouts_last_4']}  fatigue_last3={r['fatigue_sessions_last_3_valid']}  "
              f"excluded={r['excluded_sessions']}")
        for m in r["sessions"]:
            print("  ", m["session_id"], "acc", m["accuracy"], "rt", m["mean_response_time_s"],
                  "hes", m["hesitation_rate"], "rtInc", m["rt_increase_last_vs_first_third"],
                  "accDrop", m["accuracy_drop_last_vs_first_third"], "fatigue", m["within_session_fatigue"],
                  "dropout", m["dropout"], m["data_quality"])
