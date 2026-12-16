// Rendering an answer from /check. Shared by the form on / and the walkthrough
// on /demo, so the two cannot drift into showing the same verdict differently.
// No framework and no build step: a plain script, loaded first.

const $ = i => document.getElementById(i);

// Spans are verbatim German copied out of the federal text, so they reach the
// page as data, never as markup.
const esc = s => String(s ?? "").replace(/[&<>"]/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const kindLabel = k => k.replace(/_/g, " ");

// What each kind means, in a sentence, because the name alone does not say
// what the evaluator did with it.
const KIND_MEANS = {
  diagnosis: "the disease the block is limited to",
  age: "an age bound on the patient",
  severity: "a stated grade on a published scale",
  prior_therapy: "what has to have been given before, and how much of it",
  combination_partner: "a drug this one has to be given with",
  prescriber_specialty: "who may prescribe it, and where",
  risk_profile: "a risk category the patient has to fall in",
  dose_ceiling: "a cap on the dose that is reimbursed",
  lab_value: "a measured threshold",
};

const VERDICT_MEANS = {
  satisfied: "The request meets this.",
  violated: "The request contradicts this.",
  unknown: "The request does not say. This is a fact the paperwork still needs.",
};

// Decoded values in the reader's words: `min_years 18` is the thing a span
// cannot show, since "Erwachsenen" and "ab 18 Jahren" are one claim.
const FIELD_WORDS = {
  any_of: v => `any of: ${[].concat(v).join(", ")}`,
  partner: v => `given with ${v}`,
  level: v => `grade ${v}`,
  outcome: v => (v === "either" ? "any outcome" : `which must have ${v}`),
  mg: v => `${v} mg`,
  per: v => `per ${v}`,
  per_n: v => (v === 1 ? "" : `every ${v}`),
  analyte: v => `${v}`,
  op: v => `${v}`,
  value: v => `${v}`,
  unit: v => `${v}`,
  institution: v => `at a ${v}`,
};

// A bound is one claim with two ends, so "min_count 0, max_count 0" has to
// read as "no previous treatment" and not say it twice.
function range(lo, hi, one, many) {
  if (lo === undefined && hi === undefined) return "";
  const unit = n => (n === 1 ? many.replace(/s$/, "") : many);
  if (lo === hi) return lo === 0 ? one : `exactly ${lo} ${unit(lo)}`;
  if (hi === undefined) return lo === 0 ? "" : `at least ${lo} ${unit(lo)}`;
  if (lo === undefined) return hi === 0 ? one : `at most ${hi} ${unit(hi)}`;
  return `between ${lo} and ${hi} ${many}`;
}

function explain(c) {
  const f = { ...(c.fields || {}) };
  const parts = [];
  const counts = range(f.min_count, f.max_count, "no previous treatment", "previous treatments");
  const years = range(f.min_years, f.max_years, "any age", "years old");
  delete f.min_count; delete f.max_count; delete f.min_years; delete f.max_years;
  if (f.outcome === "either") delete f.outcome;   // "any outcome" is no claim
  if (counts) parts.push(counts);
  if (years) parts.push(years.includes("old") ? years : `${years} years old`);
  parts.push(...Object.entries(f)
    .map(([k, v]) => (FIELD_WORDS[k] ? FIELD_WORDS[k](v) : `${k} ${v}`)).filter(Boolean));
  const decoded = parts.join(", ");
  return [
    `${kindLabel(c.kind).toUpperCase()}: ${KIND_MEANS[c.kind] || ""}`,
    c.negated ? "The text forbids this." : "",
    decoded ? `Compiled to: ${decoded}` : "",
    VERDICT_MEANS[c.verdict],
  ].filter(Boolean).join("\n");
}

// The clause shown inside the block it came from, with the spans marked.
//
// Every span is a literal substring of the block text -- `spans.verify` rejects
// a compile where it is not -- so locating it needs no search heuristics and a
// miss here means the artifact is lying. Spans that overlap keep the first
// claim, since a violated clause inside a missing one is still the violation
// the reader needs to see.
function marked(text, conditions) {
  const hits = [];
  for (const c of conditions) {
    const at = text.indexOf(c.span);
    if (at >= 0) hits.push({ at, end: at + c.span.length, kind: c.kind, verdict: c.verdict, cond: c });
  }
  hits.sort((a, b) => a.at - b.at || b.end - a.end);
  let out = "", cursor = 0;
  for (const h of hits) {
    if (h.at < cursor) continue;                     // overlapping, already marked
    out += esc(text.slice(cursor, h.at));
    out += `<mark class="k-${esc(h.kind)} is-${esc(h.verdict)}" tabindex="0"`
         + ` data-tip="${esc(explain(h.cond))}">${esc(text.slice(h.at, h.end))}</mark>`;
    cursor = h.end;
  }
  return out + esc(text.slice(cursor));
}

// Tabs, because the compiled conditions are the thing worth looking at and they
// were buried under the verdict: a reader asks what the text was taken to say
// before they take the answer seriously.
function tabs(id, panes) {
  const buttons = panes.map((p, i) =>
    `<button type="button" class="tab" role="tab" data-pane="${id}-${i}"` +
    ` aria-selected="${i === 0}">${esc(p.label)}</button>`).join("");
  const bodies = panes.map((p, i) =>
    `<div class="pane" id="${id}-${i}"${i ? " hidden" : ""}>${p.html}</div>`).join("");
  return `<div class="tabs" role="tablist">${buttons}</div>${bodies}`;
}

// One listener per container, since the result is replaced wholesale.
function bindTabs(container) {
  container.addEventListener("click", e => {
    const tab = e.target.closest(".tab");
    if (!tab) return;
    const group = tab.closest(".block");
    for (const t of group.querySelectorAll(".tab")) {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      group.querySelector("#" + t.dataset.pane).hidden = !on;
    }
  });
}

// Same shape as a verdict block, because a refusal to answer is an answer.
const noteHtml = (cls, label, text) =>
  `<div class="block"><div class="head">` +
  `<span class="verdict ${cls}">${esc(label)}</span></div><p>${esc(text)}</p></div>`;

function blocksHtml(d, prefix) {
  const source = `<p class="hint"><a href="${esc(d.source)}" target="_blank" rel="noopener">`
    + `${esc(d.trademark)} on the Spezialitätenliste</a>, the published entry these`
    + ` conditions were compiled from.</p>`;
  return (d.blocks.map((b, n) => {
    const kinds = [...new Set(b.conditions.map(c => c.kind))];
    const assessment =
      (b.violated.length ? '<div class="lbl">Contradicted by the request</div>'
        + b.violated.map(c => `<div class="span v k-${esc(c.kind)}">${esc(c.span)}</div>`).join("")
        : "")
      + (b.missing.length ? '<div class="lbl">Not stated in the request</div>'
        + b.missing.map(c => `<div class="span m k-${esc(c.kind)}">${esc(c.span)}</div>`).join("")
        : "")
      + (b.requires_cost_approval
        ? '<div class="lbl">Requires prior cost approval (Kostengutsprache)</div>' : "")
      + (!b.violated.length && !b.missing.length
        ? "<p>Every compiled condition of this block is satisfied by the request.</p>" : "");
    const conditions =
      `<div class="legend">${kinds.map(k =>
        `<span class="k-${esc(k)}">${esc(kindLabel(k))}</span>`).join("")}</div>`
      + b.conditions.map(c => `<div class="cond k-${esc(c.kind)}">
          <span class="cond-kind">${esc(kindLabel(c.kind))}${c.negated ? " · excluded" : ""}</span>
          <span class="cond-span">${esc(c.span)}</span>
          <span class="cond-verdict is-${esc(c.verdict)}">${esc(c.verdict)}</span>
        </div>`).join("")
      + '<div class="lbl">The block, with every condition marked in place</div>'
      + `<p class="prose">${marked(b.text || "", b.conditions)}</p>`;
    return `<div class="block ${b.verdict}-top">
     <div class="head"><span class="verdict ${b.verdict}">${esc(b.verdict)}</span>
     <span class="meta">${esc(b.indication_code || "")} &nbsp;valid from
     ${esc(b.valid_from || "not stated")}</span></div>
     ${tabs(prefix + n, [{ label: "Assessment", html: assessment },
                         { label: `Compiled conditions (${b.conditions.length})`,
                           html: conditions }])}
   </div>`;
  }).join("") ||
    '<div class="block">No block of this preparation carries a compiled condition.</div>')
    + source;
}

// Which publication the answers came from, how much of it is loaded, and which
// compiler produced those records.
//
// The preview size is stated outright. A search box that silently knows 67 of
// 1,288 preparations makes a missing drug look unrestricted, when it is simply
// absent.
const FULL_CORPUS_TRADEMARKS = 1288;

function showArtifact(d) {
  const m = /^(\d{4})-(\d{2})$/.exec(d.snapshot || "");
  const month = m
    ? new Date(+m[1], +m[2] - 1).toLocaleString("en", { month: "long", year: "numeric" })
    : d.snapshot || "unknown";
  const n = d.trademarks || 0;
  $("art").textContent =
    `Spezialitätenliste ${month} · ${n} of ${FULL_CORPUS_TRADEMARKS.toLocaleString("en")}`
    + ` preparations loaded`;
  const note = $("preview");
  if (note) {
    note.textContent =
      `Preview: only ${n} preparations are loaded, out of `
      + `${FULL_CORPUS_TRADEMARKS.toLocaleString("en")} on the Spezialitätenliste. `
      + `Anything else returns "no limitation found" because it is not loaded yet, `
      + `not because it carries no Limitatio.`;
  }
}

// Post a case and render the answer into `target`.
//
// The bar takes a second whatever the server does. Evaluation is a scan over
// compiled predicates with no model in it, so the answer is usually back in
// tens of milliseconds and the result would otherwise replace the form faster
// than a reader can see that anything happened. The wait runs *beside* the
// request rather than after it, so a slow response costs nothing extra.
async function check(target, trademark, patientCase, prefix, indicationCode) {
  target.innerHTML = '<div class="block"><div class="lbl">Checking</div>'
    + '<div class="bar"><span></span></div></div>';
  requestAnimationFrame(() => {
    const fill = target.querySelector(".bar span");
    if (fill) fill.style.width = "100%";
  });
  // Every failure ends in a rendered answer, because the bar fills to 100% the
  // moment it is drawn: a thrown fetch left "Checking" on screen under a full
  // bar for good, which is the one thing this page must not do. A scale-to-zero
  // container's first request after an idle hour is exactly when it happens, and
  // an edge 502 is HTML, so `r.json()` throws on the error path too.
  try {
    const body = { trademark, case: patientCase };
    if (indicationCode) body.indication_code = indicationCode;
    const [r] = await Promise.all([
      fetch("/check", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      }),
      new Promise(done => setTimeout(done, 1000)),
    ]);
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      target.innerHTML = noteHtml("unknown", "not found",
        typeof e.detail === "string" ? e.detail
          : e.detail ? JSON.stringify(e.detail) : `the service answered ${r.status}`);
      return;
    }
    target.innerHTML = blocksHtml(await r.json(), prefix);
  } catch (err) {
    target.innerHTML = noteHtml("unknown", "no answer",
      "The service did not answer, so nothing here is a verdict. Try again.");
  }
}
