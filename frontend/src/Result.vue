<script setup>
import { ref } from "vue";
import { KIND_COLOUR, KIND_MEANS, VERDICT_MEANS, kindLabel, decoded, runs }
  from "./vocab.js";

// Shared by the form on / and the walkthrough on /demo, so the two cannot drift
// into showing the same verdict differently. This is render.js's reason for
// existing, kept.
defineProps({ result: { type: Object, required: true } });

// Tabs, because the compiled conditions are the thing worth looking at and they
// were buried under the verdict: a reader asks what the text was taken to say
// before they take the answer seriously.
const tab = ref({});
const on = (code, i) => (tab.value[code] ?? 0) === i;
const pick = (code, i) => { tab.value = { ...tab.value, [code]: i }; };

const kindsOf = b => [...new Set(b.conditions.map(c => c.kind))];

const tip = c => [
  `${kindLabel(c.kind).toUpperCase()}: ${KIND_MEANS[c.kind] || ""}`,
  c.negated ? "The text forbids this." : "",
  decoded(c) ? `Compiled to: ${decoded(c)}` : "",
  VERDICT_MEANS[c.verdict],
].filter(Boolean).join("\n");
</script>

<template>
  <VaCard v-if="!result.blocks.length" class="mb">
    <VaCardContent>No block of this preparation carries a compiled condition.</VaCardContent>
  </VaCard>

  <VaCard v-for="b in result.blocks" :key="b.indication_code" class="mb">
    <VaCardTitle>
      <h2 class="step">
        <span class="cond-verdict is-big" :class="`is-${b.verdict}`">{{ b.verdict }}</span>
        <span class="meta">
          {{ b.indication_code || "general" }} &nbsp;valid from {{ b.valid_from || "not stated" }}
        </span>
      </h2>
    </VaCardTitle>
    <VaCardContent>
      <div class="tabrow">
        <VaButton
          :preset="on(b.indication_code, 0) ? 'primary' : 'secondary'" size="small"
          :class="{ 'tab-on': on(b.indication_code, 0) }"
          @click="pick(b.indication_code, 0)">Assessment</VaButton>
        <VaButton
          :preset="on(b.indication_code, 1) ? 'primary' : 'secondary'" size="small"
          :class="{ 'tab-on': on(b.indication_code, 1) }"
          @click="pick(b.indication_code, 1)">
          Compiled conditions ({{ b.conditions.length }})
        </VaButton>
      </div>

      <!-- Assessment -->
      <div v-if="on(b.indication_code, 0)">
        <template v-if="b.violated.length">
          <div class="lbl first">Contradicted by the request</div>
          <div class="spans">
            <div v-for="(c, i) in b.violated" :key="'v' + i" class="span v">{{ c.span }}</div>
          </div>
        </template>
        <template v-if="b.missing.length">
          <div class="lbl" :class="{ first: !b.violated.length }">Not stated in the request</div>
          <div class="spans">
            <div v-for="(c, i) in b.missing" :key="'m' + i" class="span m">{{ c.span }}</div>
          </div>
        </template>
        <div v-if="b.requires_cost_approval" class="lbl">
          Requires prior cost approval (Kostengutsprache)
        </div>
        <p v-if="!b.violated.length && !b.missing.length" class="clear">
          Every compiled condition of this block is satisfied by the request.
        </p>
      </div>

      <!-- Compiled conditions -->
      <div v-else>
        <div
          v-for="(c, i) in b.conditions" :key="i" class="cond"
          :style="{ '--kind': KIND_COLOUR[c.kind] }">
          <span class="cond-kind">
            {{ kindLabel(c.kind) }}<template v-if="c.negated"> · excluded</template>
          </span>
          <span class="cond-body">
            <span class="cond-span">{{ c.span }}</span>
            <span v-if="decoded(c)" class="cond-decoded">{{ decoded(c) }}</span>
          </span>
          <span class="cond-verdict" :class="`is-${c.verdict}`">{{ c.verdict }}</span>
        </div>
        <div class="lbl">The block, with every condition marked in place</div>
        <div class="figure">
          <p class="prose">
          <template v-for="(run, i) in runs(b.text, b.conditions)" :key="i">
            <mark
              v-if="run.cond" :title="tip(run.cond)" tabindex="0"
              :style="{ '--kind': KIND_COLOUR[run.cond.kind] }"
              :class="`is-${run.cond.verdict}`">{{ run.text }}</mark>
            <template v-else>{{ run.text }}</template>
          </template>
          </p>
          <div class="legend">
            <span
              v-for="k in kindsOf(b)" :key="k" :style="{ '--kind': KIND_COLOUR[k] }">
              {{ kindLabel(k) }}
            </span>
          </div>
        </div>
      </div>
    </VaCardContent>
  </VaCard>

  <p class="hint">
    <a :href="result.source" target="_blank" rel="noopener">
      {{ result.trademark }} on the Spezialitätenliste</a>, the published entry these
    conditions were compiled from.
  </p>
</template>

<style scoped>
.meta {
  color: var(--ink-3); font-weight: 400; font-size: var(--t-sm);
  font-variant-numeric: tabular-nums;
}
.clear { margin: var(--s2) 0 0; color: var(--ink-2); max-width: var(--measure); }

/* Underline tabs, not two filled buttons: these switch a view, they do not
   submit anything, and a filled button beside the verdict chip read as one. */
.tabrow {
  display: flex; gap: var(--s5); flex-wrap: wrap;
  margin: 0 0 var(--s5); border-bottom: 1px solid var(--rule);
}
.tabrow :deep(.va-button) {
  background: none !important; border: 0 !important; border-radius: 0 !important;
  box-shadow: none !important; min-width: 0 !important; height: auto !important;
  padding: 0 0 var(--s3) !important; margin: 0 0 -1px !important;
  border-bottom: 2px solid transparent !important;
  color: var(--ink-3) !important;
  font-size: var(--t-sm) !important; font-weight: 500 !important;
  letter-spacing: 0 !important; text-transform: none !important;
}
/* Vuestic paints a button's fill on ::before and its hover mask on ::after. */
.tabrow :deep(.va-button::before),
.tabrow :deep(.va-button::after) { opacity: 0 !important; }
.tabrow :deep(.va-button:hover) { color: var(--ink) !important; }
.tabrow :deep(.va-button.tab-on) {
  color: var(--ink) !important; font-weight: 600 !important;
  border-bottom-color: var(--accent) !important;
}
.tabrow :deep(.va-button__content) { color: inherit !important; }

/* The clause as quoted back. Red for contradicted and blue for not stated:
   inside the assessment the question is which of the two it is, and the kind
   is answered one tab over. */
.spans {
  display: grid; justify-items: start; gap: var(--s2) var(--s3);
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 18rem), 1fr));
}
.span {
  padding: var(--s3) var(--s4); border-radius: 0 3px 3px 0;
  background: var(--surface-2); border-left: 3px solid var(--ink-3);
  font-size: var(--t-base); line-height: 1.6; overflow-wrap: anywhere;
  width: max-content; max-width: min(100%, var(--measure));
}
.span.v { border-left-color: var(--va-danger); }
.span.m { border-left-color: var(--va-primary); }

.figure {
  display: grid; align-items: start; gap: var(--s3) var(--s5);
  grid-template-columns: minmax(0, var(--measure)) minmax(0, 1fr);
}
/* Lighter than the row chips on purpose: the legend explains the marks in the
   prose, it does not label anything itself. */
.legend { display: flex; flex-direction: column; gap: var(--s2); margin: 0; }
.legend span {
  font-size: var(--t-xs); letter-spacing: .09em; text-transform: uppercase;
  color: var(--ink-3); display: inline-flex; align-items: center;
}
.legend span::before {
  content: ""; width: 9px; height: 9px; margin-right: var(--s2); flex: 0 0 auto;
  background: var(--kind); border-radius: 1px;
}

/* A grid, not a flex row: the chip hugs its own word while the clause beside
   it still starts at the same x down the whole list, which is what makes the
   column scannable. */
.cond {
  display: grid; grid-template-columns: 12em minmax(0, 1fr) auto;
  gap: var(--s3) var(--s4); align-items: baseline;
  padding: var(--s3) var(--s4); margin-bottom: var(--s2); border-radius: 3px;
  background: var(--surface-2);
}
/* Still a filled chip, because the kind has to read as a label and not as
   coloured prose. Filled with a tint of the kind and lettered in a darkened
   one: white on the raw hue is 3.6:1 at 11px for three of the nine, which is
   the unreadable tinted small type the rule was written against. Saturation
   now means the outcome and hue means the kind. */
.cond-kind {
  justify-self: end; text-align: right;
  font-size: var(--t-xs); letter-spacing: .07em; text-transform: uppercase;
  font-weight: 600; line-height: 1.5;
  background: color-mix(in oklab, var(--kind) var(--mark-tint), var(--tint-bg));
  color: color-mix(in oklab, var(--kind) 62%, var(--tint-fg));
  border: 1px solid color-mix(in oklab, var(--kind) 32%, var(--tint-bg));
  padding: 1px var(--s2); border-radius: 2px;
}
/* minmax(0, 1fr) above is what lets a German compound wrap instead of
   shouldering the verdict off the row. */
.cond-body { min-width: 0; }
.cond-span { font-size: var(--t-base); line-height: 1.55; overflow-wrap: anywhere; }
/* What the span was compiled to, which is the thing the span cannot show:
   "Erwachsenen" and "ab 18 Jahren" are one claim. Subordinate to it. */
.cond-decoded {
  display: block; margin-top: 2px;
  font-size: var(--t-sm); line-height: 1.45; color: var(--ink-3);
}
/* The outcome has to be readable at a glance, which grey uppercase text was
   not: a filled pill with a mark in front of it, so the shape, the colour and
   the word all say the same thing and none of them has to be read alone. */
.cond-verdict {
  justify-self: end;
  font-size: var(--t-xs); letter-spacing: .07em; text-transform: uppercase;
  font-weight: 600; line-height: 1.5;
  color: #fff; background: var(--ink-2);
  padding: 2px var(--s2); border-radius: 2px; white-space: nowrap;
}
.cond-verdict::before { margin-right: var(--s1); font-weight: 700; }
.cond-verdict.is-satisfied { background: var(--va-success); }
.cond-verdict.is-satisfied::before { content: "\2713"; }
.cond-verdict.is-violated { background: var(--va-danger); }
.cond-verdict.is-violated::before { content: "\2715"; }
/* Grey, not amber. `unknown` is the absence of a claim rather than a warning
   about one, and an alarm colour on the commonest verdict reads as a problem
   with the case instead of a gap in it. 5.8:1 on white. */
.cond-verdict.is-unknown { background: #5F6670; }
.cond-verdict.is-unknown::before { content: "?"; }
/* The same pill at the block's own scale. */
.cond-verdict.is-big {
  font-size: var(--t-sm); padding: 3px var(--s3); justify-self: start;
}

.lbl.first { margin-top: 0; }
.hint {
  color: var(--ink-3); font-size: var(--t-sm); margin: 0; max-width: var(--measure);
}
@media (max-width: 620px) {
  .cond { grid-template-columns: minmax(0, 1fr); gap: var(--s2); }
  .cond-kind { justify-self: start; text-align: left; }
  .cond-verdict { justify-self: start; }
  .figure { grid-template-columns: minmax(0, 1fr); }
  .legend { flex-direction: row; flex-wrap: wrap; gap: var(--s2) var(--s4); order: -1; }
  .tabrow { gap: var(--s4); }
}
</style>
