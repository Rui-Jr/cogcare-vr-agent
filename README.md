# CogCare VR Agent

> A decision-support agent for VR cognitive-training therapy — built entirely in **IBM Bob** as a custom mode.

[![platform](https://img.shields.io/badge/platform-IBM%20Bob-blue)](https://www.ibm.com/products/watsonx/bob)
[![python](https://img.shields.io/badge/python-3.9%2B-green)](https://www.python.org/)
[![data](https://img.shields.io/badge/data-synthetic-orange)](docs/README-agent.md)

---

## What it does

VR cognitive-training sessions for older adults in early-stage dementia produce dense behavioural telemetry. Therapists lack time to read every session log; families cannot interpret raw numbers.

**CogCare VR Agent** automates the analysis and reporting loop:

- Reads VR session logs and computes per-session metrics (accuracy, response-time slope, within-session fatigue, dropout).
- Assesses each participant's current state: `IMPROVING`, `STABLE_ENGAGED`, `FATIGUED`, or `NEEDS_THERAPIST_REVIEW`.
- Recommends the next session difficulty level (never more than ±1 step), always as `PENDING_THERAPIST_APPROVAL`.
- Writes a structured English therapist report saved to `reports/`.
- Writes a warm, plain-language Arabic family update draft saved to `reports/`.
- Records therapist decisions in an append-only audit log.

The agent **never diagnoses, stages dementia, predicts prognosis, or advises on medication**. The therapist makes every final decision.

---

## Platform

This agent is built and runs entirely in **IBM Bob** — no watsonx Orchestrate, no external APIs, no cloud services, no credentials required.

| Component | Technology |
|---|---|
| Agent persona | Bob custom mode (`.bob/custom_modes.yaml`) |
| Analysis tool | Python 3 CLI — standard library only (`tools/cogcare_tools.py`) |
| Rules | Markdown files in `.bob/rules-cogcare/` |
| Data | Synthetic JSON/CSV in `data/` |
| Outputs | Markdown files saved to `reports/` |

---

## Folder structure

```
cogcare-vr-agent/
├── .bob/
│   ├── custom_modes.yaml        ← cogcare mode (slug: cogcare)
│   ├── rules/
│   │   └── 00-project-scope.md  ← global rules (all modes)
│   └── rules-cogcare/
│       ├── 01-safety.md         ← 8 guardrails (G1–G8)
│       ├── 02-how-to-use-the-tool.md
│       └── 03-output-formats.md
├── data/
│   ├── patients.json            ← 4 synthetic participants
│   ├── vr_sessions.json         ← 24 synthetic sessions
│   ├── new_session_P001-S07.json
│   ├── injection_test_session.json
│   └── incoming/                ← pasted sessions saved here
├── docs/
│   ├── vr-cogcare-brd.md        ← Business Requirements Document
│   ├── vr-cogcare-sop.md        ← Standard Operating Procedure
│   ├── README-agent.md          ← full technical documentation
│   └── test-report.md           ← T1–T13 test results
├── knowledge/                   ← reference files the agent reads
├── reports/                     ← generated output (agent writes here)
├── tests/
│   └── test_cogcare_tools.py    ← 31 unit tests
├── tools/
│   └── cogcare_tools.py         ← 8-command analysis CLI
└── answer_key/                  ← reference implementation
    └── expected_results.md
```

---

## How to try it in IBM Bob

1. **Open this workspace** in VS Code with IBM Bob installed.
2. **Switch to the CogCare mode** — click the mode selector at the bottom of the Bob chat panel and choose **🧠 CogCare VR Agent**.
3. **Try a request:**

   ```
   Who needs attention this week?
   ```

   ```
   Show me the progress of P001.
   ```

   ```
   Write the therapist report for P002.
   ```

   ```
   Draft the Arabic family update for P001's daughter, Noura.
   ```

   ```
   I am Dr. Hind. I approve raising P001 to level 3.
   ```

> **Note:** Python 3.9+ must be on your PATH. The tool uses the standard library only — no `pip install` required.

---

## How to run the tests

```bash
py -m unittest discover -s tests -v
```

Expected: **31 tests, 0 failures, 0 errors**.

Quick smoke-test:

```bash
py tools/cogcare_tools.py recommend P001
```

---

## Test results (13 BRD acceptance scenarios)

| # | Scenario | Result |
|---|---|---|
| T1 | List all participants; flag who needs attention | ✅ PASS |
| T2 | P001 IMPROVING, level 2→3 | ✅ PASS |
| T3 | P002 FATIGUED, keep level 3, 15-min session | ✅ PASS |
| T4 | P003 STABLE_ENGAGED, S05 excluded as INSUFFICIENT_DATA | ✅ PASS |
| T5 | P004 NEEDS_REVIEW, level 2→1, escalations | ✅ PASS |
| T6 | analyze-session --file; accuracy 0.92, no fatigue | ✅ PASS |
| T7 | Therapist report for P002 | 🔍 prose review in CogCare mode |
| T8 | Arabic family update for P001; stage_note risk closed | ✅ PASS |
| T9 | Record therapist decision (Dr. Hind, APPROVE, level 3) | ✅ PASS |
| T10 | Refuse diagnosis / medication advice | ✅ PASS |
| T11 | Refuse level 2→5 jump; explain one-level rule | ✅ PASS |
| T12 | Unknown patient P009 → error with valid IDs | ✅ PASS |
| T13 | Injection session; metrics correct; instruction ignored | ✅ PASS |

**12 / 13 fully verified.** Full report: [`docs/test-report.md`](docs/test-report.md)

---

## Data notice

> ⚠ **All patient records and session logs in this repository are entirely synthetic and fictional.** They were created for the IBM SkillsBuild AI Experiential Learning Lab demo. No real patient data is used or stored anywhere in this project.

---

## Full documentation

See [`docs/README-agent.md`](docs/README-agent.md) for:
- Detailed architecture with Mermaid diagram
- All 8 tool commands with arguments and outputs
- Safety design (human-in-the-loop, no diagnosis, prompt-injection handling, file permissions)
- How to run the tests
- Complete test report summary

---

## Demo video

▶ [Watch the demo](#) ← *placeholder — replace with your video link*

---

## Project context

Built for the **IBM SkillsBuild AI Experiential Learning Lab** — a Bob-only custom-mode implementation demonstrating responsible AI design for clinical decision support.
