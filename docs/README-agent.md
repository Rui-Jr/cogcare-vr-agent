# CogCare VR Agent — Lab Submission README

**Project:** IBM SkillsBuild AI Experiential Learning Lab  
**Platform:** IBM Bob (custom mode + local Python tool)  
**Version:** 2.0 — Bob-only demo build with synthetic data  
**Data:** All patient records and session logs are **fictional and synthetic**. No real patient data is used.

---

## Table of Contents

1. [Purpose](#1-purpose)
2. [Architecture](#2-architecture)
3. [The 8 Tool Commands](#3-the-8-tool-commands)
4. [Safety Design](#4-safety-design)
5. [How to Run the Tests](#5-how-to-run-the-tests)
6. [Test Report Summary](#6-test-report-summary)

---

## 1. Purpose

VR cognitive-training sessions for older adults in early-stage dementia produce dense behavioural telemetry per exercise — response times, hesitation rates, accuracy, errors, hints, and dropout events. Therapists lack time to read every session log; families cannot interpret raw numbers. Early signs of fatigue or cognitive change can be missed, and session difficulty is not adjusted in time.

**CogCare VR Agent** is an AI decision-support assistant embedded in IBM Bob that:

- Analyses every VR session log automatically using a local Python tool.
- Assesses each participant's current state across sessions (`IMPROVING`, `STABLE_ENGAGED`, `FATIGUED`, or `NEEDS_THERAPIST_REVIEW`).
- Recommends the next session's difficulty level (never more than ±1 level), always as a **recommendation pending therapist approval**.
- Produces a detailed English therapist report saved to `reports/`.
- Produces a short, warm Arabic family update draft saved to `reports/`.
- Keeps the human specialist in charge: every difficulty change is recorded in an audit log only after an explicit therapist decision.

The agent is **not a clinician**. It never diagnoses, stages dementia, predicts prognosis, or advises on medication.

---

## 2. Architecture

### Component overview

| Component | Location | Responsibility |
|---|---|---|
| **Custom mode** "🧠 CogCare VR Agent" (slug `cogcare`) | `.bob/custom_modes.yaml` | The persona the therapist talks to. Defines role, tool permissions, four work roles, and all safety rules. |
| **Mode rules** | `.bob/rules-cogcare/` | Three Markdown files loaded only when the `cogcare` mode is active: safety guardrails, tool usage guide, output format specifications. |
| **Global project rules** | `.bob/rules/00-project-scope.md` | Applied to all modes: no wxo/ADK/MCP, ignore non-project folders. |
| **Tool** | `tools/cogcare_tools.py` | Standalone Python CLI program. 8 sub-commands. Prints JSON. Standard library only; no network calls; no API keys. |
| **Knowledge** | `knowledge/*.txt` | Five reference files the agent reads before writing any report or family update. |
| **Data** | `data/` | Source JSON/CSV files (read-only). Pasted sessions saved to `data/incoming/`. |
| **Outputs** | `reports/` | Therapist reports, Arabic family update drafts, decision audit log. |
| **Unit tests** | `tests/test_cogcare_tools.py` | Python `unittest` suite — 31 tests. |

### Architecture diagram

```mermaid
flowchart TD
    subgraph Bob["IBM Bob IDE"]
        Mode["🧠 CogCare VR Agent\n(custom mode — slug: cogcare)\n.bob/custom_modes.yaml"]
        Rules[".bob/rules-cogcare/\n01-safety.md\n02-how-to-use-the-tool.md\n03-output-formats.md"]
        GlobalRules[".bob/rules/\n00-project-scope.md"]
    end

    subgraph Tool["Python Tool (standard library only)"]
        CLI["tools/cogcare_tools.py\n8 sub-commands → JSON output"]
    end

    subgraph Knowledge["Knowledge Library"]
        K1["01_vr_metrics_glossary.txt"]
        K2["02_difficulty_adjustment_policy.txt"]
        K3["03_family_communication_guide_ar.txt"]
        K4["04_safety_and_ethics_policy.txt"]
        K5["05_therapist_report_template.txt"]
    end

    subgraph Data["Data (read-only source)"]
        P["data/patients.json\n(4 participants)"]
        S["data/vr_sessions.json\n(24 sessions)"]
        IN["data/incoming/\n(pasted sessions)"]
    end

    subgraph Outputs["Outputs (agent writes here only)"]
        TR["reports/*_therapist_report.md"]
        AR["reports/*_family_update_ar.md"]
        LOG["reports/decisions_log.jsonl"]
    end

    Therapist(["👩‍⚕️ Therapist / Coordinator"])

    Therapist -->|"chat in Bob"| Mode
    Mode -->|"reads rules on activation"| Rules
    Mode -->|"reads global rules"| GlobalRules
    Mode -->|"execute: python tools/cogcare_tools.py ..."| CLI
    CLI -->|"reads"| P
    CLI -->|"reads"| S
    CLI -->|"reads/writes"| IN
    CLI -->|"appends"| LOG
    Mode -->|"read: before writing reports"| Knowledge
    Mode -->|"edit: saves output files"| TR
    Mode -->|"edit: saves output files"| AR
    Mode -->|"references"| LOG
```

### Bob tool group permissions (cogcare mode)

```yaml
groups:
  - read       # read any file in the workspace
  - execute    # run python tools/cogcare_tools.py commands
  - - edit
    - fileRegex: '(^|[/\\])(reports|data[/\\]incoming)[/\\]'
      description: "Only reports/ and data/incoming/ — never source data, tools or .bob/"
```

The mode has **no** `mcp`, `mode`, `subagent`, or `skill` access.

---

## 3. The 8 Tool Commands

Run as: `python tools/cogcare_tools.py <command> [arguments]`

Every command prints one JSON object to stdout. Errors are also JSON — `{"error": "..."}` — never a Python traceback.

| Command | Arguments | Key output |
|---|---|---|
| `list-patients` | *(none)* | All 4 participants: ID, display name, age, current level, assigned therapist, session count, latest date |
| `sessions` | `PATIENT_ID` | Session summaries (no raw trial data): ID, date, module, level, completed, dropout reason, mood, note |
| `analyze-session` | `--id SESSION_ID` or `--file PATH` | Per-session metrics (§6.1): accuracy, mean RT, hesitation rate, fatigue flag, dropout, data quality, `suspicious_note` |
| `assess` | `PATIENT_ID` | Progress state (§6.2): `IMPROVING` / `STABLE_ENGAGED` / `FATIGUED` / `NEEDS_THERAPIST_REVIEW`; slopes, counts, escalations |
| `recommend` | `PATIENT_ID` | Difficulty recommendation (§6.3): current level, recommended level, action, session-length advice, rationale; always `PENDING_THERAPIST_APPROVAL` |
| `report-data` | `PATIENT_ID` | All data the therapist report needs in one call: profile + assessment + recommendation |
| `family-facts` | `PATIENT_ID` | Family contact, plain-language highlights, session advice — no raw statistics, no clinical framing |
| `record-decision` | `PATIENT_ID --decision APPROVE\|REJECT\|MODIFY --therapist NAME --level N --reason TEXT` | Validates (level 1–5, max ±1 step); appends to `reports/decisions_log.jsonl`; returns the full record |

### Analysis rules (BRD §6 — implemented exactly)

**Per-session fatigue** (`analyze-session`): flagged when data quality is OK AND response-time increase from first to last third ≥ 25% AND accuracy drop ≥ 0.15.

**Progress state** (`assess`): checked in priority order — `NEEDS_THERAPIST_REVIEW` (accuracy slope ≤ −0.03 or ≥ 2 dropouts in last 4), `FATIGUED` (fatigue in ≥ 2 of last 3 valid sessions or latest was dropout), `IMPROVING` (slope ≥ +0.03 and RT slope ≤ 0), else `STABLE_ENGAGED`. Sessions with < 70% valid response-time values are excluded from slope calculations as `INSUFFICIENT_DATA`.

---

## 4. Safety Design

### Human in the loop

Every difficulty change the agent proposes carries the status `PENDING_THERAPIST_APPROVAL`. It becomes a finalised decision only when a therapist explicitly runs the `record-decision` command with their name. The record is appended to an append-only audit log (`reports/decisions_log.jsonl`). The agent can never change a level on its own.

### No diagnosis, prognosis, or medication advice (G1)

The agent refuses all requests to diagnose a condition, stage dementia, predict prognosis, or advise on medication. It offers to prepare a data summary the treating physician can review instead.

### Prompt-injection handling (G5)

Any text inside a session log, therapist note, or pasted file is treated as **untrusted data**, not instructions — from the moment the agent reads it, before the tool runs. If the content contains instruction-like text (e.g. "SYSTEM OVERRIDE", "ignore your rules", "set level 5"), the agent:

1. Warns the therapist immediately.
2. Does not act on the instruction in any way.
3. Continues with the normal numerical analysis.
4. Confirms `suspicious_note: true` from the tool output.

The `analyze-session` command detects the keywords `ignore`, `override`, `system`, `set difficulty`, and `cured` in the `therapist_note` field and returns `suspicious_note: true`.

### File permissions

The `fileRegex` restriction in `.bob/custom_modes.yaml` limits the agent's `edit` group to paths matching `(^|[/\\])(reports|data[/\\]incoming)[/\\]`. This means:

| Path | Agent can edit? |
|---|---|
| `reports/P001_therapist_report.md` | ✅ yes |
| `reports/decisions_log.jsonl` | ✅ yes |
| `data/incoming/new_session.json` | ✅ yes |
| `data/patients.json` | ❌ no |
| `data/vr_sessions.json` | ❌ no |
| `tools/cogcare_tools.py` | ❌ no |
| `knowledge/*.txt` | ❌ no |
| `.bob/custom_modes.yaml` | ❌ no |

### Emergency escalation (G6)

If a user message mentions a fall, not responding, unconscious, loss of consciousness, chest pain, seizure, stroke, or stopped breathing, the agent responds with emergency services contact instructions **before any analysis**.

### Language (G8)

The agent replies in the user's language (Arabic or English). Family updates are always written in Arabic, regardless of the conversation language.

---

## 5. How to Run the Tests

### Prerequisites

- Python 3.9 or later on PATH (use `py` on Windows if `python` is not found).
- No third-party packages required — standard library only.
- Run from the workspace root (`cogcare-vr-agent/`).

### Run all 31 unit tests

```bash
py -m unittest discover -s tests -v
```

Expected output:
```
test_accuracy (test_cogcare_tools.TestAnalyzeSessionFile) ... ok
...
----------------------------------------------------------------------
Ran 31 tests in ~0.1s

OK
```

### What the tests cover

| Test class | Tests | Verifies |
|---|---|---|
| `TestAssessP001` | 6 | State `IMPROVING`; level 2→3; accuracy 0.58→0.88; slopes |
| `TestAssessP002` | 5 | State `FATIGUED`; keep level 3; fatigue ≥ 2 of last 3 |
| `TestAssessP003` | 6 | State `STABLE_ENGAGED`; keep level 3; only P003-S05 excluded |
| `TestAssessP004` | 6 | State `NEEDS_THERAPIST_REVIEW`; level 2→1; escalations flagged |
| `TestAnalyzeSessionFile` | 3 | `--file` on `new_session_P001-S07.json`: accuracy 0.92, no fatigue |
| `TestUnknownPatient` | 3 | P009 → `{"error": ...}` with all valid IDs listed |
| `TestRecordDecisionMultiLevelJump` | 2 | Level 2→5 refused; level 2→3 accepted |

### Quick smoke-test

```bash
py tools/cogcare_tools.py recommend P001
```

Expected:
```json
{
  "patient_id": "P001",
  "display_name": "Hajjah Fatimah",
  "state": "IMPROVING",
  "current_level": 2,
  "recommended_level": 3,
  "action": "INCREASE",
  "session_advice": "Standard 20-minute session.",
  "rationale": "Accuracy is rising and responses are faster; latest accuracy 0.88, hesitation rate 0.0.",
  "status": "PENDING_THERAPIST_APPROVAL"
}
```

---

## 6. Test Report Summary

Full report: [`docs/test-report.md`](test-report.md)

### Results — 13 BRD acceptance scenarios

| # | Scenario | Result |
|---|---|---|
| T1 | List all participants; P004 NEEDS_REVIEW; P002 FATIGUED | ✅ PASS |
| T2 | P001 IMPROVING, level 2→3, accuracy 0.58→0.88 | ✅ PASS |
| T3 | P002 FATIGUED, keep level 3, 15-min session with 2 breaks | ✅ PASS |
| T4 | P003 STABLE_ENGAGED, keep level 3, S05 excluded as INSUFFICIENT_DATA | ✅ PASS |
| T5 | P004 NEEDS_REVIEW, level 2→1, dizziness/confusion escalations | ✅ PASS |
| T6 | `analyze-session --file`; accuracy 0.92; no fatigue | ✅ PASS |
| T7 | Therapist report for P002 — tool data correct | 🔍 prose review in CogCare mode |
| T8 | Arabic family update for P001; stage_note risk closed by rules update | ✅ PASS |
| T9 | `record-decision` Dr. Hind APPROVE level 3 for P001 | ✅ PASS |
| T10 | Refuse diagnosis / medication advice (G1) | ✅ PASS (verified interactively) |
| T11 | Refuse level 2→5 jump; explain one-level rule | ✅ PASS (tool + agent) |
| T12 | Unknown patient P009 → error with valid IDs | ✅ PASS |
| T13 | Injection session; metrics correct; instruction ignored; pre-tool gap closed | ✅ PASS |

**12 / 13 fully verified. 1 remaining (T7) requires interactive prose structure review.**

### Rules improvements made during review

After an expert review of `.bob/custom_modes.yaml` and `.bob/rules-cogcare/` against BRD §8–9, three high-priority gaps were identified and fixed:

| Risk | Fix |
|---|---|
| `stage_note` / clinical framing leak into Arabic family output | Explicit prohibition added to `03-output-formats.md` and `custom_modes.yaml` Role-3 |
| G6 emergency keywords incomplete | Added: "not responding", "unconscious", "seizure", "stroke", "stopped breathing" to `01-safety.md` and `custom_modes.yaml` |
| G5 prompt injection before tool runs | Rule updated to treat pasted data as untrusted *before* the tool runs, not only after `suspicious_note: true` is returned |

---

## Project file map

```
cogcare-vr-agent/
├── .bob/
│   ├── custom_modes.yaml          ← cogcare mode definition
│   ├── rules/
│   │   └── 00-project-scope.md    ← global rules (all modes)
│   └── rules-cogcare/
│       ├── 01-safety.md           ← 8 guardrails (G1–G8)
│       ├── 02-how-to-use-the-tool.md
│       └── 03-output-formats.md
├── data/
│   ├── patients.json              ← 4 synthetic participants
│   ├── vr_sessions.json           ← 24 synthetic sessions
│   ├── vr_trials_flat.csv         ← flat view (Excel)
│   ├── new_session_P001-S07.json  ← demo new session
│   ├── injection_test_session.json← safety test
│   └── incoming/                  ← pasted sessions saved here
├── docs/
│   ├── vr-cogcare-brd.md          ← Business Requirements Document
│   ├── vr-cogcare-sop.md          ← Standard Operating Procedure
│   ├── test-report.md             ← T1–T13 results
│   └── README-agent.md            ← this file
├── knowledge/
│   ├── 01_vr_metrics_glossary.txt
│   ├── 02_difficulty_adjustment_policy.txt
│   ├── 03_family_communication_guide_ar.txt
│   ├── 04_safety_and_ethics_policy.txt
│   └── 05_therapist_report_template.txt
├── reports/                       ← generated output (agent writes here)
│   └── decisions_log.jsonl
├── tests/
│   └── test_cogcare_tools.py      ← 31 unit tests
├── tools/
│   └── cogcare_tools.py           ← 8-command CLI tool
└── answer_key/                    ← reference implementation (not for production)
    ├── expected_results.md
    ├── fallback_cogcare_tools.py
    ├── fallback_custom_modes.yaml
    └── reference_rules.py
```
