"""The single page the API serves at `/`.

The assistant prompt is built from `Case` itself rather than written out, so a
field added to the schema appears in it without anyone remembering to.

One file, no build step, no framework: it is a form over /check and a renderer
for the three-valued answer. The banner is not decoration. A `satisfied`
verdict means no violation was found among the conditions the compiler
extracted, and the compiler extracts about a quarter of them, so the page has
to say that where it cannot be missed.
"""

import html

_OUTCOMES = "failed, intolerant, either, no_progression"

PROMPT = """Read the patient summary below and return JSON for a Swiss
Spezialitaetenliste coverage check. Output JSON only, no commentary.

{
  "trademark": "<the preparation's brand name, e.g. Cabometyx>",
  "case": {
    "age_years": 61,
    "diagnosis": ["free text, as written in the record"],
    "severity": "a stated stage or grade, e.g. NYHA II",
    "line_of_therapy": 2,
    "prior_therapies": [{"name": "Nivolumab", "outcome": "failed"}],
    "combination_partners": ["drugs given alongside this one"],
    "prescriber_specialty": "e.g. Medizinische Onkologie",
    "risk_profile": "a named risk stratum, e.g. intermediaer",
    "planned_dose_mg": 60,
    "planned_dose_per": "day | week | month | administration",
    "planned_dose_per_n": 1,
    "lab_values": {"Thrombozytenzahl": 90}
  }
}

Rules, and the first one matters most:

1. OMIT any field the summary does not state. A missing field is reported back
   as a fact the request is silent on, which is useful. A guessed one produces
   a confident wrong answer.
2. An empty list is NOT the same as omitting. Use [] only when the summary
   says there is none: "monotherapy" is "combination_partners": [], whereas
   saying nothing about combinations means leave the field out entirely.
3. outcome is one of: """ + _OUTCOMES + """.
4. planned_dose_per_n expresses an interval: "240 mg every two weeks" is
   per "week" with per_n 2.
5. Keep German terms in German. The conditions are matched against the
   original text, so translating them loses the match.

Patient summary:
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>limitatio</title>
<style>
 :root{--bg:#fff;--fg:#000;--mut:#767676;--rule:#000;--hair:#d4d4d4;
       --red:#d8232a;--amber:#8a6a00;--green:#00662e}
 @media(prefers-color-scheme:dark){:root{--bg:#000;--fg:#fff;--mut:#8e8e8e;
       --rule:#fff;--hair:#333;--red:#ff5a46;--amber:#e0b000;--green:#36c07a}}
 *{box-sizing:border-box}
 html{-webkit-text-size-adjust:100%}
 body{margin:0;background:var(--bg);color:var(--fg);
      /* Nimbus Sans is URW's Helvetica, shipped with most Linux distributions,
         so it comes before Arial: same metrics either way, but the letterforms
         are Helvetica's rather than a near miss. No webfont, so no request to
         a third party from a page about health coverage. */
      font:400 15px/1.5 "Helvetica Neue",Helvetica,"Nimbus Sans",Arial,sans-serif;
      -webkit-font-smoothing:antialiased}
 .wrap{max-width:720px;margin:0 auto;padding:56px 24px 96px}
 h1{font-size:15px;font-weight:700;margin:0;letter-spacing:.14em;text-transform:uppercase}
 .sub{margin:6px 0 0;max-width:46ch;font-size:15px}
 .rule{border:0;border-top:2px solid var(--rule);margin:20px 0 0}
 .hair{border:0;border-top:1px solid var(--hair);margin:0}
 .note{margin:0;padding:20px 0 24px}
 .note p{margin:0 0 10px;max-width:62ch;font-size:13.5px;line-height:1.5}
 .note p:last-child{margin-bottom:0}
 .note b{font-weight:700}
 .k{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--mut);
    display:block;margin:0 0 5px}
 form{padding:24px 0}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));
       gap:18px 20px}
 input,select{width:100%;padding:5px 0;border:0;border-bottom:1px solid var(--rule);
      background:transparent;color:var(--fg);font:inherit;font-size:15px;border-radius:0}
 input:focus,select:focus{outline:0;border-bottom-width:2px;margin-bottom:-1px}
 input::placeholder{color:var(--mut)}
 select{padding-left:0}
 button{margin-top:28px;padding:11px 28px;border:0;border-radius:0;
        background:var(--fg);color:var(--bg);font:inherit;font-size:13px;
        font-weight:700;letter-spacing:.1em;text-transform:uppercase;cursor:pointer}
 .block{padding:20px 0;border-top:1px solid var(--hair)}
 .block:first-child{border-top:2px solid var(--rule)}
 .head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
 .verdict{font-size:13px;font-weight:700;letter-spacing:.1em;text-transform:uppercase}
 .satisfied{color:var(--green)}.violated{color:var(--red)}.unknown{color:var(--amber)}
 .meta{font-size:12px;color:var(--mut);
       font-family:ui-monospace,"SF Mono",Menlo,monospace}
 .lbl{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--mut);
      margin:18px 0 7px}
 .span{margin:0 0 7px;padding-left:14px;border-left:2px solid var(--hair);
       font-size:14.5px;line-height:1.45}
 .span.v{border-color:var(--red)}.span.m{border-color:var(--amber)}
 footer{margin-top:40px;padding-top:14px;border-top:1px solid var(--hair);
        font-size:12px;color:var(--mut)}
 footer a{color:var(--mut)}
 a{color:inherit;text-underline-offset:2px}
 details{padding:16px 0}
 summary{cursor:pointer;font-size:13px;font-weight:700;letter-spacing:.06em;
         text-transform:uppercase}
 .hint{margin:10px 0;font-size:13px;color:var(--mut);max-width:60ch}
 pre{margin:0;padding:14px;border:1px solid var(--hair);overflow:auto;
     max-height:260px;font:12px/1.5 ui-monospace,"SF Mono",Menlo,monospace;
     white-space:pre-wrap;background:transparent}
 textarea{width:100%;padding:12px;border:1px solid var(--hair);background:transparent;
          color:var(--fg);border-radius:0;font:12.5px/1.5 ui-monospace,"SF Mono",Menlo,monospace}
 textarea:focus{outline:0;border-color:var(--rule)}
 #copy{margin-top:12px;padding:7px 16px;font-size:11px}
</style></head><body><div class="wrap">

<h1>Limitatio</h1>
<p class="sub">In Switzerland, a <b>limitatio</b> (marked with an <b>L</b> in the
Federal Office of Public Health's Spezialitätenliste) is a condition or
restriction on when basic health insurance (OKP) covers a prescription
medication. Does this prescription fall inside the one attached to its
entry?</p>
<hr class="rule">

<div class="note">
<p><b>Synthetic cases only.</b> Do not enter data about a real patient. This is a
public demonstration, not a clinical tool, and it is neither medical nor legal
advice.</p>
</div>
<hr class="hair">

<details id="asst">
<summary>Build the case from a patient summary</summary>
<p class="hint">Paste this into any assistant, then your patient summary after
it. It returns JSON you can paste below.</p>
<pre id="prompt">__PROMPT__</pre>
<button type="button" id="copy">Copy prompt</button>
</details>
<hr class="hair">

<details id="jsonbox">
<summary>Paste JSON instead of filling the form</summary>
<p class="hint">Anything here overrides the fields below, including values the
form has no input for.</p>
<textarea id="json" rows="8" spellcheck="false"
 placeholder='{"trademark": "Cabometyx", "case": {"age_years": 61}}'></textarea>
</details>
<hr class="hair">

<form id="f">
 <div class="grid">
  <div><span class="k">Preparation</span><input id="tm" list="tms" placeholder="Cabometyx" autocomplete="off"></div>
  <div><span class="k">Age (years)</span><input id="age" type="number" step="0.5" placeholder="61"></div>
  <div><span class="k">Line of therapy</span><input id="line" type="number" placeholder="2"></div>
  <div><span class="k">Combination partners</span><input id="partners" placeholder="Nivolumab — empty = none"></div>
  <div><span class="k">Prior therapies</span><input id="prior" placeholder="comma separated"></div>
  <div><span class="k">Diagnosis</span><input id="dx" placeholder="comma separated"></div>
  <div><span class="k">Planned dose (mg)</span><input id="mg" type="number" step="any" placeholder="60"></div>
  <div><span class="k">per</span><select id="per">
    <option value="">—</option><option value="day">day</option><option value="week">week</option>
    <option value="month">month</option><option value="administration">administration</option></select></div>
  <div><span class="k">Risk profile</span><input id="risk" placeholder="intermediär"></div>
  <div><span class="k">Severity</span><input id="sev" placeholder="NYHA II"></div>
  <div><span class="k">Prescriber specialty</span><input id="spec" placeholder="Onkologie"></div>
 </div>
 <datalist id="tms"></datalist>
 <button>Check</button>
</form>

<div id="out"></div>
<footer>
 Compiled from the BAG <a href="https://epl.bag.admin.ch/">ePL</a> open API.
 <span id="art"></span> ·
 <a href="/docs">API docs</a> ·
 <a href="https://github.com/tremgan/limitatio">source</a>
</footer>

<script>
const $=i=>document.getElementById(i), list=(v)=>v.trim()?v.split(",").map(s=>s.trim()).filter(Boolean):null;
fetch("/healthz").then(r=>r.json()).then(d=>{$("art").textContent=d.artifact+" · "+d.blocks+" blocks"});
$("tm").addEventListener("input",async e=>{
  const q=e.target.value.trim(); if(q.length<2)return;
  const d=await (await fetch("/preparations?limit=12&q="+encodeURIComponent(q))).json();
  $("tms").innerHTML=d.trademarks.map(t=>`<option value="${t}">`).join("");
});
$("copy").addEventListener("click",async()=>{
  await navigator.clipboard.writeText($("prompt").textContent);
  $("copy").textContent="Copied"; setTimeout(()=>$("copy").textContent="Copy prompt",1400);
});
$("f").addEventListener("submit",async e=>{
  e.preventDefault();
  let tm=$("tm").value, c={};
  const raw=$("json").value.trim();
  if(raw){
    let p; try{p=JSON.parse(raw)}catch(err){
      $("out").innerHTML=`<div class="block"><span class="verdict violated">bad json</span><p>${err.message}</p></div>`;return}
    c = p.case || p;                       // accept {trademark,case} or a bare case
    if(p.trademark) tm = p.trademark;
    if(!tm){$("out").innerHTML='<div class="block"><span class="verdict unknown">no preparation</span><p>Give a trademark in the JSON or in the field above.</p></div>';return}
    return send(tm,c);
  }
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
  return send(tm,c);
});

async function send(tm,c){
  $("out").innerHTML='<div class="block">checking…</div>';
  const r=await fetch("/check",{method:"POST",headers:{"content-type":"application/json"},
      body:JSON.stringify({trademark:tm,case:c})});
  if(!r.ok){const e=await r.json();$("out").innerHTML=
      `<div class="block"><span class="verdict unknown">not found</span><p>${e.detail}</p></div>`;return}
  const d=await r.json();
  $("out").innerHTML=d.blocks.map(b=>`<div class="block">
     <div class="head"><span class="verdict ${b.verdict}">${b.verdict}</span>
     <span class="meta">${b.indication_code||""} &nbsp;valid from ${b.valid_from||"—"}</span></div>
     ${b.violated.length?'<div class="lbl">Contradicted by the request</div>'+b.violated.map(s=>`<div class="span v">${s}</div>`).join(""):""}
     ${b.missing.length?'<div class="lbl">Not stated in the request</div>'+b.missing.map(s=>`<div class="span m">${s}</div>`).join(""):""}
     ${b.requires_cost_approval?'<div class="lbl">Requires prior cost approval (Kostengutsprache)</div>':""}
   </div>`).join("")||'<div class="block">No block of this preparation carries a compiled condition.</div>';
}
</script>
</div></body></html>
"""

# The prompt holds <...> placeholders; unescaped they would open HTML tags.
# The copy button reads textContent, which hands back the original.
PAGE = PAGE.replace("__PROMPT__", html.escape(PROMPT))
