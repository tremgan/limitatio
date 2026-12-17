import { createApp } from "vue";
import { createVuestic } from "vuestic-ui";
import "vuestic-ui/css";
import App from "./App.vue";

// Vuestic's defaults are a SaaS blue. These are the page's own palette: one
// accent, a neutral ink ramp, and semantic colours muted far enough that a
// verdict pill does not shout over the nine kind colours it sits beside.
const colors = {
  variables: {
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
};

createApp(App).use(createVuestic({ config: { colors } })).mount("#app");
