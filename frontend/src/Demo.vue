<script setup>
import { ref } from "vue";
import { CASES, fieldLabel, show } from "./cases.js";
import Result from "./Result.vue";
import Note from "./Note.vue";
import { check as postCase } from "./api.js";

const open = ref(0);
const answers = ref({});     // id -> { result } | { note }
const busy = ref("");

/** The indication code travels with the trademark. Without it `/check` answers
 *  every block of the preparation, and the one the summary is about is buried
 *  under a dose clause from a different regimen.
 *
 *  Not consumed on the first click: a cold start that fails has to be
 *  retryable, and the only way back was otherwise to switch patients and
 *  return. */
async function run(c) {
  busy.value = c.id;
  const answer = await postCase(c.trademark, c.case, c.indication_code);
  answers.value = { ...answers.value, [c.id]: answer };
  busy.value = "";
}

const handOver = c =>
  "/#case=" + encodeURIComponent(JSON.stringify({ trademark: c.trademark, case: c.case }));
</script>

<template>
  <header class="head indent">
    <h1 class="page-title">Three worked examples</h1>
    <p class="big-sub">
      Pick a patient and check them against the published Limitatio.
    </p>
  </header>


  <VaTabs v-model="open" class="mb tabs indent">
    <template #tabs>
      <VaTab v-for="(c, i) in CASES" :key="c.id" :name="i">
        {{ c.name }} <small class="tabmeta">{{ c.trademark }}</small>
      </VaTab>
    </template>
  </VaTabs>

  <template v-for="(c, i) in CASES" :key="c.id">
    <div v-if="i === open">
      <VaCard class="mb">
        <VaCardTitle>
          <h2 class="step">{{ c.name }}, {{ c.age }}</h2>
          <span class="meta">
            <span class="drug">{{ c.trademark }}</span>{{ c.headline }}
          </span>
        </VaCardTitle>
        <VaCardContent>
          <div class="lbl first">The letter</div>
          <dl class="kv">
            <template v-for="([k, v]) in c.patient" :key="k">
              <dt :class="{ absent: k.startsWith('Not in') || k === 'The problem' }">{{ k }}</dt>
              <dd><span>{{ v }}</span></dd>
            </template>
          </dl>

          <div class="lbl">What the request carries</div>
          <dl class="kv">
            <template v-for="(v, k) in c.case" :key="k">
              <dt>{{ fieldLabel(k) }}</dt><dd><span>{{ show(v) }}</span></dd>
            </template>
          </dl>

          <!-- Not answered on arrival: the evaluation is the thing being
               demonstrated, and running it before anyone looks reads as a
               screenshot rather than a check. -->
          <div class="act">
            <VaButton :loading="busy === c.id" @click="run(c)">Evaluate case</VaButton>
            <p class="hint">
              <a :href="handOver(c)">Open this case in the checker</a> to change it in the form.
            </p>
          </div>
        </VaCardContent>
      </VaCard>

      <div role="status" aria-live="polite">
        <VaCard v-if="busy === c.id" class="mb">
          <VaCardContent>
            <div class="lbl first">Checking</div>
            <VaProgressBar indeterminate />
          </VaCardContent>
        </VaCard>
        <Note v-if="answers[c.id]?.note" :note="answers[c.id].note" />
        <Result v-if="answers[c.id]?.result" :result="answers[c.id].result" />
      </div>
    </div>
  </template>
</template>

<style scoped>
.head { margin-bottom: var(--s5); }
.tabs { border-bottom: 1px solid var(--rule); }
.tabs :deep(.va-tab) { padding: 0; min-width: 0; }
.tabs :deep(.va-tabs__content) { gap: var(--s5); }
.tabmeta { color: var(--ink-3); margin-left: var(--s1); font-weight: 400; }

/* The second line of the card title, so the patient and what they are being
   checked against are two steps of one hierarchy rather than one grey run. */
.meta {
  flex: 0 0 100%; font-size: var(--t-sm); font-weight: 400; color: var(--ink-2);
  line-height: 1.5;
}
.drug { font-weight: 600; color: var(--ink); }
.drug::after { content: " · "; font-weight: 400; color: var(--ink-3); }

/* A definition table, ruled. A hairline on every row is what makes a two-line
   label read as belonging to the value beside it: the label column alone could
   not do it, which is how "Given in combination with" came adrift. */
.kv {
  display: grid; grid-template-columns: 10rem minmax(0, 1fr);
  gap: 0; margin: 0;
}
.kv dt, .kv dd {
  padding: var(--s3) 0; border-top: 1px solid var(--rule-soft);
  align-self: start;
}
/* The column gap is padding on the value, not a grid gap: a gap would break
   the rule between the two cells into two dashes. */
.kv dd { padding-left: var(--s5); }
.kv dt:first-of-type, .kv dt:first-of-type + dd { border-top: 0; padding-top: 0; }
.kv dt {
  font-size: var(--t-sm); font-weight: 600; color: var(--ink-2);
  line-height: 1.45;
}
.kv dd { margin: 0; font-size: var(--t-base); line-height: 1.6; }
.kv dd > span { display: block; max-width: var(--measure); }
/* The absent facts are the point of the page, so they are marked as such. */
.kv dt.absent { color: var(--va-danger); }

.lbl.first { margin-top: 0; }
.act {
  display: flex; align-items: center; gap: var(--s4) var(--s5); flex-wrap: wrap;
  margin-top: var(--s6); padding-top: var(--s5); border-top: 1px solid var(--rule);
}
.hint { color: var(--ink-3); font-size: var(--t-sm); margin: 0; }

@media (max-width: 560px) {
  .tabmeta { display: none; }
  .kv { grid-template-columns: minmax(0, 1fr); }
  .kv dd { border-top: 0; padding: var(--s1) 0 0; }
  .kv dt:first-of-type + dd { padding-top: var(--s1); }
}
</style>
