// Three worked examples: the clinical summary a service would send, the facts
// that summary actually carries, and the answer the compiled Limitatio gives.
//
// Written around the cases in eval/cases/, one per verdict, because a demo that
// only ever shows `satisfied` hides the two answers that matter: the clause that
// fails, and the fact the request has not stated. The summaries are prose on
// purpose -- what a physician has is a letter, and the gap between that letter
// and the fields below it is the work this tool does.
//
// Labelled rather than named. Plausible Swiss names resolve: every one tried
// returned living people in Bernese phone and business directories, and these
// are fabricated oncology records on a public page. A label cannot be mistaken
// for a person, and it says what the records are.

export const CASES = [
  {
    id: "opdivo",
    name: "Patient A",
    age: 64,
    trademark: "Opdivo",
    // The indication, not just the drug. Without it `/check` answers every
    // block of the preparation, so this patient came back as an `unknown` on
    // 20461.18 beside a `violated` on 22095.11 -- a dose clause about a
    // different regimen -- and the one the summary is about was buried.
    indication_code: "20461.18",
    headline: "First-line renal cell carcinoma, nivolumab with cabozantinib",
    patient: [
      ["Presentation", "64-year-old man, referred from urology after a right radical "
        + "nephrectomy six weeks ago for a clear-cell renal cell carcinoma."],
      ["Staging", "Three pulmonary metastases on restaging CT, no bone or CNS disease. "
        + "Treatment-naive for systemic therapy."],
      ["Performance", "ECOG 1, normal renal and hepatic function, blood pressure "
        + "controlled on a single agent."],
      ["Plan", "Nivolumab plus cabozantinib, first line, starting in two weeks at the "
        + "day clinic."],
      ["Not in the letter", "The referral records the histology and the metastatic sites "
        + "but never states the IMDC risk category, which this block requires, and gives "
        + "no dose against its \"240 mg alle 2 Wochen\". Two facts short, and the answer "
        + "names both rather than guessing either."],
    ],
    case: {
      age_years: 64,
      diagnosis: ["fortgeschrittenes Nierenzellkarzinom"],
      line_of_therapy: 1,
      combination_partners: ["Cabozantinib"],
    },
  },
  {
    id: "ninlaro",
    name: "Patient B",
    age: 71,
    trademark: "Ninlaro",
    indication_code: "20593.01",
    headline: "Relapsed multiple myeloma, ixazomib with lenalidomide",
    patient: [
      ["Presentation", "71-year-old woman with a multiple myeloma diagnosed four years "
        + "ago, now in second relapse."],
      ["Prior therapy", "Bortezomib-based induction followed by autologous transplant, "
        + "then daratumumab maintenance. Both have failed."],
      ["Current", "Rising free light chains and two new lytic lesions on skeletal survey, "
        + "so treatment is being resumed."],
      ["Plan", "Ixazomib with lenalidomide and dexamethasone."],
      ["In the letter", "Age, the relapsed and refractory course, both prior lines and "
        + "the combination partner are documented."],
    ],
    case: {
      age_years: 71,
      diagnosis: ["rezidivierendes Multiples Myelom"],
      prior_therapies: [{ name: "Bortezomib", outcome: "failed" },
                        { name: "Daratumumab", outcome: "failed" }],
      combination_partners: ["Lenalidomid"],
    },
  },
  {
    id: "talzenna",
    name: "Patient C",
    age: 47,
    trademark: "Talzenna",
    indication_code: "20978.01",
    headline: "BRCA-mutated breast cancer, with a prior PARP inhibitor",
    patient: [
      ["Presentation", "47-year-old woman with a locally advanced HER2-negative breast "
        + "carcinoma carrying a deleterious germline BRCA mutation."],
      ["Prior therapy", "A taxane, and then a PARP inhibitor at another centre. Both "
        + "have failed."],
      ["Current", "Referred for talazoparib monotherapy, prescribed by oncology."],
      ["Plan", "Talazoparib, single agent."],
      ["The problem", "Among the conditions this block requires cumulatively is \"Es hat "
        + "keine vorangehende Behandlung mit PARP-Inhibitoren stattgefunden\", and the "
        + "request records exactly that. The clause is contradicted, not merely absent, "
        + "which is the one answer no amount of further paperwork changes."],
    ],
    case: {
      age_years: 47,
      diagnosis: ["Mammakarzinom"],
      prescriber_specialty: "Onkologie",
      prior_therapies: [{ name: "PARP-Inhibitoren", outcome: "failed" },
                        { name: "Taxan", outcome: "failed" }],
    },
  },
];

// What the structured request carries, in the reader's words rather than the
// schema's: the point of the page is the distance between the letter and this.
const FIELD_LABEL = {
  age_years: "Age",
  diagnosis: "Diagnosis",
  line_of_therapy: "Line of therapy",
  prior_therapies: "Prior therapies",
  combination_partners: "Given with",
  planned_dose_mg: "Planned dose (mg)",
  planned_dose_per: "Dose period",
  prescriber_specialty: "Prescriber",
  institution: "Institution",
  severity: "Severity",
  risk_profile: "Risk profile",
  lab_values: "Lab values",
};

export const fieldLabel = k => FIELD_LABEL[k] || k;

export const show = v =>
  Array.isArray(v)
    ? v.map(x => (typeof x === "object" ? `${x.name} (${x.outcome || "outcome not stated"})` : x))
       .join(", ") || "explicitly none"
    : String(v);
