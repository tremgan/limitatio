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
  $("out").innerHTML = d.blocks.map(b => `<div class="block">
     <div class="head"><span class="verdict ${b.verdict}">${esc(b.verdict)}</span>
     <span class="meta">${esc(b.indication_code || "")} &nbsp;valid from ${esc(b.valid_from || "—")}</span></div>
     ${b.violated.length ? '<div class="lbl">Contradicted by the request</div>' + b.violated.map(s => `<div class="span v">${esc(s)}</div>`).join("") : ""}
     ${b.missing.length ? '<div class="lbl">Not stated in the request</div>' + b.missing.map(s => `<div class="span m">${esc(s)}</div>`).join("") : ""}
     ${b.requires_cost_approval ? '<div class="lbl">Requires prior cost approval (Kostengutsprache)</div>' : ""}
   </div>`).join("") ||
    '<div class="block">No block of this preparation carries a compiled condition.</div>';
}
