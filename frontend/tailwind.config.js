export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ['"Segoe UI Variable"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"] },
      colors: {
        brand: { 50: "#eef2ff", 100: "#e0e7ff", 200: "#c7d2fe", 300: "#a5b4fc", 400: "#818cf8", 500: "#6366f1", 600: "#4f46e5", 700: "#4338ca", 800: "#3730a3", 900: "#312e81" },
        ink: { 900: "#0b1020", 800: "#111832", 700: "#1a2347" },
      },
      boxShadow: { soft: "0 1px 2px rgba(16,24,40,.04), 0 4px 16px rgba(16,24,40,.06)", lift: "0 8px 30px rgba(79,70,229,.18)" },
      keyframes: {
        fadeUp: { "0%": { opacity: 0, transform: "translateY(6px)" }, "100%": { opacity: 1, transform: "none" } },
        blink: { "0%,80%,100%": { opacity: 0.25 }, "40%": { opacity: 1 } },
      },
      animation: { fadeUp: "fadeUp .25s ease-out both", blink: "blink 1.2s infinite both" },
    },
  },
  plugins: [],
};
