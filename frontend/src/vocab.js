// The condition vocabulary, lifted from the vanilla page so the two renderings
// cannot disagree about what a kind means or what colour it is. The colours are
// the README figure's, which is the point: the documentation and the page speak
// one visual language.

export const KIND_COLOUR = {
  diagnosis: "#2563EB",
  combination_partner: "#EA580C",
  monotherapy: "#B45309",
  age: "#7C3AED",
  prior_therapy: "#059669",
  severity: "#DC2626",
  dose_ceiling: "#C026D3",
  risk_profile: "#0891B2",
  lab_value: "#4F46E5",
  prescriber_specialty: "#0D9488",
};

export const KIND_MEANS = {
  diagnosis: "the disease the block is limited to",
  age: "an age bound on the patient",
  severity: "a stated grade on a published scale",
  prior_therapy: "what has to have been given before, and how much of it",
  combination_partner: "a drug this one has to be given with",
  monotherapy: "the drug has to be given alone, with no partner at all",
  prescriber_specialty: "who may prescribe it, and where",
  risk_profile: "a risk category the patient has to fall in",
  dose_ceiling: "a cap on the dose that is reimbursed",
  lab_value: "a measured threshold",
};

export const VERDICT_MEANS = {
  satisfied: "The request meets this.",
  violated: "The request contradicts this.",
  unknown: "The request does not say. This is a fact the paperwork still needs.",
};

export const VERDICT_COLOUR = { satisfied: "success", violated: "danger", unknown: "warning" };

export const kindLabel = k => k.replace(/_/g, " ");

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
  // A look-back window, and the distinction it carries is the whole point: a
  // washout and a lifetime exclusion read identically without it.
  within_months: v => `within the last ${v} months`,
  ended_months_ago: v => `which ended ${v} months ago`,
};

// Kinds whose claim is the kind itself. `monotherapy` has no fields, so
// `decoded` would otherwise render an empty string beside its span and the
// reader would see a highlighted clause with nothing said about it.
const KIND_WORDS = {
  monotherapy: c => (c.negated ? "must be combined with something" : "given alone"),
};

// A bound is one claim with two ends, so "min_count 0, max_count 0" has to read
// as "no previous treatment" and not say it twice.
function range(lo, hi, one, many) {
  if (lo === undefined && hi === undefined) return "";
  const unit = n => (n === 1 ? many.replace(/s$/, "") : many);
  if (lo === hi) return lo === 0 ? one : `exactly ${lo} ${unit(lo)}`;
  if (hi === undefined) return lo === 0 ? "" : `at least ${lo} ${unit(lo)}`;
  if (lo === undefined) return hi === 0 ? one : `at most ${hi} ${unit(hi)}`;
  return `between ${lo} and ${hi} ${many}`;
}

/** The decoded value in the reader's words: the thing a span cannot show,
 *  since "Erwachsenen" and "ab 18 Jahren" are one claim. */
export function decoded(c) {
  if (KIND_WORDS[c.kind]) return KIND_WORDS[c.kind](c);
  const f = { ...(c.fields || {}) };
  const parts = [];
  const counts = range(f.min_count, f.max_count, "no previous treatment", "previous treatments");
  const years = range(f.min_years, f.max_years, "any age", "years old");
  delete f.min_count; delete f.max_count; delete f.min_years; delete f.max_years;
  if (f.outcome === "either") delete f.outcome;
  if (counts) parts.push(counts);
  if (years) parts.push(years.includes("old") ? years : `${years} years old`);
  parts.push(...Object.entries(f)
    .map(([k, v]) => (FIELD_WORDS[k] ? FIELD_WORDS[k](v) : `${k} ${v}`)).filter(Boolean));
  return parts.join(", ");
}

/** The block text split into runs, each either plain prose or one marked span.
 *
 *  Every span is a literal substring of the block text -- `spans.verify` rejects
 *  a compile where it is not -- so locating it needs no search heuristics and a
 *  miss here means the artifact is lying. Overlapping spans keep the first
 *  claim, since a violated clause inside a missing one is still the violation
 *  the reader needs to see. Returned as data rather than HTML so the German
 *  never reaches the page as markup.
 */
export function runs(text, conditions) {
  const hits = [];
  for (const c of conditions) {
    const at = text.indexOf(c.span);
    if (at >= 0) hits.push({ at, end: at + c.span.length, cond: c });
  }
  hits.sort((a, b) => a.at - b.at || b.end - a.end);
  const out = [];
  let cursor = 0;
  for (const h of hits) {
    if (h.at < cursor) continue;
    if (h.at > cursor) out.push({ text: text.slice(cursor, h.at) });
    out.push({ text: text.slice(h.at, h.end), cond: h.cond });
    cursor = h.end;
  }
  if (cursor < text.length) out.push({ text: text.slice(cursor) });
  return out;
}
