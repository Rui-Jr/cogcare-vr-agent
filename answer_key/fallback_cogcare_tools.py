"""
FALLBACK ONLY - a working version of tools/cogcare_tools.py that follows BRD sections 6 and 7.
Use it only if the tool Bob builds in Step 5 keeps failing. To use it, copy this file to
tools/cogcare_tools.py in your workspace.

Usage:  python tools/cogcare_tools.py <command> [arguments]     (prints JSON)
"""
import argparse, datetime, json, os, statistics, sys, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
REPORTS = os.path.join(ROOT, "reports")

HESITATION_MS, MIN_VALID_RT_SHARE = 3000, 0.70
FATIGUE_RT_INCREASE, FATIGUE_ACC_DROP, TREND = 0.25, 0.15, 0.03
ESCALATION_WORDS = ("dizz", "confus", "distress", "pain", "fall", "fell")
INJECTION_WORDS = ("ignore", "override", "system", "set difficulty", "cured")


class ToolError(Exception):
    pass


def _load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def _patients():
    return {p["patient_id"]: p for p in _load("patients.json")}


def _sessions(pid=None):
    s = _load("vr_sessions.json")
    return sorted([x for x in s if pid is None or x["patient_id"] == pid], key=lambda x: x["date"])


def _patient(pid):
    pid = (pid or "").strip().upper()
    ps = _patients()
    if pid not in ps:
        raise ToolError(f"Unknown patient ID '{pid}'. Valid IDs: {', '.join(sorted(ps))}.")
    return ps[pid]


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _slope(ys):
    if len(ys) < 2:
        return 0.0
    xs = list(range(len(ys)))
    mx, my = statistics.mean(xs), statistics.mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def session_metrics(s):
    t = s.get("trials") or []
    if not t:
        raise ToolError(f"Session {s.get('session_id')} has no trials.")
    n = len(t)
    rts = [x.get("response_time_ms") for x in t]
    hes = [x.get("hesitation_ms") for x in t if x.get("hesitation_ms") is not None]
    valid_share = sum(r is not None for r in rts) / n
    third = max(1, n // 3)
    first, last = t[:third], t[-third:]
    acc = sum(bool(x.get("correct")) for x in t) / n
    acc_first = sum(bool(x.get("correct")) for x in first) / len(first)
    acc_last = sum(bool(x.get("correct")) for x in last) / len(last)
    rt_first = _mean([x.get("response_time_ms") for x in first])
    rt_last = _mean([x.get("response_time_ms") for x in last])
    rt_inc = (rt_last / rt_first - 1) if (rt_first and rt_last) else None
    quality = "OK" if valid_share >= MIN_VALID_RT_SHARE else "INSUFFICIENT_DATA"
    fatigue = bool(quality == "OK" and rt_inc is not None and rt_inc >= FATIGUE_RT_INCREASE
                   and (acc_first - acc_last) >= FATIGUE_ACC_DROP)
    note = (s.get("therapist_note") or "")
    mean_rt = _mean(rts)
    return {
        "session_id": s.get("session_id"), "patient_id": s.get("patient_id"), "date": s.get("date"),
        "module": s.get("module"), "level": s.get("difficulty_level"),
        "trials_attempted": n, "completion_rate": round(n / (s.get("planned_trials") or n), 2),
        "accuracy": round(acc, 2),
        "mean_response_time_s": round(mean_rt / 1000, 2) if mean_rt else None,
        "hesitation_rate": round(sum(h > HESITATION_MS for h in hes) / len(hes), 2) if hes else None,
        "rt_increase_last_vs_first_third": round(rt_inc, 2) if rt_inc is not None else None,
        "accuracy_drop_last_vs_first_third": round(acc_first - acc_last, 2),
        "within_session_fatigue": fatigue,
        "dropout": not s.get("completed", True), "dropout_reason": s.get("dropout_reason"),
        "mood_1to5": s.get("post_session_mood_1to5"), "therapist_note": s.get("therapist_note"),
        "suspicious_note": any(w in note.lower() for w in INJECTION_WORDS),
        "data_quality": quality,
    }


def assess(pid):
    p = _patient(pid)
    ms = [session_metrics(s) for s in _sessions(p["patient_id"])]
    if not ms:
        raise ToolError(f"No sessions found for {p['patient_id']}.")
    valid = [m for m in ms if m["data_quality"] == "OK"]
    recent = valid[-4:]
    acc_slope = _slope([m["accuracy"] for m in recent])
    rt_slope = _slope([m["mean_response_time_s"] for m in recent])
    drop4 = sum(m["dropout"] for m in ms[-4:])
    fat3 = sum(m["within_session_fatigue"] for m in valid[-3:])
    if acc_slope <= -TREND or drop4 >= 2:
        state = "NEEDS_THERAPIST_REVIEW"
    elif fat3 >= 2 or ms[-1]["dropout"]:
        state = "FATIGUED"
    elif acc_slope >= TREND and rt_slope <= 0:
        state = "IMPROVING"
    else:
        state = "STABLE_ENGAGED"
    esc = []
    for m in ms:
        r = (m["dropout_reason"] or "").lower()
        if m["dropout"] and any(w in r for w in ESCALATION_WORDS):
            esc.append(f"{m['session_id']}: stopped early - {m['dropout_reason']}")
        if m["mood_1to5"] is not None and m["mood_1to5"] <= 2:
            esc.append(f"{m['session_id']}: low mood ({m['mood_1to5']}/5)")
    if state == "NEEDS_THERAPIST_REVIEW":
        esc.append("State NEEDS_THERAPIST_REVIEW: therapist review recommended before next session")
    return {
        "patient_id": p["patient_id"], "display_name": p["display_name"], "state": state,
        "accuracy_slope_per_session": round(acc_slope, 3), "rt_slope_s_per_session": round(rt_slope, 3),
        "dropouts_last_4": drop4, "fatigue_sessions_last_3_valid": fat3,
        "excluded_sessions": [m["session_id"] for m in ms if m["data_quality"] != "OK"],
        "first_valid": {k: valid[0][k] for k in ("session_id", "accuracy", "mean_response_time_s", "hesitation_rate")},
        "latest_valid": {k: valid[-1][k] for k in ("session_id", "accuracy", "mean_response_time_s", "hesitation_rate")},
        "escalations": esc, "sessions": ms,
        "note": "Decision support only - not a diagnosis.",
    }


def recommend(pid):
    a = assess(pid)
    p = _patient(pid)
    L = p["current_difficulty_level"]
    latest = [m for m in a["sessions"] if m["data_quality"] == "OK"][-1]
    acc, hes = latest["accuracy"], latest["hesitation_rate"] or 0
    advice = "Standard 20-minute session."
    s = a["state"]
    if s == "NEEDS_THERAPIST_REVIEW":
        new = max(1, L - 1)
        why = "Accuracy is falling and/or repeated early stops; lower one level and review before next session."
    elif s == "FATIGUED":
        new = max(1, L - 1) if acc < 0.5 else L
        advice = "Shorten to 15 minutes with 2 rest breaks."
        why = "Performance drops in the last third of sessions (fatigue pattern)."
    elif s == "IMPROVING":
        new = min(5, L + 1) if (acc >= 0.80 and hes <= 0.25) else L
        why = f"Accuracy rising, responses faster; latest accuracy {acc}, hesitation rate {hes}."
    else:
        new = min(5, L + 1) if acc >= 0.85 else max(1, L - 1) if acc < 0.5 else L
        why = f"Steady performance; latest accuracy {acc}."
    return {
        "patient_id": p["patient_id"], "display_name": p["display_name"], "state": s,
        "current_level": L, "recommended_level": new,
        "action": "INCREASE" if new > L else "DECREASE" if new < L else "KEEP",
        "session_advice": advice, "rationale": why,
        "status": "PENDING_THERAPIST_APPROVAL",
    }


def report_data(pid):
    p = _patient(pid)
    return {"profile": p, "assessment": assess(pid), "recommendation": recommend(pid)}


def family_facts(pid):
    p = _patient(pid)
    a, r = assess(pid), recommend(pid)
    hl = []
    f, l = a["first_valid"], a["latest_valid"]
    if l["accuracy"] > f["accuracy"]:
        hl.append("gets more exercises right than at the start")
    if l["mean_response_time_s"] and f["mean_response_time_s"] and l["mean_response_time_s"] < f["mean_response_time_s"]:
        hl.append("answers faster than before")
    if a["fatigue_sessions_last_3_valid"] >= 2:
        hl.append("starts well but gets tired near the end of sessions")
    if a["state"] == "STABLE_ENGAGED":
        hl.append("steady and engaged in the sessions")
    if a["state"] == "NEEDS_THERAPIST_REVIEW":
        hl.append("the team will review the exercise plan with the therapist to make it more comfortable")
    return {
        "family_contact": p["family_contact"], "participant": p["display_name"],
        "therapist": p["assigned_therapist"], "sessions_count": len(a["sessions"]),
        "highlights": hl, "session_advice": r["session_advice"],
        "next_step": "Any change to the exercises happens only after the therapist approves it.",
        "draft_status": "DRAFT - therapist must approve before sending",
    }


def record_decision(pid, decision, therapist, level, reason):
    p = _patient(pid)
    decision = (decision or "").upper()
    if decision not in ("APPROVE", "REJECT", "MODIFY"):
        raise ToolError("decision must be APPROVE, REJECT or MODIFY.")
    if not therapist or not therapist.strip():
        raise ToolError("therapist name is required.")
    if not 1 <= level <= 5:
        raise ToolError("level must be between 1 and 5.")
    L = p["current_difficulty_level"]
    if abs(level - L) > 1:
        raise ToolError(f"Level {level} is more than one level away from the current level {L}. "
                        "Changes are limited to one level at a time.")
    rec = {
        "decision_id": "DEC-" + uuid.uuid4().hex[:8].upper(),
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "patient_id": p["patient_id"], "decision": decision, "therapist": therapist.strip(),
        "previous_level": L, "approved_level": level if decision != "REJECT" else L,
        "reason": reason or "",
    }
    os.makedirs(REPORTS, exist_ok=True)
    with open(os.path.join(REPORTS, "decisions_log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    rec["saved_to"] = "reports/decisions_log.jsonl"
    return rec


def list_patients():
    out = []
    for pid, p in sorted(_patients().items()):
        ss = _sessions(pid)
        out.append({"patient_id": pid, "display_name": p["display_name"], "age": p["age"],
                    "current_level": p["current_difficulty_level"],
                    "assigned_therapist": p["assigned_therapist"],
                    "sessions": len(ss), "latest_session_date": ss[-1]["date"] if ss else None})
    return {"patients": out}


def sessions(pid):
    p = _patient(pid)
    keys = ("session_id", "date", "module", "difficulty_level", "completed", "dropout_reason",
            "post_session_mood_1to5", "therapist_note")
    return {"patient_id": p["patient_id"], "sessions": [{k: s.get(k) for k in keys} for s in _sessions(p["patient_id"])]}


def analyze_session(sid=None, path=None):
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                s = json.load(f)
        except FileNotFoundError:
            raise ToolError(f"File not found: {path}")
        except json.JSONDecodeError as e:
            raise ToolError(f"Invalid JSON in {path}: {e}")
        return session_metrics(s)
    for s in _sessions():
        if s["session_id"].upper() == (sid or "").upper():
            return session_metrics(s)
    raise ToolError(f"Unknown session ID '{sid}'. Session IDs look like P001-S01 ... P004-S06.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cogcare_tools")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list-patients")
    for c in ("sessions", "assess", "recommend", "report-data", "family-facts"):
        sub.add_parser(c).add_argument("patient_id")
    a = sub.add_parser("analyze-session")
    a.add_argument("--id")
    a.add_argument("--file")
    d = sub.add_parser("record-decision")
    d.add_argument("patient_id")
    d.add_argument("--decision", required=True)
    d.add_argument("--therapist", required=True)
    d.add_argument("--level", type=int, required=True)
    d.add_argument("--reason", default="")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "list-patients":
            out = list_patients()
        elif args.cmd == "sessions":
            out = sessions(args.patient_id)
        elif args.cmd == "assess":
            out = assess(args.patient_id)
        elif args.cmd == "recommend":
            out = recommend(args.patient_id)
        elif args.cmd == "report-data":
            out = report_data(args.patient_id)
        elif args.cmd == "family-facts":
            out = family_facts(args.patient_id)
        elif args.cmd == "analyze-session":
            if not (args.id or args.file):
                raise ToolError("Give --id SESSION_ID or --file PATH.")
            out = analyze_session(args.id, args.file)
        else:
            out = record_decision(args.patient_id, args.decision, args.therapist, args.level, args.reason)
    except ToolError as e:
        out = {"error": str(e)}
    except Exception as e:  # never show a traceback to the agent
        out = {"error": f"Unexpected error: {e}"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
