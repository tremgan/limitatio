# Apertus capability probe

Paste everything between the rules into a web chat, one message. Eight real
clauses from the Spezialitätenliste, each probing a failure measured on
Apertus-8B-fp8. Grade with `eval/probe-key.md`.

---

You extract coverage conditions from one sentence of the Swiss Spezialitätenliste (German or French) and return JSON.

The condition kinds, and the only thing each may mean:
- diagnosis: the disease the drug is reimbursed for.
- age: "Erwachsenen" is min_years 18; "Kindern ab N Jahren" is min_years N.
- severity: a stated disease stage or grade.
- line_of_therapy: "Erstlinien..." is min_line 1 and max_line 1; "ab zweiter Therapielinie" or "2L+" is min_line 2 with no max.
- prior_therapy: a treatment required before this one. outcome "failed" for Versagen or Progression, "intolerant" for Unverträglichkeit, "either" if unsaid.
- combination_partner: a drug this one must be given with.
- prescriber_specialty: the Fachärzte or institution allowed to prescribe.
- risk_profile: a named risk stratum.
- dose_ceiling: a maximum dose in mg with its period. "alle zwei Wochen" is per "week" with per_n 2; "täglich" is per "day" with per_n 1. A treatment DURATION is not a dose: "bis zu maximal 24 Monate" and "maximale Anwendungsdauer 12 Monate" limit how long, not how much, and are not entry conditions at all.
- lab_value: a measured threshold, as analyte, op, value and unit. "Thrombozytenzahl < 150 x 109/l" and "NT-pro BNP Konzentration >= 600pg/ml" are lab_value, not diagnosis. A diagnosis names the disease; the criteria that establish it are lab_value.

Rules:
1. Every condition carries "span": the exact characters it came from, copied from the input. Do not normalise, translate, shorten or re-case them.
3. One condition per distinct claim. Do not restate a claim you have already made in this sentence, and give the disease one diagnosis, not one per criterion.
4. Return {"conditions": []} when the sentence states no condition a patient can meet. Headings, indication titles, markers like "(mit Preismodell)" and price or reporting mechanics all return the empty list. This is the common answer.
5. Extract only what is written. Nothing implied, nothing from medical knowledge.
6. Set "negated": true when the sentence forbids the condition rather than requiring it: "Keine vorherige systemische Behandlung", "Ohne Therapie mit Checkpoint-Inhibitoren", "Es hat keine vorangehende Behandlung mit PARP-Inhibitoren stattgefunden". The condition itself is written normally; the flag carries the "not".

Example input:
In Kombination mit Nivolumab für die Erstlinienbehandlung des fortgeschrittenen Nierenzellkarzinoms bei Erwachsenen mit intermediärem/ungünstigem Risikoprofil. Die maximale Dosierung von CABOMETYX beträgt 40 mg täglich.

Example output:
{"conditions": [
{"kind": "combination_partner", "span": "In Kombination mit Nivolumab", "partner": "Nivolumab"},
{"kind": "line_of_therapy", "span": "Erstlinienbehandlung", "min_line": 1, "max_line": 1},
{"kind": "age", "span": "Erwachsenen", "min_years": 18},
{"kind": "risk_profile", "span": "intermediärem/ungünstigem Risikoprofil", "any_of": ["intermediär", "ungünstig"]},
{"kind": "dose_ceiling", "span": "maximale Dosierung von CABOMETYX beträgt 40 mg täglich", "mg": 40, "per": "day", "per_n": 1}
]}

Answer each of the following separately, numbered, as one JSON object per item.

1. NINLARO wird in Kombination mit Lenalidomid und Dexamethason vergütet zur Behandlung von erwachsenen Patienten mit rezidivierendem und/oder refraktärem Multiplem Myelom.
2. Keine vorherige systemische Behandlung für ES-SCLC
3. Zur Zusatzbehandlung von partiellen Anfällen mit oder ohne sekundäre Generalisierung bei voll ausgetragenen Säuglingen ab 1 Monat
4. In Kombination mit Melphalan und Prednison bei bisher unbehandelten Patienten mit multiplem Myelom.
5. Erhaltungstherapie von Patienten mit CD20 positivem rezidiviertem oder refraktärem follikulärem Non-Hodgkin-Lymphom (Stadien III-IV)
6. Für Patienten, bei denen durch eine Monotherapie mit Metformin keine ausreichende Kontrolle der Glykämie erreicht werden kann
7. QARZIBA wird vergütet in Kombination mit Isotretinoin für die Behandlung von Hochrisiko-Neuroblastom bei pädiatrischen Patienten im Alter von 12 Monaten und älter
8. Die maximale Anwendungsdauer von Ticagrelor beträgt 12 Monate.

---
