const v = (n) => `rgb(var(--sl-${n}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ['"Segoe UI Variable"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"] },
      colors: {
        // the slate scale and the card surface are CSS variables, so the whole UI re-themes (light / dark)
        slate: { 50: v(50), 100: v(100), 200: v(200), 300: v(300), 400: v(400), 500: v(500), 600: v(600), 700: v(700), 800: v(800), 900: v(900), 950: v(950) },
        surface: "rgb(var(--surface) / <alpha-value>)",
        brand: { 50: "#eef2ff", 100: "#e0e7ff", 200: "#c7d2fe", 300: "#a5b4fc", 400: "#818cf8", 500: "#6366f1", 600: "#4f46e5", 700: "#4338ca", 800: "#3730a3", 900: "#312e81" },
        ink: { 900: "#0b1020", 800: "#111832", 700: "#1a2347" },
      },
      boxShadow: { soft: "0 1px 2px rgba(30,27,75,.05), 0 6px 20px rgba(67,56,202,.08)", lift: "0 8px 30px rgba(79,70,229,.25)" },
      keyframes: {
        fadeUp: { "0%": { opacity: 0, transform: "translateY(6px)" }, "100%": { opacity: 1, transform: "none" } },
        blink: { "0%,80%,100%": { opacity: 0.25 }, "40%": { opacity: 1 } },
        slideIn: { "0%": { transform: "translateX(24px)", opacity: 0 }, "100%": { transform: "none", opacity: 1 } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
      },
      animation: { fadeUp: "fadeUp .25s ease-out both", blink: "blink 1.2s infinite both", slideIn: "slideIn .22s ease-out both", shimmer: "shimmer 2.2s linear infinite" },
    },
  },
  plugins: [],
};
