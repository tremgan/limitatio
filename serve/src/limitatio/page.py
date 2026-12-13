"""The single page the API serves at `/`.

One file, no build step, no framework: it is a form over /check and a renderer
for the three-valued answer. The banner is not decoration. A `satisfied`
verdict means no violation was found among the conditions the compiler
extracted, and the compiler extracts about a quarter of them, so the page has
to say that where it cannot be missed.
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>limitatio</title>
<style>
 :root{--bg:#fbfbfa;--fg:#1a1a18;--mut:#6b6b66;--line:#e2e1dd;--acc:#8a3324;
       --ok:#2f6b4f;--bad:#8a3324;--unk:#8a6d1f;--card:#fff}
 @media(prefers-color-scheme:dark){:root{--bg:#16161a;--fg:#e8e8e4;--mut:#9a9a94;
       --line:#2e2e34;--card:#1d1d22;--ok:#6cc39a;--bad:#e08a7a;--unk:#d9bb6a}}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
 .wrap{max-width:860px;margin:0 auto;padding:32px 16px 72px}
 h1{font-size:28px;margin:0 0 4px;letter-spacing:-.01em}
 .sub{color:var(--mut);margin:0 0 20px}
 .warn{border:1px solid var(--acc);border-left-width:4px;border-radius:6px;
       padding:14px 16px;margin:0 0 24px;background:var(--card)}
 .warn b{color:var(--acc)}
 .warn ul{margin:8px 0 0;padding-left:20px}.warn li{margin:4px 0}
 form{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:18px}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
 label{display:block;font-size:12px;color:var(--mut);margin-bottom:4px;letter-spacing:.02em}
 input,select{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:5px;
       background:var(--bg);color:var(--fg);font:inherit;font-size:14px}
 button{margin-top:16px;padding:9px 20px;border:0;border-radius:5px;background:var(--fg);
       color:var(--bg);font:inherit;font-weight:600;cursor:pointer}
 .block{background:var(--card);border:1px solid var(--line);border-radius:8px;
        padding:16px;margin-top:14px}
 .verdict{font-weight:700;letter-spacing:.04em;text-transform:uppercase;font-size:12px}
 .satisfied{color:var(--ok)}.violated{color:var(--bad)}.unknown{color:var(--unk)}
 .code{color:var(--mut);font-size:12px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
 .lbl{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em;margin:12px 0 4px}
 .span{border-left:3px solid var(--line);padding:3px 0 3px 10px;margin:4px 0;font-size:14px}
 .span.v{border-color:var(--bad)}.span.m{border-color:var(--unk)}
 footer{color:var(--mut);font-size:12px;margin-top:28px;border-top:1px solid var(--line);padding-top:14px}
 a{color:inherit}
</style></head><body><div class="wrap">

<h1>limitatio</h1>
<p class="sub">Does this prescription fall inside the fine print attached to its
Spezialitätenliste entry?</p>

<div class="warn">
<b>Read this before the answer.</b>
<ul>
<li><b>Synthetic cases only.</b> Do not enter real patient data. This is a public
demonstration, not a clinical tool.</li>
<li><b>“Satisfied” does not mean covered.</b> It means no violation was found
<i>among the conditions the compiler extracted</i> — and on a hand-annotated
sample the rules compiler finds about a quarter of them. A clause it never read
cannot be violated.</li>
<li>Not medical or legal advice. The binding text is the Spezialitätenliste
itself; every answer below quotes the German it was derived from so you can
check it.</li>
</ul>
</div>

<form id="f">
 <div class="grid">
  <div><label>Preparation</label><input id="tm" list="tms" placeholder="Cabometyx" autocomplete="off"></div>
  <div><label>Age (years)</label><input id="age" type="number" step="0.5" placeholder="61"></div>
  <div><label>Line of therapy</label><input id="line" type="number" placeholder="2"></div>
  <div><label>Combination partners</label><input id="partners" placeholder="Nivolumab — empty = none"></div>
  <div><label>Prior therapies</label><input id="prior" placeholder="comma separated"></div>
  <div><label>Diagnosis</label><input id="dx" placeholder="comma separated"></div>
  <div><label>Planned dose (mg)</label><input id="mg" type="number" step="any" placeholder="60"></div>
  <div><label>per</label><select id="per">
    <option value="">—</option><option value="day">day</option><option value="week">week</option>
    <option value="month">month</option><option value="administration">administration</option></select></div>
  <div><label>Risk profile</label><input id="risk" placeholder="intermediär"></div>
  <div><label>Severity</label><input id="sev" placeholder="NYHA II"></div>
  <div><label>Prescriber specialty</label><input id="spec" placeholder="Onkologie"></div>
 </div>
 <datalist id="tms"></datalist>
 <button>Check</button>
</form>

<div id="out"></div>
<footer>
 Compiled from the BAG <a href="https://epl.bag.admin.ch/">ePL</a> open API.
 <span id="art"></span> ·
 <a href="/docs">API docs</a> · <a href="/healthz">healthz</a>
</footer>

<script>
const $=i=>document.getElementById(i), list=(v)=>v.trim()?v.split(",").map(s=>s.trim()).filter(Boolean):null;
fetch("/healthz").then(r=>r.json()).then(d=>{$("art").textContent=d.artifact+" · "+d.blocks+" blocks"});
$("tm").addEventListener("input",async e=>{
  const q=e.target.value.trim(); if(q.length<2)return;
  const d=await (await fetch("/preparations?limit=12&q="+encodeURIComponent(q))).json();
  $("tms").innerHTML=d.trademarks.map(t=>`<option value="${t}">`).join("");
});
$("f").addEventListener("submit",async e=>{
  e.preventDefault();
  const c={};
  if($("age").value)c.age_years=+$("age").value;
  if($("line").value)c.line_of_therapy=+$("line").value;
  if($("partners").value.trim()==="-")c.combination_partners=[];
  else if(list($("partners").value))c.combination_partners=list($("partners").value);
  if(list($("prior").value))c.prior_therapies=list($("prior").value).map(n=>({name:n}));
  if(list($("dx").value))c.diagnosis=list($("dx").value);
  if($("mg").value)c.planned_dose_mg=+$("mg").value;
  if($("per").value)c.planned_dose_per=$("per").value;
  if($("risk").value.trim())c.risk_profile=$("risk").value.trim();
  if($("sev").value.trim())c.severity=$("sev").value.trim();
  if($("spec").value.trim())c.prescriber_specialty=$("spec").value.trim();
  $("out").innerHTML='<div class="block">checking…</div>';
  const r=await fetch("/check",{method:"POST",headers:{"content-type":"application/json"},
      body:JSON.stringify({trademark:$("tm").value,case:c})});
  if(!r.ok){const e=await r.json();$("out").innerHTML=
      `<div class="block"><span class="verdict unknown">not found</span><p>${e.detail}</p></div>`;return}
  const d=await r.json();
  $("out").innerHTML=d.blocks.map(b=>`<div class="block">
     <span class="verdict ${b.verdict}">${b.verdict}</span>
     <span class="code"> ${b.indication_code||""} · valid from ${b.valid_from||"—"}</span>
     ${b.violated.length?'<div class="lbl">Contradicted</div>'+b.violated.map(s=>`<div class="span v">${s}</div>`).join(""):""}
     ${b.missing.length?'<div class="lbl">Not stated in the request</div>'+b.missing.map(s=>`<div class="span m">${s}</div>`).join(""):""}
     ${b.requires_cost_approval?'<div class="lbl">Requires prior cost approval (Kostengutsprache)</div>':""}
   </div>`).join("")||'<div class="block">No block of this preparation carries a compiled condition.</div>';
});
</script>
</div></body></html>
"""
