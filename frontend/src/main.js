import { createApp } from "vue";
import { createVuestic } from "vuestic-ui";
import "vuestic-ui/css";
import App from "./App.vue";

// Vuestic's defaults are a SaaS blue. These are the page's own palette: one
// accent, a neutral ink ramp, and semantic colours muted far enough that a
// verdict pill does not shout over the nine kind colours it sits beside.
//
// Two presets rather than one set of variables, which is how Vuestic switches a
// theme: `applyPreset` swaps the whole block and every `var(--va-*)` follows.
// The page's own tokens in App.vue are plain CSS and do not, so the toggle
// there also writes `data-theme` onto the document and the dark block is keyed
// off that.
const colors = {
  presets: {
    light: {
      primary: "#1a4d7a",
      secondary: "#4a545f",
      success: "#0f6b3f",
      danger: "#b3261e",
      warning: "#9a6700",
      info: "#1a4d7a",
      backgroundPrimary: "#ffffff",
      backgroundSecondary: "#ffffff",
      backgroundElement: "#f5f6f8",
      backgroundBorder: "#e1e5ea",
      textPrimary: "#15181c",
      textInverted: "#ffffff",
    },
    // Lifted off the light values rather than inverted: these are pill fills
    // carrying white text, so each one is only brightened as far as it can go
    // while a verdict still reads white-on-colour at 11px.
    dark: {
      primary: "#2a6ea8",
      secondary: "#8793a1",
      success: "#1d8a55",
      danger: "#d3443a",
      warning: "#b8841a",
      info: "#2a6ea8",
      backgroundPrimary: "#111827",
      backgroundSecondary: "#111827",
      backgroundElement: "#0f172a",
      backgroundBorder: "#273041",
      textPrimary: "#e8ecf1",
      textInverted: "#0b1220",
    },
  },
  // Set before mount by the inline script in index.html, so the first paint is
  // already the right theme instead of a white flash.
  currentPresetName: document.documentElement.dataset.theme || "light",
};

createApp(App).use(createVuestic({ config: { colors } })).mount("#app");
