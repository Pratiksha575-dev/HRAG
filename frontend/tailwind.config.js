// Colours, fonts and corners are CSS variables (src/index.css), so one class list serves both themes:
// light = institutional (navy, off-white, gold rule, serif headings), dark = console (slate, green, monospace details).
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;
const scale = (prefix, steps) => Object.fromEntries(steps.map((n) => [n, v(`${prefix}-${n}`)]));

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    borderRadius: { none: "0", sm: "2px", DEFAULT: "3px", md: "3px", lg: "3px", xl: "4px", "2xl": "6px", full: "9999px" },
    extend: {
      screens: {
        "3xl": "1800px",
        fit: { raw: "(min-width: 1024px) and (min-height: 600px)" },     // room to show the dashboard without scrolling
        tall: { raw: "(min-height: 860px)" },
      },
      fontFamily: {
        sans: ['"Segoe UI Variable"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"],
        display: ["var(--font-display)"],
        brandmark: ["var(--font-mark)"],
        mono: ["Consolas", '"Cascadia Mono"', "monospace"],
      },
      colors: {
        slate: scale("sl", [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]),
        brand: scale("br", [50, 100, 200, 300, 400, 500, 600, 700, 800, 900]),
        ink: scale("ink", [900, 800, 700]),
        surface: v("surface"),
        onbrand: v("on-brand"),
        mark: v("mark"),
      },
      keyframes: {
        fadeUp: { "0%": { opacity: 0, transform: "translateY(4px)" }, "100%": { opacity: 1, transform: "none" } },
        blink: { "0%,80%,100%": { opacity: 0.25 }, "40%": { opacity: 1 } },
        slideIn: { "0%": { transform: "translateX(24px)", opacity: 0 }, "100%": { transform: "none", opacity: 1 } },
      },
      animation: { fadeUp: "fadeUp .18s ease-out both", blink: "blink 1.2s infinite both", slideIn: "slideIn .2s ease-out both" },
    },
  },
  plugins: [],
};
