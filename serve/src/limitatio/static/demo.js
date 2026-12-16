// Three worked examples: the clinical summary a service would send, the facts
// that summary actually carries, and the answer the compiled Limitatio gives.
//
// The patients are written around the cases in eval/cases/, one per verdict,
// because a demo that only ever shows `satisfied` hides the two answers that
// matter: the clause that fails, and the fact the request has not stated. The
// summaries are prose on purpose -- what a physician has is a letter, and the
// gap between that letter and the fields below it is the work this tool does.

const CASES = [
  {
    id: "kisplyx",
    name: "Marc Beyeler",
    age: 64,
    trademark: "Kisplyx",
    headline: "First-line renal cell carcinoma, lenvatinib with pembrolizumab",
    patient: [
      ["Presentation", "64-year-old man, referred from urology after a right radical "
        + "nephrectomy six weeks ago for a clear-cell renal cell carcinoma."],
      ["Staging", "Three pulmonary metastases on restaging CT, no bone or CNS disease. "
        + "Treatment-naive for systemic therapy."],
      ["Performance", "ECOG 1, normal renal and hepatic function, blood pressure "
        + "controlled on a single agent."],
      ["Plan", "Lenvatinib plus pembrolizumab, first line, starting in two weeks at "
        + "the day clinic."],
      ["Not in the letter", "The referral records the histology and the metastatic "
        + "sites but never states the IMDC risk category."],
    ],
    case: {
      age_years: 64,
      diagnosis: ["fortgeschrittenes Nierenzellkarzinom"],
      line_of_therapy: 1,
      combination_partners: ["Pembrolizumab"],
    },
  },
  {
    id: "cabometyx",
    name: "Claudia Hofer",
    age: 61,
    trademark: "Cabometyx",
    headline: "Second-line renal cell carcinoma after ipilimumab and nivolumab",
    patient: [
      ["Presentation", "61-year-old woman with metastatic clear-cell renal cell "
        + "carcinoma, pulmonary and nodal disease."],
      ["Prior therapy", "First-line ipilimumab plus nivolumab for nine months, "
        + "radiological progression at the last restaging, treatment stopped."],
      ["Performance", "ECOG 1, no significant comorbidity, no contraindication to a "
        + "tyrosine kinase inhibitor."],
      ["Plan", "Cabozantinib 60 mg once daily as monotherapy, second line, prescribed "
        + "by the medical oncology service."],
      ["In the letter", "Age, histology, the two prior agents and their outcome, the "
        + "planned dose and the prescribing specialty are all documented."],
    ],
    case: {
      age_years: 61,
      diagnosis: ["fortgeschrittenes Nierenzellkarzinom", "metastasiert"],
      line_of_therapy: 2,
      prior_therapies: [{ name: "Ipilimumab", outcome: "failed" },
                        { name: "Nivolumab", outcome: "failed" }],
      combination_partners: [],
      planned_dose_mg: 60,
      planned_dose_per: "day",
      prescriber_specialty: "Medizinische Onkologie",
    },
  },
  {
    id: "tyruko",
    name: "Lea Zimmermann",
    age: 35,
    trademark: "Tyruko",
    headline: "Highly active relapsing-remitting multiple sclerosis",
    patient: [
      ["Presentation", "35-year-old woman, diagnosed with relapsing-remitting multiple "
        + "sclerosis four years ago."],
      ["Course", "Two disabling relapses in the past year and new gadolinium-enhancing "
        + "lesions on MRI despite a first-line disease-modifying therapy."],
      ["Risk", "JC virus antibody negative, so the PML risk the text asks about was "
        + "assessed and documented."],
      ["Plan", "Natalizumab biosimilar as monotherapy, infusions at the day clinic."],
      ["Not in the letter", "The request does not say who will prescribe and follow her, "
        + "and the block asks for a neurologist with timely access to MRI."],
    ],
    case: {
      age_years: 35,
      diagnosis: ["hochaktive schubförmig remittierend verlaufende Multiple Sklerose"],
      prior_therapies: [{ name: "krankheitsmodifizierende Therapie", outcome: "failed" }],
    },
  },
  {
    id: "bendamustin",
    name: "Rita Stucki",
    age: 67,
    trademark: "Bendamustin Accord",
    headline: "First-line follicular lymphoma, bendamustine with rituximab",
    patient: [
      ["Presentation", "67-year-old woman with a follicular lymphoma, grade 2, stage "
        + "III by the diagnostic excision of a cervical node."],
      ["Symptoms", "Night sweats and 6 kg of weight loss over four months, bulky "
        + "retroperitoneal nodes, so a watch-and-wait approach was abandoned."],
      ["Prior therapy", "None. This is the first systemic treatment."],
      ["Plan", "Bendamustine with rituximab, six cycles, first line."],
      ["In the letter", "Histology, stage, the first-line setting and the combination "
        + "partner are all documented."],
    ],
    case: {
      diagnosis: ["follikuläres Non-Hodgkin-Lymphom"],
      line_of_therapy: 1,
      combination_partners: ["Rituximab"],
      prior_therapies: [{ name: "Rituximab", outcome: "failed" }],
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
  combination_partners: "Given in combination with",
  planned_dose_mg: "Planned dose (mg)",
  planned_dose_per: "Dose period",
  prescriber_specialty: "Prescriber",
  institution: "Institution",
  severity: "Severity",
  risk_profile: "Risk profile",
  lab_values: "Lab values",
};

const show = v =>
  Array.isArray(v)
    ? v.map(x => (typeof x === "object" ? `${x.name} (${x.outcome || "outcome not stated"})` : x))
       .join(", ") || "explicitly none"
    : String(v);

fetch("/healthz").then(r => r.json()).then(showArtifact).catch(() => {});

let open = 0;

function drawTabs() {
  $("patients").innerHTML = CASES.map((c, i) =>
    `<button type="button" class="folder-tab" role="tab" data-i="${i}"
      aria-selected="${i === open}">${esc(c.name)}<small>${esc(c.age)} · ${esc(c.trademark)}
      </small></button>`).join("");
}

$("patients").addEventListener("click", e => {
  const tab = e.target.closest(".folder-tab");
  if (!tab) return;
  open = +tab.dataset.i;
  drawTabs();
  render();
});

function render() {
  const c = CASES[open];
  $("card").innerHTML = `
  <div class="block flat">
    <div class="head">
      <span class="verdict">${esc(c.name)}, ${esc(c.age)}</span>
      <span class="meta">${esc(c.trademark)} · ${esc(c.headline)}</span>
    </div>
    <div class="lbl">The letter</div>
    <dl class="kv">${c.patient.map(([k, v]) =>
      `<dt${k.startsWith("Not in") ? ' class="absent"' : ""}>${esc(k)}</dt>`
      + `<dd>${esc(v)}</dd>`).join("")}</dl>
    <div class="lbl">What the request carries</div>
    <dl class="kv">${Object.entries(c.case).map(([k, v]) =>
      `<dt>${esc(FIELD_LABEL[k] || k)}</dt><dd>${esc(show(v))}</dd>`).join("")}</dl>
    <div class="field submit">
      <button class="btn" type="button" id="run">Evaluate case</button>
    </div>
    <div id="out"></div>
    <p class="hint"><a href="/#case=${encodeURIComponent(JSON.stringify(
       { trademark: c.trademark, case: c.case }))}">Open this case in the checker</a>
       to change it in the form.</p>
  </div>`;
  // Not answered on arrival. The evaluation is the thing being demonstrated,
  // and running it before anyone looks means the bar fills off screen and the
  // result is simply there, which reads as a screenshot rather than a check.
  $("run").addEventListener("click",
    () => check($("out"), c.trademark, c.case, "d"), { once: true });
}

bindTabs($("card"));
drawTabs();
render();
