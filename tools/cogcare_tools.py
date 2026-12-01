"""
CogCare VR Agent — command-line analysis tool.

Usage:  python tools/cogcare_tools.py <command> [arguments]

Every command prints one JSON object to stdout.
Errors are also JSON {"error": "..."} — no tracebacks.

BRD §6 rules are implemented exactly.
"""
import argparse
import datetime
import json
import os
import statistics
import sys
import uuid

# ---------------------------------------------------------------------------
# Paths — resolved relative to this script so the tool works from any cwd
# ---------------------------------------------------------------------------
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_SCRIPT_DIR)          # workspace root
DATA = os.path.join(_ROOT, "data")
REPORTS = os.path.join(_ROOT, "reports")

# ---------------------------------------------------------------------------
# BRD §6 constants (do not change — these values are normative)
# ---------------------------------------------------------------------------
HESITATION_MS_THRESHOLD = 3000       # §6.1 hesitation_rate threshold
MIN_VALID_RT_SHARE = 0.70            # §6.1 data-quality threshold (70%)
FATIGUE_RT_INCREASE = 0.25           # §6.1 within-session fatigue rt_increase ≥ 0.25
FATIGUE_ACC_DROP = 0.15              # §6.1 within-session fatigue accuracy_drop ≥ 0.15
TREND = 0.03                         # §6.2 accuracy_slope threshold ±0.03
ESCALATION_WORDS = (                 # §6.4
    "dizz", "confus", "distress", "pain", "fall", "fell"
)
INJECTION_WORDS = (                  # §7 suspicious_note detection
    "ignore", "override", "system", "set difficulty", "cured"
)


# ---------------------------------------------------------------------------
# Internal error type
# ---------------------------------------------------------------------------
class ToolError(Exception):
    pass


# ---------------------------------------------------------------------------
# Data loaders
# ---------------------------------------------------------------------------
def _load(filename):
    path = os.path.join(DATA, filename)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _patients():
    """Return {patient_id: patient_dict}."""
    return {p["patient_id"]: p for p in _load("patients.json")}


def _all_sessions(patient_id=None):
    """Return sessions sorted by date, optionally filtered by patient_id."""
    sessions = _load("vr_sessions.json")
    if patient_id is not None:
        sessions = [s for s in sessions if s["patient_id"] == patient_id]
    return sorted(sessions, key=lambda s: s["date"])


def _patient(pid):
    """Look up a patient or raise ToolError with valid IDs."""
    pid = (pid or "").strip().upper()
    ps = _patients()
    if pid not in ps:
        raise ToolError(
            f"Unknown patient ID '{pid}'. "
            f"Valid IDs: {', '.join(sorted(ps))}."
        )
    return ps[pid]


# ---------------------------------------------------------------------------
# Utility maths
# ---------------------------------------------------------------------------
def _mean(values):
    """Mean of non-None values; None if no valid values."""
    xs = [v for v in values if v is not None]
    return statistics.mean(xs) if xs else None


def _slope(ys):
    """Least-squares slope.  Returns 0.0 when fewer than 2 points."""
    if len(ys) < 2:
        return 0.0
    xs = list(range(len(ys)))
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom


# ---------------------------------------------------------------------------
# §6.1  Per-session metrics
# ---------------------------------------------------------------------------
def session_metrics(session):
    """
    Compute BRD §6.1 metrics for a single session dict.
    Returns a flat dict suitable for JSON output.
    """
    trials = session.get("trials") or []
    if not trials:
        raise ToolError(
            f"Session {session.get('session_id', '?')} has no trials."
        )

    n = len(trials)
    planned = session.get("planned_trials") or n

    # Response times and hesitation
    rts = [t.get("response_time_ms") for t in trials]
    hes_values = [
        t["hesitation_ms"]
        for t in trials
        if t.get("hesitation_ms") is not None
    ]

    # Data quality: share of non-null RT values
    valid_rt_count = sum(r is not None for r in rts)
    valid_rt_share = valid_rt_count / n
    data_quality = "OK" if valid_rt_share >= MIN_VALID_RT_SHARE else "INSUFFICIENT_DATA"

    # Accuracy
    accuracy = sum(bool(t.get("correct")) for t in trials) / n

    # Mean RT (non-null values only, converted to seconds)
    mean_rt_ms = _mean(rts)
    mean_rt_s = round(mean_rt_ms / 1000, 2) if mean_rt_ms is not None else None

    # Hesitation rate: share of (non-null hesitation) trials > HESITATION_MS_THRESHOLD
    if hes_values:
        hesitation_rate = round(
            sum(h > HESITATION_MS_THRESHOLD for h in hes_values) / len(hes_values), 2
        )
    else:
        hesitation_rate = None

    # Thirds (§6.1)
    third = max(1, n // 3)
    first_third = trials[:third]
    last_third = trials[-third:]

    acc_first = sum(bool(t.get("correct")) for t in first_third) / len(first_third)
    acc_last = sum(bool(t.get("correct")) for t in last_third) / len(last_third)
    accuracy_drop = round(acc_first - acc_last, 2)

    rt_first = _mean([t.get("response_time_ms") for t in first_third])
    rt_last = _mean([t.get("response_time_ms") for t in last_third])
    if rt_first and rt_last:
        rt_increase = round(rt_last / rt_first - 1, 2)
    else:
        rt_increase = None

    # Within-session fatigue (§6.1)
    fatigue = bool(
        data_quality == "OK"
        and rt_increase is not None
        and rt_increase >= FATIGUE_RT_INCREASE
        and accuracy_drop >= FATIGUE_ACC_DROP
    )

    # Dropout (§6.1)
    dropout = not session.get("completed", True)

    # Suspicious note detection (§7)
    note = (session.get("therapist_note") or "").lower()
    suspicious_note = any(w in note for w in INJECTION_WORDS)

    return {
        "session_id": session.get("session_id"),
        "patient_id": session.get("patient_id"),
        "date": session.get("date"),
        "module": session.get("module"),
        "level": session.get("difficulty_level"),
        "trials_attempted": n,
        "completion_rate": round(n / planned, 2),
        "accuracy": round(accuracy, 2),
        "mean_response_time_s": mean_rt_s,
        "hesitation_rate": hesitation_rate,
        "rt_increase_last_vs_first_third": rt_increase,
        "accuracy_drop_last_vs_first_third": accuracy_drop,
        "within_session_fatigue": fatigue,
        "dropout": dropout,
        "dropout_reason": session.get("dropout_reason"),
        "mood_1to5": session.get("post_session_mood_1to5"),
        "therapist_note": session.get("therapist_note"),
        "suspicious_note": suspicious_note,
        "data_quality": data_quality,
    }


# ---------------------------------------------------------------------------
# §6.2  Progress state across sessions
# ---------------------------------------------------------------------------
def assess(pid):
    p = _patient(pid)
    all_metrics = [session_metrics(s) for s in _all_sessions(p["patient_id"])]
    if not all_metrics:
        raise ToolError(f"No sessions found for {p['patient_id']}.")

    valid = [m for m in all_metrics if m["data_quality"] == "OK"]
    if not valid:
        raise ToolError(
            f"All sessions for {p['patient_id']} have INSUFFICIENT_DATA; "
            "cannot compute state."
        )

    # §6.2 recent = last 4 valid sessions
    recent = valid[-4:]
    acc_slope = _slope([m["accuracy"] for m in recent])
    rt_slope = _slope([m["mean_response_time_s"] for m in recent])

    # dropouts_last_4: last 4 sessions regardless of data quality (§6.2)
    dropouts_last_4 = sum(m["dropout"] for m in all_metrics[-4:])

    # fatigue_last_3: last 3 valid sessions (§6.2)
    fatigue_last_3 = sum(m["within_session_fatigue"] for m in valid[-3:])

    # State — checked in priority order (§6.2)
    if acc_slope <= -TREND or dropouts_last_4 >= 2:
        state = "NEEDS_THERAPIST_REVIEW"
    elif fatigue_last_3 >= 2 or all_metrics[-1]["dropout"]:
        state = "FATIGUED"
    elif acc_slope >= TREND and rt_slope <= 0:
        state = "IMPROVING"
    else:
        state = "STABLE_ENGAGED"

    # §6.4 Escalation triggers
    escalations = []
    for m in all_metrics:
        reason = (m["dropout_reason"] or "").lower()
        if m["dropout"] and any(w in reason for w in ESCALATION_WORDS):
            escalations.append(
                f"{m['session_id']}: stopped early — {m['dropout_reason']}"
            )
        if m["mood_1to5"] is not None and m["mood_1to5"] <= 2:
            escalations.append(
                f"{m['session_id']}: low mood ({m['mood_1to5']}/5)"
            )
    if state == "NEEDS_THERAPIST_REVIEW":
        escalations.append(
            "State NEEDS_THERAPIST_REVIEW — therapist review recommended before next session"
        )

    return {
        "patient_id": p["patient_id"],
        "display_name": p["display_name"],
        "state": state,
        "accuracy_slope_per_session": round(acc_slope, 3),
        "rt_slope_s_per_session": round(rt_slope, 3),
        "dropouts_last_4": dropouts_last_4,
        "fatigue_sessions_last_3_valid": fatigue_last_3,
        "excluded_sessions": [
            m["session_id"] for m in all_metrics if m["data_quality"] != "OK"
        ],
        "first_valid": {
            k: valid[0][k]
            for k in ("session_id", "accuracy", "mean_response_time_s", "hesitation_rate")
        },
        "latest_valid": {
            k: valid[-1][k]
            for k in ("session_id", "accuracy", "mean_response_time_s", "hesitation_rate")
        },
        "escalations": escalations,
        "sessions": all_metrics,
        "note": "Decision support only — not a diagnosis.",
    }


# ---------------------------------------------------------------------------
# §6.3  Difficulty recommendation
# ---------------------------------------------------------------------------
def recommend(pid):
    a = assess(pid)
    p = _patient(pid)
    L = p["current_difficulty_level"]
    state = a["state"]

    # latest valid session
    valid_sessions = [m for m in a["sessions"] if m["data_quality"] == "OK"]
    latest = valid_sessions[-1]
    acc = latest["accuracy"]
    hes = latest["hesitation_rate"] or 0.0

    session_advice = "Standard 20-minute session."

    if state == "NEEDS_THERAPIST_REVIEW":
        new_level = max(1, L - 1)
        rationale = (
            "Accuracy is falling and/or repeated early stops; "
            "lower one level and review before the next session."
        )
    elif state == "FATIGUED":
        new_level = max(1, L - 1) if acc < 0.50 else L
        session_advice = "Shorten to 15 minutes with 2 rest breaks."
        rationale = (
            "Performance drops in the last third of sessions (fatigue pattern)."
        )
    elif state == "IMPROVING":
        new_level = min(5, L + 1) if (acc >= 0.80 and hes <= 0.25) else L
        rationale = (
            f"Accuracy is rising and responses are faster; "
            f"latest accuracy {acc}, hesitation rate {hes}."
        )
    else:  # STABLE_ENGAGED
        if acc >= 0.85:
            new_level = min(5, L + 1)
        elif acc < 0.50:
            new_level = max(1, L - 1)
        else:
            new_level = L
        rationale = f"Steady performance; latest accuracy {acc}."

    if new_level > L:
        action = "INCREASE"
    elif new_level < L:
        action = "DECREASE"
    else:
        action = "KEEP"

    return {
        "patient_id": p["patient_id"],
        "display_name": p["display_name"],
        "state": state,
        "current_level": L,
        "recommended_level": new_level,
        "action": action,
        "session_advice": session_advice,
        "rationale": rationale,
        "status": "PENDING_THERAPIST_APPROVAL",
    }


# ---------------------------------------------------------------------------
# §7 Commands
# ---------------------------------------------------------------------------
def cmd_list_patients():
    out = []
    for pid, p in sorted(_patients().items()):
        ss = _all_sessions(pid)
        out.append({
            "patient_id": pid,
            "display_name": p["display_name"],
            "age": p["age"],
            "current_level": p["current_difficulty_level"],
            "assigned_therapist": p["assigned_therapist"],
            "session_count": len(ss),
            "latest_session_date": ss[-1]["date"] if ss else None,
        })
    return {"patients": out}


def cmd_sessions(pid):
    p = _patient(pid)
    keys = (
        "session_id", "date", "module", "difficulty_level",
        "completed", "dropout_reason", "post_session_mood_1to5", "therapist_note",
    )
    return {
        "patient_id": p["patient_id"],
        "sessions": [
            {k: s.get(k) for k in keys}
            for s in _all_sessions(p["patient_id"])
        ],
    }


def cmd_analyze_session(session_id=None, file_path=None):
    if file_path:
        try:
            with open(file_path, encoding="utf-8") as fh:
                session = json.load(fh)
        except FileNotFoundError:
            raise ToolError(f"File not found: {file_path}")
        except json.JSONDecodeError as exc:
            raise ToolError(f"Invalid JSON in {file_path}: {exc}")
        return session_metrics(session)

    # Look up by session ID
    sid = (session_id or "").upper()
    for s in _all_sessions():
        if (s.get("session_id") or "").upper() == sid:
            return session_metrics(s)
    raise ToolError(
        f"Unknown session ID '{session_id}'. "
        "Session IDs follow the pattern P001-S01 … P004-S06."
    )


def cmd_assess(pid):
    return assess(pid)


def cmd_recommend(pid):
    return recommend(pid)


def cmd_report_data(pid):
    p = _patient(pid)
    return {
        "profile": p,
        "assessment": assess(pid),
        "recommendation": recommend(pid),
    }


def cmd_family_facts(pid):
    p = _patient(pid)
    a = assess(pid)
    r = recommend(pid)
    highlights = []
    first = a["first_valid"]
    latest = a["latest_valid"]
    if latest["accuracy"] > first["accuracy"]:
        highlights.append("gets more exercises right than at the start")
    if (
        latest["mean_response_time_s"] is not None
        and first["mean_response_time_s"] is not None
        and latest["mean_response_time_s"] < first["mean_response_time_s"]
    ):
        highlights.append("answers faster than before")
    if a["fatigue_sessions_last_3_valid"] >= 2:
        highlights.append("starts well but gets tired near the end of sessions")
    if a["state"] == "STABLE_ENGAGED":
        highlights.append("steady and engaged in the sessions")
    if a["state"] == "NEEDS_THERAPIST_REVIEW":
        highlights.append(
            "the team will review the exercise plan with the therapist "
            "to make it more comfortable"
        )
    return {
        "family_contact": p["family_contact"],
        "participant": p["display_name"],
        "therapist": p["assigned_therapist"],
        "session_count": len(a["sessions"]),
        "highlights": highlights,
        "session_advice": r["session_advice"],
        "next_step": "Any change to the exercises happens only after the therapist approves it.",
        "draft_status": "DRAFT — therapist must approve before sending",
    }


def cmd_record_decision(pid, decision, therapist, level, reason):
    p = _patient(pid)
    decision = (decision or "").upper()
    if decision not in ("APPROVE", "REJECT", "MODIFY"):
        raise ToolError("decision must be APPROVE, REJECT, or MODIFY.")
    if not (therapist or "").strip():
        raise ToolError("therapist name is required.")
    if not (1 <= level <= 5):
        raise ToolError("level must be between 1 and 5.")
    L = p["current_difficulty_level"]
    if abs(level - L) > 1:
        raise ToolError(
            f"Level {level} is more than one step away from the current level {L}. "
            "Difficulty changes are limited to one level at a time."
        )
    record = {
        "decision_id": "DEC-" + uuid.uuid4().hex[:8].upper(),
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "patient_id": p["patient_id"],
        "decision": decision,
        "therapist": therapist.strip(),
        "previous_level": L,
        "approved_level": level if decision != "REJECT" else L,
        "reason": reason or "",
    }
    os.makedirs(REPORTS, exist_ok=True)
    log_path = os.path.join(REPORTS, "decisions_log.jsonl")
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    record["saved_to"] = "reports/decisions_log.jsonl"
    return record


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="cogcare_tools",
        description="CogCare VR analysis tool — prints JSON.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-patients", help="List all participants.")

    for cmd_name in ("sessions", "assess", "recommend", "report-data", "family-facts"):
        p = sub.add_parser(cmd_name)
        p.add_argument("patient_id")

    p_as = sub.add_parser("analyze-session")
    p_as.add_argument("--id", dest="session_id", help="Session ID, e.g. P001-S03")
    p_as.add_argument("--file", dest="file_path", help="Path to a session JSON file")

    p_rd = sub.add_parser("record-decision")
    p_rd.add_argument("patient_id")
    p_rd.add_argument("--decision", required=True, help="APPROVE | REJECT | MODIFY")
    p_rd.add_argument("--therapist", required=True, help="Therapist name")
    p_rd.add_argument("--level", type=int, required=True, help="Recommended level 1–5")
    p_rd.add_argument("--reason", default="", help="Rationale text")

    args = parser.parse_args(argv)

    try:
        if args.cmd == "list-patients":
            out = cmd_list_patients()
        elif args.cmd == "sessions":
            out = cmd_sessions(args.patient_id)
        elif args.cmd == "assess":
            out = cmd_assess(args.patient_id)
        elif args.cmd == "recommend":
            out = cmd_recommend(args.patient_id)
        elif args.cmd == "report-data":
            out = cmd_report_data(args.patient_id)
        elif args.cmd == "family-facts":
            out = cmd_family_facts(args.patient_id)
        elif args.cmd == "analyze-session":
            if not (args.session_id or args.file_path):
                raise ToolError("Provide --id SESSION_ID or --file PATH.")
            out = cmd_analyze_session(args.session_id, args.file_path)
        elif args.cmd == "record-decision":
            out = cmd_record_decision(
                args.patient_id, args.decision, args.therapist, args.level, args.reason
            )
        else:
            raise ToolError(f"Unknown command: {args.cmd}")
    except ToolError as exc:
        out = {"error": str(exc)}
    except Exception as exc:  # never show a traceback to the agent
        out = {"error": f"Unexpected error: {exc}"}

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
