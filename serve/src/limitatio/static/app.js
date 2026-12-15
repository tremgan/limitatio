// The form over /check and a renderer for the three-valued answer. No
// framework and no build step: the whole client is this file.
const $ = i => document.getElementById(i);
const list = v => v.trim() ? v.split(",").map(s => s.trim()).filter(Boolean) : null;
// Spans are verbatim German copied out of the federal text, so they reach the
// page as data, never as markup.
const esc = s => String(s ?? "").replace(/[&<>"]/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

fetch("/healthz").then(r => r.json())
  .then(d => { $("art").textContent = d.artifact + " · " + d.blocks + " blocks"; });

$("tm").addEventListener("input", async e => {
  const q = e.target.value.trim();
  if (q.length < 2) return;
  const d = await (await fetch("/preparations?limit=12&q=" + encodeURIComponent(q))).json();
  $("tms").replaceChildren(...d.trademarks.map(t => new Option(t, t)));
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("prompt").textContent);
  $("copy").textContent = "Copied";
  setTimeout(() => { $("copy").textContent = "Copy prompt"; }, 1400);
});

// Three cases written from the German, not from a predicate, and kept in step
// with eval/cases/. One per verdict against the shipped artifact, because a
// demo that only ever shows `satisfied` hides the two answers that matter: the
// clause that fails, and the fact the request has not stated.
const EXAMPLES = [
  {
    why: "First-line follicular NHL with rituximab.",
    trademark: "Bendamustin Accord",
    case: {
      diagnosis: ["follikuläres Non-Hodgkin-Lymphom"],
      line_of_therapy: 1,
      combination_partners: ["Rituximab"],
      prior_therapies: [{ name: "Rituximab", outcome: "failed" }],
    },
  },
  {
    why: "The walkthrough case. Approved drug, approved disease, correct dose, "
       + "and no entitlement under either Cabometyx block.",
    trademark: "Cabometyx",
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
    why: "A dose and nothing else. Every Libtayo block comes back unknown, listing the "
       + "facts the request has not stated \u2014 the age and the line of therapy \u2014 rather "
       + "than guessing a verdict.",
    trademark: "Libtayo",
    case: { planned_dose_mg: 500, planned_dose_per: "administration" },
  },
];

const FIELDS = {
  age_years: "age", line_of_therapy: "line", planned_dose_mg: "mg",
  planned_dose_per: "per", risk_profile: "risk", severity: "sev",
  prescriber_specialty: "spec",
};

let nextExample = 0;

$("example").addEventListener("click", () => {
  const ex = EXAMPLES[nextExample++ % EXAMPLES.length];
  // The JSON box overrides the form, so an example has to clear it or it would
  // fill fields the request then ignores.
  $("json").value = "";
  for (const id of ["age", "line", "partners", "prior", "dx", "mg", "risk", "sev", "spec"]) {
    $(id).value = "";
  }
  $("per").value = "";
  $("tm").value = ex.trademark;
  for (const [key, id] of Object.entries(FIELDS)) {
    if (ex.case[key] !== undefined) $(id).value = ex.case[key];
  }
  // "-" is the form's sentinel for an explicitly empty list, which is a
  // violation of a combination clause rather than a gap.
  if (ex.case.combination_partners) {
    $("partners").value = ex.case.combination_partners.length
      ? ex.case.combination_partners.join(", ") : "-";
  }
  if (ex.case.prior_therapies) {
    $("prior").value = ex.case.prior_therapies.map(p => p.name).join(", ");
  }
  if (ex.case.diagnosis) $("dx").value = ex.case.diagnosis.join(", ");
  note("unknown", ex.trademark, ex.why);
});

// The clause shown inside the block it came from, with the spans marked.
//
// Every span is a literal substring of the block text -- `spans.verify` rejects
// a compile where it is not -- so locating it needs no search heuristics and a
// miss here means the artifact is lying. Spans that overlap keep the first
// claim, since a violated clause inside a missing one is still the violation
// the reader needs to see.
function marked(text, violated, missing) {
  const hits = [];
  for (const [spans, cls] of [[violated, "v"], [missing, "m"]]) {
    for (const s of spans) {
      const at = text.indexOf(s);
      if (at >= 0) hits.push({ at, end: at + s.length, cls });
    }
  }
  hits.sort((a, b) => a.at - b.at || b.end - a.end);
  let out = "", cursor = 0;
  for (const h of hits) {
    if (h.at < cursor) continue;                     // overlapping, already marked
    out += esc(text.slice(cursor, h.at));
    out += `<mark class="${h.cls}">${esc(text.slice(h.at, h.end))}</mark>`;
    cursor = h.end;
  }
  return out + esc(text.slice(cursor));
}

// Same shape as a verdict block, because a refusal to answer is an answer.
const note = (cls, label, text) => {
  $("out").innerHTML = `<div class="block"><div class="head">` +
    `<span class="verdict ${cls}">${esc(label)}</span></div>` +
    `<p>${esc(text)}</p></div>`;
};

$("f").addEventListener("submit", async e => {
  e.preventDefault();
  let tm = $("tm").value;
  const c = {};
  const raw = $("json").value.trim();
  if (raw) {
    let p;
    try { p = JSON.parse(raw); } catch (err) { return note("violated", "bad json", err.message); }
    const given = p.case || p;             // accept {trademark,case} or a bare case
    if (p.trademark) tm = p.trademark;
    if (!tm) return note("unknown", "no preparation",
      "Give a trademark in the JSON or in the field above.");
    return send(tm, given);
  }
  if ($("age").value) c.age_years = +$("age").value;
  if ($("line").value) c.line_of_therapy = +$("line").value;
  if ($("partners").value.trim() === "-") c.combination_partners = [];
  else if (list($("partners").value)) c.combination_partners = list($("partners").value);
  if (list($("prior").value)) c.prior_therapies = list($("prior").value).map(n => ({ name: n }));
  if (list($("dx").value)) c.diagnosis = list($("dx").value);
  if ($("mg").value) c.planned_dose_mg = +$("mg").value;
  if ($("per").value) c.planned_dose_per = $("per").value;
  if ($("risk").value.trim()) c.risk_profile = $("risk").value.trim();
  if ($("sev").value.trim()) c.severity = $("sev").value.trim();
  if ($("spec").value.trim()) c.prescriber_specialty = $("spec").value.trim();
  return send(tm, c);
});

async function send(tm, c) {
  $("out").innerHTML = '<div class="block">checking…</div>';
  const r = await fetch("/check", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ trademark: tm, case: c }),
  });
  if (!r.ok) {
    const e = await r.json();
    return note("unknown", "not found",
      typeof e.detail === "string" ? e.detail : JSON.stringify(e.detail));
  }
  const d = await r.json();
  const source = `<p class="hint"><a href="${esc(d.source)}" target="_blank" rel="noopener">`
    + `${esc(d.trademark)} on the Spezialitätenliste</a> — the published entry these`
    + ` conditions were compiled from.</p>`;
  $("out").innerHTML = (d.blocks.map(b => `<div class="block ${b.verdict}-top">
     <div class="head"><span class="verdict ${b.verdict}">${esc(b.verdict)}</span>
     <span class="meta">${esc(b.indication_code || "")} &nbsp;valid from ${esc(b.valid_from || "—")}</span></div>
     ${b.violated.length ? '<div class="lbl">Contradicted by the request</div>' + b.violated.map(s => `<div class="span v">${esc(s)}</div>`).join("") : ""}
     ${b.missing.length ? '<div class="lbl">Not stated in the request</div>' + b.missing.map(s => `<div class="span m">${esc(s)}</div>`).join("") : ""}
     ${b.requires_cost_approval ? '<div class="lbl">Requires prior cost approval (Kostengutsprache)</div>' : ""}
     <div class="lbl">The block, with each clause marked</div>
     <p class="prose">${marked(b.text || "", b.violated, b.missing)}</p>
   </div>`).join("") ||
    '<div class="block">No block of this preparation carries a compiled condition.</div>') + source;
}
