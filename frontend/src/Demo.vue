<script setup>
import { ref, computed, nextTick } from "vue";
import { CASES } from "./cases.js";
import Result from "./Result.vue";
import Note from "./Note.vue";
import { check as postCase, checkBody } from "./api.js";

const open = ref(0);
// Only one file is ever out of the drawer, so the panel is one element rather
// than three with two of them switched off.
const current = computed(() => CASES[open.value]);
const answers = ref({});     // id -> { result } | { note }
// Keyed by case. Nothing stops two checks running at once --
// evaluate one patient, switch tab, evaluate another -- and with one scalar the
// first to return cleared the flag for both: the second patient lost its
// progress bar while its request was still in the air, with no answer yet to
// put in its place, so the button looked like it had done nothing.
const busy = ref({});
const checking = c => !!busy.value[c.id];

/** The indication code travels with the trademark. Without it `/check` answers
 *  every block of the preparation, and the one the summary is about is buried
 *  under a dose clause from a different regimen.
 *
 *  Not consumed on the first click: a cold start that fails has to be
 *  retryable, and the only way back was otherwise to switch patients and
 *  return. */
async function run(c) {
  busy.value = { ...busy.value, [c.id]: true };
  // Straight down to where the answer will appear, before waiting on it: the
  // button is at the top of a sheet a page tall, so the progress bar and then
  // the verdict are both off-screen from where the click happened.
  await nextTick();
  toVerdict();
  const answer = await postCase(c.trademark, c.case, c.indication_code);
  answers.value = { ...answers.value, [c.id]: answer };
  busy.value = { ...busy.value, [c.id]: false };
}

// The button is at the top of a sheet a page tall, so whatever it produces
// lands below the fold: without this the click reads as having done nothing.
const verdict = ref(null);
const toVerdict = () =>
  verdict.value?.scrollIntoView({
    // `behavior` is set here rather than in CSS, so no media query can override
    // it and the check has to be made in JS.
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    block: "start",
  });

const handOver = c =>
  "/#case=" + encodeURIComponent(JSON.stringify({ trademark: c.trademark, case: c.case }));

// What the live region says, rather than the whole verdict. `role="status"` is
// atomic, so putting it on the results container read every condition, the
// marked prose and the legend start to finish on each change -- and again, as
// if it were new, whenever a tab switch refilled the container.
const announcement = computed(() => {
  if (checking(current.value)) return `Checking ${current.value.trademark}`;
  const a = answers.value[current.value.id];
  if (!a) return "";
  if (a.note) return `${a.note.label}: ${a.note.text}`;
  const blocks = a.result?.blocks || [];
  if (!blocks.length) return `No compiled condition for ${current.value.trademark}`;
  return `Verdict for ${current.value.trademark}: `
    + blocks.map(b => `${b.indication_code || "general"} ${b.verdict}`).join(", ");
});

// VaTab renders `role="tab"` but none of the pattern's keys: arrows and Home
// and End do nothing, and Space scrolls the page instead of choosing the tab
// under the cursor. Announcing the role without the keys is the half of the
// contract that strands a keyboard user.
const tabEls = ref([]);
function tabKey(e, i) {
  const last = CASES.length - 1;
  const to = { " ": i, Enter: i, ArrowDown: i === last ? 0 : i + 1,
               ArrowUp: i === 0 ? last : i - 1, Home: 0, End: last }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  open.value = to;
  tabEls.value[to]?.focus();
}
</script>

<template>
  <header class="head indent">
    <h1 class="page-title">limitatio: Demo</h1>
    <p class="big-sub">
      Evaluation calls the API and returns a verdict: satisfied, violated or unknown.
    </p>
  </header>


  <!-- An end-tab folder: the tabs are cut into the long edge, which on a
       portrait sheet is the side. It is also what a clinic actually files
       records in, since a side tab is what you can read with the folder
       standing in a drawer. -->
  <div class="file indent">
    <!-- The panel the tabs control. It is a DOM sibling of VaTabs rather than
         a child, so nothing associates the two unless it is said here: the
         tablist was announcing three tabs that controlled nothing. -->
    <div
      class="folder" id="casefile" role="tabpanel" tabindex="0"
      :aria-labelledby="`tab-${open}`">
      <!-- A plain article. Every property a VaCard supplies was overridden
           here anyway, two of them with `!important` to beat this page's own
           global card rules, and the component carries no semantics worth
           keeping. What is left is the element a letter already is. -->
      <article class="paper">
        <div class="sheet">
          <!-- A letterhead. What tells a reader this is a document is that
               it is typeset like one, with the filing marks where a clinic
               would stamp them. -->
          <div class="letterhead">
            <span class="filed">Referral letter</span>
            <span class="ref">{{ current.date }}</span>
          </div>
          <h2 class="who">{{ current.name }}, {{ current.age }}</h2>
          <p class="subject">
            <span class="drug">{{ current.trademark }}</span>{{ current.headline }}
          </p>
          <!-- Section headings over prose, the way a clinical letter is set:
               Diagnosen, Anamnese, Beurteilung, Procedere. A label column
               beside the text is a form, not correspondence. The letterhead
               already says what the document is, so it needs no heading. -->
          <dl class="letter">
            <template v-for="([k, v]) in current.patient" :key="k">
              <dt>{{ k }}</dt>
              <dd>{{ v }}</dd>
            </template>
          </dl>

          <!-- The reference a clinic stamps on, at the foot of the sheet where
               one goes. `margin-top: auto` puts it on the last line of the
               page rather than under the last paragraph. -->
          <div class="sheetfoot">
            <span>{{ current.trademark }}<template
              v-if="current.indication_code"> · {{ current.indication_code }}</template></span>
            <span>Page 1 of 1</span>
          </div>
        </div>
      </article>
    </div>

    <!-- Vuestic's active marker is a sliding underline, which is the one thing
         a folder tab must not have; it is hidden and the open tab marked here. -->
    <VaTabs v-model="open" vertical class="tabs">
      <template #tabs>
        <!-- The patient alone. A drawer tab carries who the file is about; the
             preparation is on the letterhead inside it, twice. -->
        <VaTab
          v-for="(c, i) in CASES" :key="c.id" :name="i"
          :ref="el => (tabEls[i] = el?.$el)"
          :id="`tab-${i}`" aria-controls="casefile"
          :class="{ 'tab-on': i === open }"
          @keydown="e => tabKey(e, i)">{{ c.name }}</VaTab>
      </template>
    </VaTabs>

    <!-- Beside the folder, not under it: checking the file is something done
         to it rather than a page filed in it, and a sheet this tall would
         otherwise put the only button on the page a screen and a half down.
         Sticky, so it is still there once you have read to the bottom.
         Not answered on arrival either, since the evaluation is the thing
         being demonstrated and running it before anyone looks reads as a
         screenshot rather than a check. -->
    <div class="act">
      <VaButton :loading="checking(current)" @click="run(current)">Evaluate case</VaButton>
      <!-- The way back down once you have scrolled up to re-read the letter.
           Gone while a check is running: re-evaluating leaves the previous
           answer in `answers`, so this went on offering a verdict that was
           already being replaced. -->
      <p v-if="answers[current.id] && !checking(current)" class="toverdict">
        <a href="#verdict" @click.prevent="toVerdict">Read the verdict ↓</a>
      </p>
      <p class="hint">
        <a :href="handOver(current)">Open this case in the checker</a> to change it in the form.
      </p>
    </div>
  </div>

  <!-- Outside the folder, for the same reason the button is: this is not a
       page filed in the patient's record, it is what the tool makes of one.
       On the sheet it also pushed the letter past A4, because a page of JSON
       is not something a referral is ever a page shorter to carry. -->
  <section class="call indent" aria-labelledby="call-h">
    <h2 id="call-h" class="lbl first">API call</h2>
    <!-- Focusable because it scrolls: JSON cannot reflow, so on a phone the
         right-hand edge of the request is only reachable by scrolling this
         box, and Chromium gives an overflow container no focus of its own. -->
    <pre
      class="json" tabindex="0" role="region"
      aria-label="API request body"><code><span class="verb">POST</span> /check
{{ JSON.stringify(checkBody(current.trademark, current.case, current.indication_code), null, 2) }}</code></pre>
  </section>

  <!-- One sentence; `announcement` says which one and why. -->
  <p class="sr-only" role="status" aria-live="polite">{{ announcement }}</p>

  <div id="verdict" ref="verdict" class="verdict">
    <!-- One or the other, never both: re-evaluating a case leaves the previous
         answer in `answers` while `busy` is set, which showed a stale verdict
         with a progress bar running underneath it. -->
    <VaCard v-if="checking(current)" class="mb">
      <VaCardContent>
        <div class="lbl first" id="checking-h">Checking</div>
        <VaProgressBar indeterminate aria-labelledby="checking-h" />
      </VaCardContent>
    </VaCard>
    <template v-else>
      <Note v-if="answers[current.id]?.note" :note="answers[current.id].note" />
      <Result v-if="answers[current.id]?.result" :result="answers[current.id].result" />
    </template>
  </div>
</template>

<style scoped>
.head { margin-bottom: var(--s5); }

/* Folder, tabs and the one action, in a row. The tabs carry no gap because
   they are cut from the folder's own edge. */
/* The three numbers the whole page is laid out from. On both the folder and
   the block below it, so the sheet and the request share one left and right
   edge instead of being sized apart and drifting. */
.file, .call {
  /* The prose measure plus the margins a letter is typed with: within a few px
     of 210mm at this type size, so the column inside the sheet is the column
     the rest of the page is set to. */
  --sheet: calc(var(--measure) + 2 * var(--s7));
  /* An A4 folder is about 230mm across a 210mm sheet, so the stock shows by
     roughly 10mm a side -- 4.8% of the sheet, taken from the sheet's own width
     so the two stay in proportion at every viewport. */
  --stock: calc(var(--sheet) * 0.048);
  /* The folder is zoomed; everything sized to match it has to be too. */
  --shrink: .88;
  /* What the folder actually measures on screen, derived once. The request
     block below it is held to the same number, and deriving that number twice
     meant a change to the folder's box silently stopped the two lining up. */
  --frame: calc((var(--sheet) + 2 * var(--stock)) * var(--shrink));
}

.file {
  display: flex; align-items: flex-start; flex-wrap: wrap;
  margin-bottom: var(--s5);
}
/* The cut tabs, on the long edge. The label runs with the tab rather than
   across it, which is the whole reason a side tab is readable with the folder
   standing in a drawer. */
/* Tabs sized to the name on them, stacked near the top of the edge. Cut to a
   third of the edge each they stop reading as tabs and start reading as an
   index down the side of a binder. */
/* Flush with the folder's top edge. Dropped below it, the square top-right
   corner and the first tab left an L-shaped notch between them; aligned, the
   folder's top border and the tab's run as one line and the tab reads as cut
   from the edge rather than stuck onto it. */
.tabs { overflow: visible; flex: 0 0 auto; }
.tabs :deep(.va-tabs__container),
.tabs :deep(.va-tabs__wrapper),
.tabs :deep(.va-tabs__content) { overflow: visible; }
/* Vuestic insets the container by 3px for its slider. Left in, every tab
   starts 3px off the folder's edge -- which the closed ones were pulling back
   with a transform while the open one sat in a 2px channel of page showing
   between the stock and the tab cut from it. Zeroed here so both offsets below
   are measured from the edge itself. */
.tabs :deep(.va-tabs__container) { margin: 0 !important; }
/* No gap: the tabs are cut into the edge of one folder. The -1px closes the
   doubled border where two of them meet. */
.tabs :deep(.va-tabs__content) { gap: 0; }
.tabs :deep(.va-tabs__slider-wrapper) { display: none !important; }
.tabs :deep(.va-tab) {
  min-width: 0; height: auto;
  writing-mode: vertical-rl;
  /* About 12mm of protrusion against a 297mm edge, which is what a cut tab
     stands out by, and enough length each side of the name to read as cut
     stock rather than a label stuck on. */
  padding: var(--s5) var(--s4) var(--s5) var(--s3);
  background: var(--folder-back);
  /* No border, like the folder these are cut from. A closed tab is told apart
     by being a shade back and by the shadow the front cover casts on it, which
     is how it is told apart in a drawer too. */
  border: 0;
  border-radius: 0 7px 7px 0;
  color: var(--ink-2) !important;
  font-size: var(--t-sm); font-weight: 600; letter-spacing: 0;
  text-transform: none; opacity: 1;
  /* Behind the folder's front cover. */
  transform: translateX(-3px);
  margin-bottom: -1px;
}
/* The front cover casts onto a closed tab. The stock itself can only go a
   shade darker before it stops carrying the trademark, so the recession is
   drawn with a shadow rather than a colour. */
.tabs :deep(.va-tab:not(.tab-on)) {
  box-shadow: inset 7px 0 7px -7px rgb(60 44 10 / 40%);
}
.tabs :deep(.va-tab:hover) { background: var(--folder); color: var(--ink) !important; }
.tabs :deep(.va-tab.tab-on) {
  background: var(--folder);
  color: var(--ink) !important;
  transform: none;
  padding-left: var(--s2);
  box-shadow: 1px 0 2px rgb(60 44 10 / 10%);
  position: relative; z-index: 1;
}
.tabs :deep(.va-tab__content) { padding: 0; }

/* The folder itself: card stock with the sheet sitting inside it, a few
   millimetres of the folder showing on every side. */
.folder {
  background: var(--folder);
  /* No border at all. On the tab side it was a 1px line running between two
     pieces of what is meant to be one sheet of stock -- the open tab's box
     begins exactly where that border ends, so nothing could cover it -- and
     once that edge was gone the other three read as an outline drawn round a
     solid object. Manila against the page is already an edge. */
  border: 0;
  /* The fold is the left edge, so it stays square. The top right stays square
     too: that corner is where the tab cut begins, and rounding it away leaves
     the first tab sitting beside a notch instead of growing out of the edge.
     Only the bottom right is guillotined, at about 5mm. */
  border-radius: 2px 0 16px 2px;
  padding: var(--stock);
  margin-bottom: var(--s5);
  box-sizing: border-box;
  width: min(100%, calc(var(--frame) / var(--shrink)));
  flex: 0 1 auto;
  /* A fifth smaller, as one object. Shrinking --sheet alone would narrow the
     column without shortening the letter, so the sheet would just grow past
     A4 to fit the same text; zooming scales the type with the paper and the
     ratio holds by construction. */
  zoom: var(--shrink);
}
/* The sheet is typeset as a document, which is the part of the metaphor the
   folder cannot carry on its own: a grey label column in the UI face reads as
   a settings panel no matter what it is sitting in. The letter is set in a
   serif, the filing marks are not -- the same split a real letter has between
   what the clinic printed and what the typist wrote. */
.letterhead {
  display: flex; justify-content: space-between; align-items: baseline;
  gap: var(--s4); flex-wrap: wrap;
  padding-bottom: var(--s2); margin-bottom: var(--s4);
  border-bottom: 2px solid var(--ink);
}
.filed, .ref {
  font-size: var(--t-xs); font-weight: 600; letter-spacing: .12em;
  text-transform: uppercase; color: var(--ink-2);
}
.ref { font-variant-numeric: tabular-nums; letter-spacing: .08em; }
.who {
  font-family: var(--doc-serif);
  font-size: 1.45rem; font-weight: 600; letter-spacing: -.01em; line-height: 1.2;
  margin: 0 0 var(--s1); color: var(--ink);
}
.subject {
  font-family: var(--doc-serif);
  font-size: var(--t-md); line-height: 1.5; color: var(--ink-2);
  margin: 0 0 var(--s6); max-width: var(--measure);
}

/* The body of the letter. One column, headings over their paragraphs, which
   is the shape of every Arztbericht: the reader goes down it, they do not
   look things up in it. */
.letter { margin: 0; max-width: var(--measure); }
.letter dt {
  font-family: var(--doc-serif);
  font-size: var(--t-base); font-weight: 700; color: var(--ink);
  margin: var(--s5) 0 var(--s1);
}
.letter dt:first-of-type { margin-top: 0; }
.letter dd {
  margin: 0; font-family: var(--doc-serif);
  font-size: 1rem; line-height: 1.7; color: var(--ink);
}
/* The foot of the sheet: the filing reference and the page count, on the last
   line of the paper rather than under the last paragraph. */
.sheetfoot {
  margin-top: auto; padding-top: var(--s5);
  display: flex; justify-content: space-between; gap: var(--s4);
  font-size: var(--t-xs); letter-spacing: .08em; text-transform: uppercase;
  color: var(--ink-3); font-variant-numeric: tabular-nums;
}

/* The request, as a request. Held to the folder's width so the page has one
   left edge, and set in the UI's mono rather than the letter's serif, because
   nobody typed this -- it is what the tool made of what was typed. */
.call {
  max-width: var(--frame);
  margin-bottom: var(--s6);
}
.json {
  margin: 0; padding: var(--s4) var(--s5);
  background: var(--surface-2); border: 1px solid var(--rule); border-radius: 3px;
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, monospace;
  font-size: var(--t-sm); line-height: 1.55; color: var(--ink-2);
  overflow-x: auto; tab-size: 2;
}
.verb { font-weight: 700; color: var(--accent); }

/* The letter. A sheet is white in both themes' sense of white -- it is paper,
   not a surface -- and it casts the only shadow on this page, because that is
   what tells you it is lying on something rather than printed on it. */
.paper {
  background: var(--paper);
  border: 1px solid var(--paper-edge);
  border-radius: 2px;
  /* The only shadow on the page: everything else here is flat by the design's
     own rule, and this is what says the sheet is lying in something rather
     than printed on it. Warm rather than neutral black, because it falls on
     card stock and a grey shadow on manila reads as dirt. */
  box-shadow:
    0 1px 3px rgb(60 44 10 / 30%),
    0 18px 36px -12px rgb(60 44 10 / 62%);
  /* A4. `aspect-ratio` with auto height is a floor rather than a cap, so a
     short letter still fills a page and a long one runs over onto more of it
     instead of being clipped. */
  box-sizing: border-box;
  width: 100%;
  aspect-ratio: 210 / 297;
  display: block;
}
/* Letter margins. A column the full height of the sheet, so the foot of the
   page can sit at the foot of the page. */
.sheet {
  padding: var(--s7);
  height: 100%; box-sizing: border-box;
  display: flex; flex-direction: column;
}

/* Sticky, because the sheet is a page tall and the button is the only thing on
   this screen anyone has to press. */
/* A fixed column, and the folder takes what is left: sized by flex-grow it
   collapsed to under 100px and clipped the button it exists to hold. Its
   width plus the folder's plus the tabs' has to clear the column with room to
   spare -- at two pixels of headroom it wrapped under the folder instead. */
.act {
  flex: 0 0 10rem; align-self: flex-start;
  position: sticky; top: var(--s4);
  margin-left: var(--s4);
}
.act :deep(.va-button) { width: 100%; white-space: nowrap; }
.toverdict { margin: var(--s3) 0 0; font-size: var(--t-sm); font-weight: 500; }
/* A little air above the answer, so arriving at it does not land on the rule
   of the card it is scrolled to. */
.verdict { scroll-margin-top: var(--s5); }

.drug { font-weight: 600; color: var(--ink); }
.drug::after { content: " · "; font-weight: 400; color: var(--ink-3); }

.lbl.first { margin-top: 0; }
.hint { color: var(--ink-3); font-size: var(--t-sm); margin: var(--s3) 0 0; line-height: 1.5; }

/* Last in the file so it wins: these override `.act` and `.json` at the same
   specificity, and a media query carries no weight of its own. */

/* Below the width where the folder, its tabs and the action still fit on one
   line, the action drops under the folder rather than the sheet being squeezed
   off A4. The button scrolls to the verdict either way, so losing the sticky
   column costs nothing but the trip back up. */
@media (max-width: 980px) {
  .act {
    flex: 1 0 100%; position: static;
    margin: var(--s5) 0 0; display: flex; align-items: center;
    gap: var(--s4) var(--s5); flex-wrap: wrap;
  }
  .act :deep(.va-button) { width: auto; }
  .toverdict, .hint { margin-top: 0; }
}

/* On a phone the request is the one thing here that cannot reflow -- JSON wraps
   into nonsense -- so it keeps its own scroll and gives back the gutter. */
@media (max-width: 560px) {
  .json { padding: var(--s3); font-size: var(--t-xs); }
}
</style>
