<script setup>
import { ref, reactive, onMounted, inject } from "vue";
import Result from "./Result.vue";
import Note from "./Note.vue";
import { check as postCase, previewLine } from "./api.js";
import { ASSISTANT_PROMPT } from "./prompt.js";

const health = inject("health");
const preparations = ref([]);
const busy = ref(false);
const result = ref(null);
const note = ref(null);
const copied = ref(false);
const json = ref("");

const form = reactive({
  trademark: "", age: null, line: null, mg: null, per: "", perN: null,
  dx: "", prior: "", partners: "", risk: "", severity: "", specialty: "",
  institution: "", labs: "",
});

const PER = [
  { text: "day(s)", value: "day" },
  { text: "week(s)", value: "week" },
  { text: "month(s)", value: "month" },
  { text: "administration(s)", value: "administration" },
];
const OUTCOMES = ["failed", "intolerant", "either", "no_progression"];
// Greedy on the analyte, so the split lands on the last number in the entry
// and "Vitamin B12 150 pmol/l" keeps its name intact.
const LAB = /^(.*\S)\s+(-?\d+(?:\.\d+)?)\s*(\S.*)?$/;

onMounted(async () => {
  await search("");
  handedOver();
});

async function copyPrompt() {
  await navigator.clipboard.writeText(ASSISTANT_PROMPT);
  copied.value = true;
  setTimeout(() => { copied.value = false; }, 1400);
}

/** The artifact holds 1288 preparations; the picker asks for the ones matching
 *  what has been typed rather than holding the list in memory. */
async function search(q) {
  const r = await fetch(`/preparations?limit=12&q=${encodeURIComponent(q || "")}`);
  preparations.value = (await r.json()).trademarks;
}

/** A case handed over from /demo, so "open this one in the checker" lands on a
 *  filled form with its answer already on screen rather than on an empty one. */
function handedOver() {
  if (!location.hash.startsWith("#case=")) return;
  let handed;
  try {
    handed = JSON.parse(decodeURIComponent(location.hash.slice(6)));
  } catch {
    return;
  }
  if (!handed || !handed.trademark) return;
  const c = handed.case || {};
  form.trademark = handed.trademark;
  if (c.age_years != null) form.age = c.age_years;
  if (c.line_of_therapy != null) form.line = c.line_of_therapy;
  if (c.planned_dose_mg != null) form.mg = c.planned_dose_mg;
  if (c.planned_dose_per) form.per = c.planned_dose_per;
  if (c.diagnosis) form.dx = c.diagnosis.join(", ");
  if (c.risk_profile) form.risk = c.risk_profile;
  if (c.severity) form.severity = c.severity;
  if (c.prescriber_specialty) form.specialty = c.prescriber_specialty;
  if (c.planned_dose_per_n != null) form.perN = c.planned_dose_per_n;
  if (c.institution) form.institution = c.institution;
  if (c.prior_therapies) form.prior = c.prior_therapies
    .map(t => [t.name,
               t.outcome && t.outcome !== "either" ? t.outcome : null,
               t.ended_months_ago != null ? t.ended_months_ago : null]
      .filter(x => x !== null).join(":"))
    .join(", ");
  if (c.lab_values) form.labs = Object.entries(c.lab_values)
    .map(([k, v]) => `${k} ${v}${c.lab_units?.[k] ? ` ${c.lab_units[k]}` : ""}`).join(", ");
  if (c.combination_partners)
    form.partners = c.combination_partners.length ? c.combination_partners.join(", ") : "-";
  run(handed.trademark, c);
}

const list = s => (s.trim() ? s.split(",").map(x => x.trim()).filter(Boolean) : null);

/** "Nivolumab:failed, Taxan" -> [{name, outcome}].
 *
 *  An outcome that is not one of the four is refused rather than dropped.
 *  Dropping it defaults the record to "either", which is how a clause that
 *  requires `failed` comes back satisfied on a case that never claimed it. */
// name, then optionally an outcome, then optionally how long ago it ended.
// The third part exists because a block can bound how *recent* a therapy was --
// "innerhalb der letzten 12 Monate" -- and without a date here that clause can
// only ever answer unknown, which is a dead end rather than a missing fact.
function priorTherapies(s) {
  return (list(s) || []).map(part => {
    const bits = part.split(":").map(x => x.trim());
    const name = bits[0];
    if (!name) throw new Error(`"${part}" names no therapy.`);
    const t = { name };
    for (const bit of bits.slice(1).filter(Boolean)) {
      if (/^\d+(\.\d+)?$/.test(bit)) t.ended_months_ago = Number(bit);
      else if (OUTCOMES.includes(bit.toLowerCase())) t.outcome = bit.toLowerCase();
      else throw new Error(
        `"${bit}" is neither an outcome nor a number of months. `
        + `Outcomes: ${OUTCOMES.join(", ")}.`);
    }
    return t;
  });
}

/** "Thrombozytenzahl 90 G/l, Kreatinin 120" -> values and units, keyed alike.
 *
 *  The unit is optional per entry because the two are separate fields in the
 *  schema: a clause naming a unit abstains until the request names a matching
 *  one, and a request with only numbers still has to parse. */
function labValues(s) {
  const values = {};
  const units = {};
  for (const part of list(s) || []) {
    const m = LAB.exec(part);
    if (!m)
      throw new Error(`"${part}" is not a lab value. Write it as "Thrombozytenzahl 90 G/l".`);
    values[m[1]] = Number(m[2]);
    if (m[3]) units[m[1]] = m[3].trim();
  }
  return { values, units };
}

/** Omit every field the form is silent on.
 *
 *  This is the whole contract with the evaluator: a missing field comes back as
 *  `unknown`, a fact the request still needs, while a guessed one produces a
 *  confident wrong answer. So empty inputs must not become zeros or empty
 *  lists. "-" is the one way to say "none", which is a claim and not a silence.
 */
function buildCase() {
  const c = {};
  if (form.age !== null && form.age !== "") c.age_years = Number(form.age);
  if (form.line !== null && form.line !== "") c.line_of_therapy = Number(form.line);
  if (form.mg !== null && form.mg !== "") c.planned_dose_mg = Number(form.mg);
  if (form.per) c.planned_dose_per = form.per;
  if (list(form.dx)) c.diagnosis = list(form.dx);
  if (form.risk.trim()) c.risk_profile = form.risk.trim();
  if (form.severity.trim()) c.severity = form.severity.trim();
  if (form.specialty.trim()) c.prescriber_specialty = form.specialty.trim();
  if (form.institution.trim()) c.institution = form.institution.trim();
  if (form.perN !== null && form.perN !== "") c.planned_dose_per_n = Number(form.perN);
  const prior = priorTherapies(form.prior);
  if (prior.length) c.prior_therapies = prior;
  const { values, units } = labValues(form.labs);
  if (Object.keys(values).length) c.lab_values = values;
  if (Object.keys(units).length) c.lab_units = units;
  if (form.partners.trim() === "-") c.combination_partners = [];
  else if (list(form.partners)) c.combination_partners = list(form.partners);
  return c;
}

async function run(trademark, patientCase, indicationCode) {
  busy.value = true; result.value = null; note.value = null;
  const answer = await postCase(trademark, patientCase, indicationCode);
  busy.value = false;
  result.value = answer.result || null;
  note.value = answer.note || null;
}

function submit() {
  // The JSON box overrides the form, including values the form has no input for.
  const raw = json.value.trim();
  if (raw) {
    let p;
    try {
      p = JSON.parse(raw);
    } catch (err) {
      note.value = { cls: "violated", label: "bad json", text: err.message };
      return;
    }
    const given = p.case || p;              // accept {trademark, case} or a bare case
    const tm = p.trademark || form.trademark;
    if (!tm) {
      note.value = { cls: "unknown", label: "no preparation",
        text: "Give a trademark in the JSON or in the field above." };
      return;
    }
    return run(tm, given);
  }
  if (!form.trademark) {
    note.value = { cls: "unknown", label: "no preparation",
      text: "Give a trademark in the JSON or in the field above." };
    return;
  }
  try {
    return run(form.trademark, buildCase());
  } catch (err) {
    note.value = { cls: "violated", label: "cannot read the case", text: err.message };
  }
}
</script>

<template>
  <header class="head indent">
    <h1 class="page-title">Check a prescription against its Limitatio</h1>
    <p class="big-sub">
      In Switzerland a <b>limitatio</b>, marked with an <b>L</b> in the Federal Office of
      Public Health's Spezialitätenliste, is a condition on when basic health insurance
      (OKP) covers a prescription. Does this prescription fall inside the one attached to
      its entry?
    </p>
  </header>

    <!-- How much of the list is loaded is a fact about the corpus, so it reads
         as one. Given the amber panel of the caveat below it, two warnings
         opened the page and the one that matters lost its weight. -->
    <p v-if="health" class="preview-line indent">{{ previewLine(health) }}</p>

  <VaAlert color="warning" outline role="note" class="mb banner caveat panel">
    <b>Synthetic cases only.</b> Do not enter data about a real patient. This is a public
    demonstration, not a clinical tool, and it is neither medical nor legal advice.
  </VaAlert>

  <!-- Two ways of filling the form, offered without a card of their own: a
       bordered panel holding two closed disclosures read as a step of the
       process, and it is an alternative to one. -->
  <div class="helpers indent">
    <details>
      <summary>Prompt for an assistant</summary>
      <p class="hint">
        Paste this into any assistant, then your patient summary after it. It returns
        JSON you can paste below.
      </p>
      <pre class="prompt">{{ ASSISTANT_PROMPT }}</pre>
      <VaButton preset="secondary" size="small" @click="copyPrompt">
        {{ copied ? "Copied" : "Copy prompt" }}
      </VaButton>
    </details>

    <details>
      <summary>Paste JSON instead of filling the form</summary>
      <p class="hint">
        Anything here overrides the fields below, including values the form has no
        input for.
      </p>
      <label>
        <span class="sr-only">Case JSON, overriding the form below</span>
        <VaTextarea
          v-model="json" :min-rows="8" class="jsonbox" spellcheck="false"
          placeholder='{"trademark": "Cabometyx", "case": {"age_years": 61}}' />
      </label>
    </details>
  </div>

  <!-- Both section headings sit above their content on the same rule. Inside
       a card title, this one was a different kind of heading from the one
       below it for no reason a reader could see. -->
  <h2 class="step sec first">
    <span class="sec-num">01</span>
    <span>The case</span>
  </h2>

  <VaCard class="mb">
    <VaCardContent>
      <form class="grid" @submit.prevent="submit">
        <VaSelect
          v-model="form.trademark" label="Preparation" searchable
          :options="preparations" @update:search="search" placeholder="Cabometyx" />
        <VaInput
          v-model="form.age" type="number" label="Age (years)" placeholder="61"
          input-aria-label="Age (years)" />
        <VaInput
          v-model="form.line" type="number" label="Line of therapy" placeholder="2"
          input-aria-label="Line of therapy" />
        <VaInput
          v-model="form.dx" label="Diagnosis" placeholder="comma separated"
          input-aria-label="Diagnosis" />
        <VaInput
          v-model="form.prior" label="Prior therapies"
          placeholder="Nivolumab:failed:14, Taxan" input-aria-label="Prior therapies"
          messages="name, then the outcome, then how many months ago it ended" />
        <VaInput
          v-model="form.partners" label="Combination partners"
          placeholder="Nivolumab, or - for none" input-aria-label="Combination partners" />
        <!-- One fact, set as the sentence it is: "240 mg every 2 weeks". Three
             labelled inputs read as three more fields however tight the gap,
             so the labels become the words between the boxes. -->
        <div class="dose">
          <span class="dose-label">Planned dose</span>
          <div class="dose-row">
            <VaInput
              v-model="form.mg" type="number" placeholder="240"
              label="Planned dose in mg" input-aria-label="Planned dose in mg" />
            <span class="dose-word">mg every</span>
            <VaInput
              v-model="form.perN" type="number" placeholder="2"
              label="Dose interval" input-aria-label="Dose interval, in dose periods" />
            <VaSelect
              v-model="form.per" :options="PER" clearable placeholder="period"
              text-by="text" value-by="value" label="Dose period" />
          </div>
        </div>
        <VaInput
          v-model="form.risk" label="Risk profile" placeholder="intermediär"
          input-aria-label="Risk profile" />
        <VaInput
          v-model="form.severity" label="Severity" placeholder="NYHA II"
          input-aria-label="Severity" />
        <VaInput
          v-model="form.specialty" label="Prescriber specialty" placeholder="Onkologie"
          input-aria-label="Prescriber specialty" />
        <VaInput
          v-model="form.institution" label="Institution"
          placeholder="Universitätsspital" input-aria-label="Institution" />
        <VaInput
          v-model="form.labs" class="labs" label="Lab values"
          placeholder="Thrombozytenzahl 90 G/l, Kreatinin 120 umol/l"
          input-aria-label="Lab values" />
      </form>
      <p class="hint">
        Leave a field empty when the record does not state it. A blank comes back as a
        fact the request still needs; a guess produces a confident wrong answer. A prior
        therapy may carry its outcome after a colon: failed, intolerant, either or
        no_progression.
      </p>
      <VaButton :disabled="busy" @click="submit">Check coverage</VaButton>
    </VaCardContent>
  </VaCard>

  <h2 class="step sec">
    <span class="sec-num">02</span>
    <span>Assessment</span>
  </h2>
  <!-- Polite, not assertive: a coverage answer is a status, not an emergency.
       Nothing else on the page announces one now. -->
  <div role="status" aria-live="polite">
    <VaCard v-if="busy" class="mb">
      <VaCardContent>
        <div class="lbl">Checking</div>
        <VaProgressBar indeterminate />
      </VaCardContent>
    </VaCard>
    <Note v-if="note" :note="note" />
    <Result v-if="result" :result="result" />
    <p v-if="!busy && !note && !result" class="idle">
      Nothing checked yet. Fill the case above and the verdict, the clause it turns on and
      the facts still missing appear here.
    </p>
  </div>
</template>

<style scoped>
.head { margin-bottom: var(--s5); }
/* The opening of the page is one narrow column: title, standfirst and the two
   things a reader has to know before typing. The cards below are the wide
   element, which is what makes the width look chosen rather than available. */
.caveat { max-width: var(--measure); }
/* A fact about the corpus, set as a line of the standfirst it follows. Top and
   bottom only: the left and right come from `.indent`, which puts this on the
   same column as the rest of the page, and a margin shorthand here outranks it
   and zeroed them. */
.preview-line {
  color: var(--ink-3); font-size: var(--t-sm); line-height: 1.55;
  max-width: var(--measure);
  margin-top: calc(-1 * var(--s3)); margin-bottom: var(--s5);
}
/* The two ways in, side by side when there is room. A closed disclosure is a
   line of text, so stacking them wasted the width the form beside them uses. */
.helpers {
  display: grid; gap: var(--s3) var(--s5);
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
  align-items: start;
  margin-bottom: var(--s5);
}
.helpers > details { min-width: 0; }
.helpers :deep(.va-button) { margin-top: var(--s3); }
.preview {
  border-left: 3px solid var(--va-warning);
  padding: var(--s3) var(--s4); margin: 0 0 var(--s5);
  background: color-mix(in srgb, var(--va-warning) 8%, var(--tint-bg));
  font-size: var(--t-sm); line-height: 1.55; color: var(--ink-2);
  max-width: var(--measure);
}
/* Four columns at full width, and the rhythm of the rows is the spacing scale
   rather than one flat gap: fields group tighter across than down. */
.grid {
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--s5) var(--s4);
  /* Each field keeps its own height. Stretched, every box in a row grew to
     match the tallest -- "Prior therapies" carries a line of help under it --
     so one input per row rendered a third deeper than the rest and read as a
     different kind of control. */
  align-items: start;
}
.dose { grid-column: span 2; min-width: 0; }
.dose-label {
  display: block; font-size: var(--t-sm); font-weight: 500; color: var(--ink-2);
  line-height: 1.2; margin-bottom: 3px;
}
.dose-row {
  display: grid; align-items: center; gap: var(--s2);
  grid-template-columns: minmax(0, 1fr) auto minmax(0, .55fr) minmax(0, 1.05fr);
}
.dose-word { font-size: var(--t-sm); color: var(--ink-2); white-space: nowrap; }
/* The words between the boxes are the visible label; each field keeps its own
   real <label for> for a screen reader, taken out of the flow rather than
   removed, since an aria-label on Vuestic's wrapper div names nothing. */
.dose-row :deep(.va-input-label) {
  position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0;
  overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;
}
/* Vuestic gives every form element a min-width of its own, which the three
   inside this one cell add up past the columns they are allowed. */
.dose-row > *, .labs { min-width: 0 !important; }
.labs { grid-column: 1 / -1; }
@media (max-width: 880px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) {
  .grid { grid-template-columns: minmax(0, 1fr); }
  .dose { grid-column: auto; }
}
/* Below 375 the sentence breaks after "every" rather than cutting a unit in
   half: an auto track here let the words take the whole row and collapsed both
   number boxes to nothing. */
@media (max-width: 375px) {
  .dose-row { grid-template-columns: minmax(4rem, 1fr) minmax(0, 1.2fr); }
  .dose-row > :nth-child(3) { grid-column: 1; }
  .dose-row > :nth-child(4) { grid-column: 2; }
  .dose-word { text-align: left; }
}
.hint {
  color: var(--ink-3); font-size: var(--t-sm); line-height: 1.55;
  margin: var(--s4) 0; max-width: var(--measure);
}
.prompt {
  white-space: pre-wrap; font-size: var(--t-sm); line-height: 1.55;
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, monospace;
  max-height: 20rem; overflow: auto; color: var(--ink-2);
  background: var(--surface-2); border: 1px solid var(--rule);
  padding: var(--s4); border-radius: 3px; margin: 0 0 var(--s4);
}
.jsonbox { width: 100%; }
.idle {
  color: var(--ink-3); font-size: var(--t-sm); line-height: 1.6;
  margin: 0; max-width: var(--measure);
}
.sec {
  display: flex; align-items: baseline; gap: var(--s3);
  font-size: var(--t-lg); font-weight: 600; letter-spacing: -.01em;
  /* 1px of card border plus 24px of card padding, so this number lands on the
     same x as the two inside the cards above it, and the rule it sits on runs
     the width of their content. */
  margin: var(--s5) calc(var(--s5) + 1px) var(--s4);
  padding-bottom: var(--s3); border-bottom: 1px solid var(--rule);
}
.sec.first { margin-top: 0; }
.idle { margin-left: calc(var(--s5) + 1px); }
</style>
