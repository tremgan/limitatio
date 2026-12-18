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
    id: "pemetrexed",
    name: "Patient B",
    age: 61,
    trademark: "Pemetrexed Accord liquid",
    headline: "Non-squamous NSCLC after osimertinib, with amivantamab and carboplatin",
    patient: [
      ["Presentation", "61-year-old woman, never-smoker, with a non-squamous "
        + "non-small-cell lung carcinoma carrying an EGFR exon 19 deletion."],
      ["Prior therapy", "Osimertinib first line for nineteen months, stopped on "
        + "radiological progression in the liver and a new pleural effusion."],
      ["Performance", "ECOG 1. Creatinine clearance 78 ml/min, liver enzymes within "
        + "twice the upper limit."],
      ["Plan", "Pemetrexed with amivantamab and carboplatin, second line, starting "
        + "next week."],
      ["The answer", "Every clause this block states is answered by the letter: the "
        + "histology, the adult age, both combination partners, and a single previous "
        + "line that progressed. Nothing is outstanding, so the verdict is the only "
        + "one a drafting aid should ever give without qualification."],
    ],
    case: {
      age_years: 61,
      diagnosis: ["nicht-plattenepitheliales NSCLC"],
      line_of_therapy: 2,
      prior_therapies: [{ name: "Osimertinib", outcome: "failed" }],
      combination_partners: ["Rybrevant", "Carboplatin"],
    },
  },
  {
    id: "darzalex",
    name: "Patient C",
    age: 73,
    trademark: "Darzalex",
    indication_code: "20589.03",
    headline: "Myeloma on VMP, but not previously untreated",
    patient: [
      ["Presentation", "73-year-old man with an IgG-kappa multiple myeloma, not a "
        + "candidate for autologous transplantation."],
      ["Prior therapy", "Lenalidomide with dexamethasone for eleven months, stopped "
        + "for progression on marrow biopsy."],
      ["Plan", "Daratumumab added to bortezomib, melphalan and prednisone."],
      ["The problem", "This block covers daratumumab with that triplet \"f\u00fcr die "
        + "Behandlung von bisher unbehandelten Patienten\" -- previously untreated. "
        + "The letter records a previous line, so the clause is contradicted rather "
        + "than unanswered. That is the one verdict no amount of further paperwork "
        + "changes, and the reason the block to read is this one and not the drug."],
    ],
    case: {
      age_years: 73,
      diagnosis: ["multiples Myelom"],
      line_of_therapy: 2,
      prior_therapies: [{ name: "Lenalidomid", outcome: "failed" }],
      combination_partners: ["Bortezomib", "Melphalan", "Prednison"],
    },
  }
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
