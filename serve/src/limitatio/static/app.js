// The form over /check. Rendering the answer lives in render.js, which /demo
// loads too, so the two pages cannot show the same verdict differently.
const list = v => v.trim() ? v.split(",").map(s => s.trim()).filter(Boolean) : null;

fetch("/healthz").then(r => r.json()).then(showArtifact).catch(() => {});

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

const FIELDS = {
  age_years: "age", line_of_therapy: "line", planned_dose_mg: "mg",
  planned_dose_per: "per", risk_profile: "risk", severity: "sev",
  prescriber_specialty: "spec",
};

// Fills the form from a case handed over by /demo, which is where the worked
// examples live now.
function fill(ex) {
  // The JSON box overrides the form, so filling has to clear it or it would
  // leave fields on screen that the request then ignores.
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
}


// A case handed over from /demo, so "open this one in the checker" lands on a
// filled form with its answer already on screen rather than on an empty one.
(function fromHash() {
  if (!location.hash.startsWith("#case=")) return;
  let handed;
  try {
    handed = JSON.parse(decodeURIComponent(location.hash.slice(6)));
  } catch {
    return;
  }
  if (!handed || !handed.trademark) return;
  fill(handed);
  check($("out"), handed.trademark, handed.case, "b");
})();




$("f").addEventListener("submit", async e => {
  e.preventDefault();
  let tm = $("tm").value;
  const c = {};
  const raw = $("json").value.trim();
  if (raw) {
    let p;
    try {
      p = JSON.parse(raw);
    } catch (err) {
      $("out").innerHTML = noteHtml("violated", "bad json", err.message);
      return;
    }
    const given = p.case || p;             // accept {trademark,case} or a bare case
    if (p.trademark) tm = p.trademark;
    if (!tm) {
      $("out").innerHTML = noteHtml("unknown", "no preparation",
        "Give a trademark in the JSON or in the field above.");
      return;
    }
    return check($("out"), tm, given, "b");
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
  return check($("out"), tm, c, "b");
});

bindTabs($("out"));
