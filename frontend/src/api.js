// Everything this page asks the API, and how the answer is put into words.
// Shared by both pages so a verdict, and a failure, cannot read differently on
// each.

/** Where the API lives. Empty in development, where Vite proxies every call
 *  same-origin; the deployed origin is baked in at build time, because Vite
 *  substitutes `import.meta.env` into the bundle rather than reading it at
 *  runtime. A page pointed at a different API is a different build. */
export const API = import.meta.env.VITE_API_BASE || "";

export const FULL_CORPUS_TRADEMARKS = 1288;

/** Which publication the answers came from, and how much of it is loaded.
 *
 *  The preview size is stated outright. A search box that silently knows 67 of
 *  1,288 preparations makes a missing drug look unrestricted, when it is
 *  simply absent. */
export function artifactLine(d) {
  const m = /^(\d{4})-(\d{2})$/.exec(d?.snapshot || "");
  const month = m
    ? new Date(+m[1], +m[2] - 1).toLocaleString("en", { month: "long", year: "numeric" })
    : d?.snapshot || "unknown";
  const n = d?.trademarks || 0;
  return `Spezialitätenliste ${month} · ${n} of `
    + `${FULL_CORPUS_TRADEMARKS.toLocaleString("en")} preparations loaded`;
}

export function previewLine(d) {
  const n = d?.trademarks || 0;
  return `Preview: only ${n} preparations are loaded, out of `
    + `${FULL_CORPUS_TRADEMARKS.toLocaleString("en")} on the Spezialitätenliste. `
    + `Anything else returns "no limitation found" because it is not loaded yet, `
    + `not because it carries no Limitatio.`;
}

/** The request body `/check` is posted, built in one place so the demo can
 *  print the exact thing it sends rather than a second copy that drifts. */
export function checkBody(trademark, patientCase, indicationCode) {
  const body = { trademark, case: patientCase };
  if (indicationCode) body.indication_code = indicationCode;
  return body;
}

/** Post a case; resolve to `{ result }` or `{ note }`.
 *
 *  The wait takes a second whatever the server does. Evaluation is a scan over
 *  compiled predicates with no model in it, so the answer is usually back in
 *  tens of milliseconds and the result would otherwise replace the form faster
 *  than a reader can see that anything happened. The second runs *beside* the
 *  request rather than after it, so a slow response costs nothing extra.
 *
 *  Every failure ends in a rendered answer. A scale-to-zero container's first
 *  request after an idle hour is exactly when a fetch throws, and an edge 502
 *  is HTML, so `r.json()` throws on the error path too.
 */
export async function check(trademark, patientCase, indicationCode) {
  const body = checkBody(trademark, patientCase, indicationCode);
  try {
    const [r] = await Promise.all([
      fetch(`${API}/check`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      }),
      new Promise(done => setTimeout(done, 1000)),
    ]);
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      return { note: { cls: "unknown", label: "not found",
        text: typeof e.detail === "string" ? e.detail
          : e.detail ? JSON.stringify(e.detail) : `the service answered ${r.status}` } };
    }
    return { result: await r.json() };
  } catch {
    return { note: { cls: "unknown", label: "no answer",
      text: "The service did not answer, so nothing here is a verdict. Try again." } };
  }
}
