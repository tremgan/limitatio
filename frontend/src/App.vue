<script setup>
import { ref, onMounted, provide } from "vue";
import { useColors } from "vuestic-ui";
import Check from "./Check.vue";
import Demo from "./Demo.vue";
import { API } from "./api.js";

// Two pages, no router. nginx answers / and /demo with the same document and
// the client picks from `location.pathname`, so plain links and a full load
// are what it already does -- and a routing dependency would buy navigation
// this site does not have.
const onDemo = location.pathname.startsWith("/demo");
const health = ref(null);
provide("health", health);

// The theme this load started in was decided before paint by the script in
// index.html; read it back rather than ask the storage a second time.
const { applyPreset } = useColors();
const theme = ref(document.documentElement.dataset.theme || "light");

function flipTheme() {
  theme.value = theme.value === "dark" ? "light" : "dark";
  // Vuestic's variables and the page's own tokens are two systems: the preset
  // moves every `var(--va-*)`, the attribute moves everything in `:root` here.
  applyPreset(theme.value);
  document.documentElement.dataset.theme = theme.value;
  try { localStorage.setItem("theme", theme.value); } catch (e) { /* private window */ }
}

onMounted(async () => {
  health.value = await fetch(`${API}/healthz`).then(r => r.json()).catch(() => null);
});
</script>

<template>
  <VaLayout>
    <template #top>
      <VaNavbar color="backgroundPrimary" class="mast">
        <template #left>
          <VaNavbarItem class="title">limitatio</VaNavbarItem>
          <!-- What limitatio is, on both pages. Which page you are on is
               already said by the heading and by the link opposite, and this
               said it a third time by going quiet to "demo". -->
          <VaNavbarItem class="subtitle">Swiss drug coverage checker</VaNavbarItem>
        </template>
        <template #right>
          <VaNavbarItem>
            <a class="navlink" :href="onDemo ? '/' : '/demo'">
              {{ onDemo ? "Check your own case" : "See the demo" }}
            </a>
          </VaNavbarItem>
          <VaNavbarItem>
            <button
              class="themer" type="button" @click="flipTheme"
              :aria-label="`Switch to the ${theme === 'dark' ? 'light' : 'dark'} theme`">
              <span aria-hidden="true">{{ theme === "dark" ? "☀" : "☾" }}</span>
            </button>
          </VaNavbarItem>
        </template>
      </VaNavbar>
    </template>

    <template #content>
      <main class="wrap">
        <Demo v-if="onDemo" />
        <Check v-else />
      </main>

      <!-- Outside `main`, which is what makes it a `contentinfo` landmark: a
           `footer` nested in main is just a div as far as landmark navigation
           goes, so its links were unreachable that way. -->
      <footer class="wrap foot-wrap">
        <div class="foot indent">
          <span v-if="onDemo"><a href="/">Check your own case</a></span>
          <span v-else>
            Compiled from the BAG
            <a href="https://epl.bag.admin.ch/" target="_blank" rel="noopener">ePL</a> open API
          </span>
          <span>
            <a href="https://github.com/tremgan/limitatio" target="_blank" rel="noopener">
              Source</a>
          </span>
        </div>
      </footer>
    </template>
  </VaLayout>
</template>

<style>
/* One accent, one neutral ramp, a modular type scale and a 4px spacing scale,
   so nothing on this page is sized by eye. Hierarchy comes from size and
   weight; colour is reserved for the nine condition kinds and the verdicts,
   which are the only things here that mean something by being coloured. */
:root {
  --ink:       #15181c;
  --ink-2:     #4a545f;
  --ink-3:     #67727e;
  --rule:      #e1e5ea;
  --rule-soft: #eef0f3;
  --surface:   #ffffff;
  --surface-2: #f5f6f8;
  --page:      #fafbfc;
  --accent:    #1a4d7a;

  /* What a tint is mixed into and what tinted lettering is mixed toward. The
     kind colours and the verdict tones are one palette in both themes -- a
     condition does not change meaning in the dark -- so only these two
     anchors and the tint strength flip, rather than nine colours twice. */
  --tint-bg:   #ffffff;
  --tint-fg:   #000000;
  --mark-tint: 14%;

  /* The demo is three case files, so it is drawn as one: a manila folder with
     a cut tab per patient and the letter on a sheet inside it. Only this page
     uses them, but they live here because the dark values have to be written
     against the same ramp as everything else. */
  --folder:      #e2d4b0;
  /* A closed tab is only a shade behind the open one: card stock this
     saturated cannot go darker and still carry the trademark beside the
     patient's name. The 3px it sits lower does the rest of the work. */
  --folder-back: #dbcca4;
  --paper:       #ffffff;
  --paper-edge:  #ddd7c6;

  --s1: 4px;  --s2: 8px;  --s3: 12px; --s4: 16px;
  --s5: 24px; --s6: 32px; --s7: 48px; --s8: 64px;

  --t-xs:   .6875rem;   /* 11px: labels, legend, chips */
  --t-sm:   .8125rem;   /* 13px: hints, meta, footer */
  --t-base: .9375rem;   /* 15px: body */
  --t-md:   1.0625rem;  /* 17px: standfirst */
  --t-lg:   1.1875rem;  /* 19px: card titles */
  --t-xl:   1.5rem;     /* 24px: page title */

  /* One narrow column, in rem. `ch` resolves against each element's own
     font-size, so the same token rendered at three widths and gave the page
     six right edges; 36rem is about 61 characters at the body size and holds
     the 13px, 15px and 17px blocks to a single edge. */
  --measure: 36rem;

  --va-font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
  /* The letter on the demo's sheet, and nothing else. A document voice against
     the UI's: system faces only, since the page already pays for one webfont
     and a letter does not need a second. */
  --doc-serif: ui-serif, Georgia, "Iowan Old Style", "Times New Roman", serif;
}

/* Keyed off the attribute index.html sets before paint, never off the media
   query alone: the toggle has to be able to disagree with the system. The ramp
   is the light one read upwards, on two near-blacks rather than one, so a card
   still separates from the page without a shadow. */
:root[data-theme="dark"] {
  --ink:       #e8ecf1;
  --ink-2:     #aab4c0;
  --ink-3:     #8793a1;
  --rule:      #273041;
  --rule-soft: #1b2230;
  --surface:   #111827;
  --surface-2: #0f172a;
  --page:      #0b1220;
  /* The accent goes lighter here than `primary` does. A link is text with
     the page behind it and no fill of its own, so the navy that carries white
     lettering on a button measures 2.1:1 as a link on this page. */
  --accent:    #7cb4e8;

  --tint-bg:   #111827;
  --tint-fg:   #ffffff;
  /* 14% of a 600-level hue vanishes against a near-black card. */
  --mark-tint: 26%;

  /* Grey card stock in the dark. At this value the warm hue reads as a brown
     smear against a cool slate page, so the folder keeps only its lightness
     and sits in the page's own neutral. */
  --folder:      #39404e;
  --folder-back: #2d3340;
  --paper:       #171d29;
  --paper-edge:  #2c3444;

  color-scheme: dark;
}

html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--page);
  color: var(--ink);
  font-family: var(--va-font-family);
  font-size: var(--t-base);
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration-thickness: 1px; text-underline-offset: 2px; }
input::placeholder, textarea::placeholder { color: var(--ink-3) !important; opacity: 1 !important; }
:root { --va-input-placeholder-text-color: var(--ink-3); }

.wrap { max-width: 940px; margin: 0 auto; padding: var(--s7) var(--s5) var(--s8); }
/* The footer carries the column's width. Its vertical padding belongs to
   the content above, so it is dropped here. */
.foot-wrap { padding-top: 0; padding-bottom: var(--s7); }

/* Masthead: a hairline rule rather than a shadow. */
.mast { border-bottom: 1px solid var(--rule); box-shadow: none !important; }
.title {
  font-weight: 700; font-size: var(--t-md); letter-spacing: -.015em; color: var(--ink);
}
.subtitle {
  color: var(--ink-3); font-size: var(--t-sm); margin-left: var(--s3);
  padding-left: var(--s3); border-left: 1px solid var(--rule);
}
.navlink { font-size: var(--t-sm); font-weight: 500; text-decoration: none; }
.navlink:hover { text-decoration: underline; }

/* A plain button. This is a 20px glyph in the masthead, and Vuestic's
   smallest button still carries a 32px box and a hover fill. */
.themer {
  display: grid; place-items: center;
  width: 28px; height: 28px; margin-left: var(--s3); padding: 0;
  background: none; border: 1px solid transparent; border-radius: 3px;
  color: var(--ink-3); font-size: 15px; line-height: 1; cursor: pointer;
}
.themer:hover { color: var(--ink); border-color: var(--rule); }
.themer:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }

/* Page title and standfirst: the one place size alone carries the hierarchy. */
.page-title {
  font-size: var(--t-xl); font-weight: 600; letter-spacing: -.02em; line-height: 1.2;
  margin: 0 0 var(--s3); max-width: var(--measure); color: var(--ink);
  text-wrap: balance;
}
.big-sub {
  font-size: var(--t-md); line-height: 1.6; color: var(--ink-2);
  margin: 0 0 var(--s5); max-width: var(--measure);
}
.big-sub b { color: var(--ink); font-weight: 600; }

/* Section label: 11px, letterspaced, above the thing it names. The old sizes
   had these larger than the body they introduced. */
.lbl {
  font-size: var(--t-xs); font-weight: 600; letter-spacing: .09em;
  text-transform: uppercase; color: var(--ink-3);
  margin: var(--s5) 0 var(--s2);
}

/* The card border plus the card padding: what the text inside a card is
   indented by, so the page has one prose column rather than two 25px apart. */
.indent { margin-left: calc(var(--s5) + 1px); margin-right: calc(var(--s5) + 1px); }
/* Named for a screen reader, out of the flow for everyone else. */
.sr-only {
  position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0;
  overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;
}
.panel {
  margin-left: 0 !important; margin-right: 0 !important;
  padding-left: 22px !important;
  max-width: calc(var(--measure) + var(--s5) + 1px);
}

.foot {
  display: flex; flex-wrap: wrap; gap: var(--s3) var(--s5);
  margin-top: var(--s7); padding-top: var(--s4);
  border-top: 1px solid var(--rule);
  color: var(--ink-3); font-size: var(--t-sm);
}

.mb { margin-bottom: var(--s5); }
.mt { margin-top: var(--s4); }

/* Cards are paper on a tinted page: a hairline, no shadow, no rounded-SaaS. */
.va-card {
  box-shadow: none !important; border: 1px solid var(--rule);
  border-radius: 4px; background: var(--surface);
}
.va-card__content { padding: var(--s5) !important; }
/* Vuestic ships card titles as small grey uppercase, which inverts the
   hierarchy against the body underneath. They are headings here. */
.va-card__title {
  display: flex; align-items: baseline; gap: var(--s3); flex-wrap: wrap;
  text-transform: none !important; letter-spacing: -.01em !important;
  font-size: var(--t-lg) !important; font-weight: 600 !important;
  color: var(--ink) !important; opacity: 1 !important;
  padding: var(--s5) var(--s5) 0 !important; min-height: 0 !important;
}
.step {
  display: flex; align-items: baseline; gap: var(--s3); margin: 0;
  font-size: var(--t-lg); font-weight: 600; letter-spacing: -.01em; color: var(--ink);
}
.sec-num {
  flex: 0 0 auto; white-space: nowrap;
  font-size: var(--t-sm); font-weight: 600; color: var(--accent);
  font-variant-numeric: tabular-nums; letter-spacing: .04em;
}
.sec-num + span { flex: 1 1 0; min-width: 0; }

/* Form labels, same correction: Vuestic makes them bold blue uppercase, which
   reads louder than the value typed into the field. */
.va-input-label {
  text-transform: none !important; letter-spacing: 0 !important;
  font-size: var(--t-sm) !important; font-weight: 500 !important;
  color: var(--ink-2) !important;
}
.va-input-wrapper__field { border-radius: 3px !important; }
.va-button { border-radius: 3px; font-weight: 600; letter-spacing: 0; }

/* Banners: a tinted panel with a rule down the side, not a filled slab. The
   tone comes in as `--tone` from whichever verdict is being reported, because
   Vuestic writes its own colour onto the content inline. */
.banner {
  --tone: var(--va-warning);
  border-radius: 0 3px 3px 0 !important;
  border: 1px solid color-mix(in srgb, var(--tone) 26%, var(--tint-bg)) !important;
  border-left: 3px solid var(--tone) !important;
  background: color-mix(in srgb, var(--tone) 7%, var(--tint-bg)) !important;
  font-size: var(--t-base); line-height: 1.6;
  /* Three longhands rather than the shorthand. `.panel` owns the left padding,
     which is what lands this text on the same column as everything else on the
     page, and a shorthand declared after it reset that to 16px. */
  padding-top: var(--s4) !important;
  padding-right: var(--s4) !important;
  padding-bottom: var(--s4) !important;
  /* Vuestic centres an alert with `margin: y auto`, which puts a banner held
     to the measure in the middle of the column. */
  margin-left: 0 !important; margin-right: 0 !important;
}
.banner .va-alert__content { color: var(--ink) !important; }
.banner b, .banner strong { color: inherit; font-weight: 600; }

details > summary {
  cursor: pointer; font-size: var(--t-base); font-weight: 500; color: var(--accent);
  padding: var(--s1) 0;
}
details > summary::marker { color: var(--ink-3); }

/* The tint is the kind, the underline is the outcome: a reader sees what the
   clause was taken to be and how it was answered without a legend. */
.prose { line-height: 1.75; white-space: pre-wrap; max-width: var(--measure); }
.prose.small { font-size: var(--t-sm); color: var(--ink-3); }
mark {
  background: color-mix(in srgb, var(--kind) var(--mark-tint), transparent);
  color: inherit; padding: .1em .15em; border-radius: 2px;
  border-bottom: 2px solid var(--kind); cursor: help;
}
mark:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
mark.is-violated { border-bottom-style: double; border-bottom-width: 4px; }
mark.is-unknown  { border-bottom-style: dotted; }
.conds { list-style: none; padding: 0; margin: var(--s4) 0 0; }
.conds li { display: flex; align-items: center; gap: var(--s2); padding: var(--s1) 0; flex-wrap: wrap; }
.conds .va-chip { color: #fff; }
.decoded { flex: 1; min-width: 12rem; }

@media (max-width: 720px) {
  .wrap { padding: var(--s5) var(--s4) var(--s7); }
  .page-title { font-size: 1.3rem; }
  .big-sub { font-size: var(--t-base); }
  .foot { gap: var(--s3) var(--s5); }
  /* Two rows rather than a squeezed one: the wordmark and its descriptor take
     the first, the link and the theme toggle the second. */
  .mast, .mast .va-navbar__content {
    height: auto !important; min-height: 0 !important;
    flex-wrap: wrap; row-gap: var(--s2);
    padding-top: var(--s3); padding-bottom: var(--s3);
  }
  .mast .va-navbar__right {
    flex: 1 0 100%; justify-content: flex-start; gap: var(--s4); flex-wrap: wrap;
  }
}
@media (max-width: 480px) {
  .subtitle { display: none; }
}
</style>
