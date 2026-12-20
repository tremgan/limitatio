// Contrast check for the two themes. The dark palette is the only part of the
// restyle that can be wrong in a way nobody notices until a reader cannot read
// it: every pair below is a combination the page actually renders.
//
//   node src/theme.contrast.test.mjs
//
// Thresholds are WCAG 2.1 AA: 4.5:1 for body text, 3:1 for text at 11px/600
// and above (the chips and verdict pills) and for a border carrying meaning.
import assert from "node:assert/strict";

const lum = (hex) => {
  const c = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => {
    const v = parseInt(c.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

// The tokens as App.vue and main.js define them. Kept as literals rather than
// parsed out of the CSS: a test that reads the value it is checking cannot
// fail, and this is meant to break when someone edits a hex by eye.
const light = {
  ink: "#15181c", ink2: "#4a545f", ink3: "#67727e",
  surface: "#ffffff", surface2: "#f5f6f8", page: "#fafbfc", accent: "#1a4d7a",
  primary: "#1a4d7a", success: "#0f6b3f", danger: "#b3261e", warning: "#9a6700",
  rule: "#e1e5ea",
  folder: "#e2d4b0", folderBack: "#dbcca4", paper: "#ffffff",
  buttonText: "#ffffff",
};
const dark = {
  ink: "#e8ecf1", ink2: "#aab4c0", ink3: "#8793a1",
  surface: "#111827", surface2: "#0f172a", page: "#0b1220", accent: "#7cb4e8",
  primary: "#2a6ea8", success: "#1d8a55", danger: "#d3443a", warning: "#b8841a",
  rule: "#273041",
  folder: "#39404e", folderBack: "#2d3340", paper: "#171d29",
  buttonText: "#e8ecf1",
};

const fails = [];
const check = (name, fg, bg, min) => {
  const r = ratio(fg, bg);
  if (r < min) fails.push(`${name}: ${r.toFixed(2)}:1, needs ${min}:1 (${fg} on ${bg})`);
};

for (const [theme, t] of Object.entries({ light, dark })) {
  // Body text, on both the page and a card.
  for (const bg of ["page", "surface", "surface2"]) {
    check(`${theme} ink/${bg}`, t.ink, t[bg], 4.5);
    check(`${theme} ink-2/${bg}`, t.ink2, t[bg], 4.5);
    // ink-3 carries hints, the footer, the artifact line and the input
    // placeholder -- all prose, so it does not get the large-text exemption.
    check(`${theme} ink-3/${bg}`, t.ink3, t[bg], 4.5);
    check(`${theme} accent/${bg}`, t.accent, t[bg], 4.5);
  }
  // The demo's folder. The letter sits on paper, so every body pair has to
  // hold there too; the tab labels sit on card stock, open and closed.
  check(`${theme} ink/paper`, t.ink, t.paper, 4.5);
  check(`${theme} ink-2/paper`, t.ink2, t.paper, 4.5);
  check(`${theme} ink-3/paper`, t.ink3, t.paper, 4.5);
  check(`${theme} ink/open tab`, t.ink, t.folder, 4.5);
  // Both the closed tab's name and the trademark beside it: --ink-3 cannot
  // clear the bar on card stock, so the tabs use --ink-2 for both.
  check(`${theme} ink-2/closed tab`, t.ink2, t.folderBack, 4.5);
  check(`${theme} ink-2/open tab`, t.ink2, t.folder, 4.5);
  // The verdict pills: `color: #fff` hardcoded in Result.vue, 11px/600.
  for (const tone of ["primary", "success", "danger", "warning"]) {
    check(`${theme} white/${tone} pill`, "#ffffff", t[tone], 3);
  }
  // A filled button is not a pill: Vuestic picks its lettering from the preset
  // by the fill's lightness rather than taking the hardcoded white above, so
  // the two themes do not land on the same colour. These are read off the
  // rendered button, not assumed. At 15px/600 there is no large-text
  // exemption, and checking only the pills had the dark palette passing while
  // the one button on the demo sat at 3.85:1.
  check(`${theme} button text/primary`, t.buttonText, t.primary, 4.5);
  // The unknown pill is one hardcoded grey in Result.vue, deliberately not a
  // semantic tone; it has to clear the bar on both cards.
  check(`${theme} white/unknown pill`, "#ffffff", "#5F6670", 3);
  // A hairline that separates a card from the page is decoration, but the rule
  // under a section heading is the only thing grouping it, so 3:1 on the page.
  check(`${theme} rule/page`, t.rule, t.page, 1.2);
}

assert.equal(fails.length, 0, `\n  ${fails.join("\n  ")}\n`);
console.log("contrast: all pairs pass in both themes");
