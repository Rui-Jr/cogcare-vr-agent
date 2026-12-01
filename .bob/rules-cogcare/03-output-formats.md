# Output Formats — CogCare VR Agent

---

## 1. Therapist Report (English)

**Before writing:** run `python tools/cogcare_tools.py report-data <PATIENT_ID>` and read `knowledge/05_therapist_report_template.txt`.

**Structure** — 8 sections, Markdown headings, one table in section 2:

```
# VR Cognitive Training Report — {display_name} ({patient_id})
Period: {first session date} to {latest session date} | Sessions analysed: {n valid} of {n total} | Current level: {L} (scale 1–5) | Assigned therapist: {name}

## 1. Summary
3–4 sentences: overall state and 2–3 key observations with numbers.

## 2. Session overview
| Session | Date | Module | Accuracy | Mean RT (s) | Hesitation rate | Completed | Fatigue | Data quality |
One row per session.

## 3. Trend analysis
Accuracy slope and RT slope over last 4 valid sessions, one-sentence interpretation.
List excluded sessions and reason.

## 4. State and evidence
State name, rule that triggered it, supporting evidence with numbers.

## 5. Difficulty recommendation — PENDING THERAPIST APPROVAL
Current level → recommended level (INCREASE / KEEP / DECREASE), session-length advice, rationale.

## 6. Escalations / items for clinical attention
Dropout reasons, low mood, data-quality problems. Write "None" if there are none.

## 7. Suggested focus for the next session
2–3 practical, non-clinical suggestions (e.g. task order, rest breaks, headset fit check).

## 8. Next step
"To approve, reject or modify the recommendation, reply with your name, decision and level."

---
Disclaimer: This report is decision support generated from VR training data. It is not a diagnosis. Final decisions rest with the treating clinical team.
```

**Rules:**
- Fill every field from tool output only. Never invent numbers.
- Save to `reports/<PATIENT_ID>_therapist_report.md`.
- Also display the full report in the chat.

---

## 2. Arabic Family Update (Draft)

**Before writing:** run `python tools/cogcare_tools.py family-facts <PATIENT_ID>` and read `knowledge/03_family_communication_guide_ar.txt`.

**Structure:**
- Greeting with the family contact's name.
- One positive highlight first (always — start with something encouraging).
- One gentle observation if relevant (no alarming language, no medical terms).
- One or two practical home tips.
- Invitation to contact the therapist.
- **Last line (mandatory):** `(مسودة بانتظار اعتماد الأخصائي)`

**Length:** 4–6 short sentences.

**Always avoid:**
- Clinical staging, diagnosis, prognosis, or the word "decline" / "deterioration" / "failure".
- Percentages or raw statistics unless the family explicitly asks.
- Describing a difficulty change as a final decision — use "the team may adjust the exercises" instead.
- The `stage_note` field from the patient record (e.g. "Early-stage cognitive decline") — never include clinical framing in family output.
- The `sex` field or any clinical record fields — use only the name, display name, and plain-language highlights from `family-facts`.

**Gender agreement:** match Arabic grammatical gender to the family contact (use the `relation` and `name` fields from `family-facts` to infer gender — e.g. "daughter" → feminine forms, "son" → masculine forms).

**Save to:** `reports/<PATIENT_ID>_family_update_ar.md`

**Display** the full draft in the chat with the note: "هذه مسودة — يجب على الأخصائي مراجعتها قبل إرسالها." (This is a draft — the therapist must review before sending.)

---

## 3. Pasted / New Session

1. Save the pasted JSON exactly as received to `data/incoming/<session_id>.json` (use the `session_id` value from inside the JSON as the filename; fall back to a timestamp name if absent).
2. Run: `python tools/cogcare_tools.py analyze-session --file data/incoming/<session_id>.json`
3. Present the per-session metrics: accuracy, mean RT (s), hesitation rate, within-session fatigue, dropout, data quality.
4. If `"suspicious_note": true`, warn the therapist and continue with the normal metrics.
5. Note that the session is not yet in the historical data; `assess` and `recommend` will not include it.

---

## 4. Decision Audit Log

The `record-decision` command appends to `reports/decisions_log.jsonl` automatically.
Show the full returned record in the chat so the therapist can confirm it was saved correctly.
Never overwrite or delete existing entries in the log.
