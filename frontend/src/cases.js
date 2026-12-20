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
    age: 47,
    // The letter is dated, as every referral is. Within the snapshot the page
    // serves, so the record and the list it is checked against are contemporaries.
    date: "4 December 2026",
    trademark: "Opdivo",
    // The indication, not just the drug. Without it `/check` answers every
    // block of the preparation, so this patient came back as an `unknown` on
    // 20461.18 beside a `violated` on 22095.11 -- a dose clause about a
    // different regimen -- and the one the summary is about was buried.
    indication_code: "20461.18",
    headline: "First-line renal cell carcinoma, nivolumab with cabozantinib",
    patient: [
      ["Presentation", "47-year-old man, referred from urology after a right radical "
        + "nephrectomy six weeks ago for a clear-cell renal cell carcinoma."],
      ["Staging", "Three pulmonary metastases on restaging CT, no bone or CNS disease. "
        + "Treatment-naive for systemic therapy."],
      ["Performance", "ECOG 1, normal renal and hepatic function, blood pressure "
        + "controlled on a single agent."],
      ["Plan", "Nivolumab plus cabozantinib, first line, starting in two weeks at the "
        + "day clinic."],
    ],
    case: {
      age_years: 47,
      diagnosis: ["fortgeschrittenes Nierenzellkarzinom"],
      line_of_therapy: 1,
      combination_partners: ["Cabozantinib"],
    },
  },
  {
    id: "pemetrexed",
    name: "Patient B",
    age: 44,
    date: "27 November 2026",
    trademark: "Pemetrexed Accord liquid",
    headline: "Non-squamous NSCLC after osimertinib, with amivantamab and carboplatin",
    patient: [
      ["Presentation", "44-year-old woman, never-smoker, with a non-squamous "
        + "non-small-cell lung carcinoma carrying an EGFR exon 19 deletion."],
      ["Prior therapy", "Osimertinib first line for nineteen months, stopped on "
        + "radiological progression in the liver and a new pleural effusion."],
      ["Performance", "ECOG 1. Creatinine clearance 78 ml/min, liver enzymes within "
        + "twice the upper limit."],
      ["Plan", "Pemetrexed with amivantamab and carboplatin, second line, starting "
        + "next week."],
    ],
    case: {
      age_years: 44,
      diagnosis: ["nicht-plattenepitheliales NSCLC"],
      line_of_therapy: 2,
      prior_therapies: [{ name: "Osimertinib", outcome: "failed" }],
      combination_partners: ["Rybrevant", "Carboplatin"],
    },
  },
  {
    id: "darzalex",
    name: "Patient C",
    age: 50,
    date: "9 December 2026",
    trademark: "Darzalex",
    indication_code: "20589.03",
    headline: "Myeloma on VMP, but not previously untreated",
    patient: [
      ["Presentation", "50-year-old man with an IgG-kappa multiple myeloma, not a "
        + "candidate for autologous transplantation."],
      ["Prior therapy", "Lenalidomide with dexamethasone for eleven months, stopped "
        + "for progression on marrow biopsy."],
      ["Plan", "Daratumumab added to bortezomib, melphalan and prednisone."],
    ],
    case: {
      age_years: 50,
      diagnosis: ["multiples Myelom"],
      line_of_therapy: 2,
      prior_therapies: [{ name: "Lenalidomid", outcome: "failed" }],
      combination_partners: ["Bortezomib", "Melphalan", "Prednison"],
    },
  }
];

