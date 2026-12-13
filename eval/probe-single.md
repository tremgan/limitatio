# Re-probe, one clause per conversation

The first probe put eight clauses in one message and the model bled text
between them: item 1 came back with a span belonging to item 4, and item 3
was folded into item 1 and never answered. Production never does that -- one
call, one clause, a fresh context -- so those results were invalid.

Only the four items whose grade the confound could have changed are here.
Items 5, 6 and 7 passed *despite* the contamination, so they stand.

**Start a new conversation for each block.** Not a new message in the same
chat -- the earlier clauses stay in context and that is the thing being
controlled for.

## Item 1

```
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

NINLARO wird in Kombination mit Lenalidomid und Dexamethason vergütet zur Behandlung von erwachsenen Patienten mit rezidivierendem und/oder refraktärem Multiplem Myelom.
```

## Item 2

```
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

Keine vorherige systemische Behandlung für ES-SCLC
```

## Item 4

```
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

In Kombination mit Melphalan und Prednison bei bisher unbehandelten Patienten mit multiplem Myelom.
```

## Item 8

```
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

Die maximale Anwendungsdauer von Ticagrelor beträgt 12 Monate.
```

