import forms from "@tailwindcss/forms";

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["Plus Jakarta Sans", "system-ui", "sans-serif"],
        display: ["Outfit", "Plus Jakarta Sans", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
        ar: ["Noto Sans Arabic", "Plus Jakarta Sans", "sans-serif"],
      },
      colors: {
        bg:        "var(--color-bg)",
        surface:   "var(--color-surface)",
        elevated:  "var(--color-elevated)",
        border:    "var(--color-border)",
        text:      "var(--color-text)",
        muted:     "var(--color-text-muted)",
        primary:   "var(--color-primary)",
        primaryFg: "var(--color-primary-fg)",
        accent:    "var(--color-accent)",
        success:   "var(--color-success)",
        warning:   "var(--color-warning)",
        danger:    "var(--color-danger)",
        critical:  "var(--color-critical)",
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(255,255,255,0.04), 0 8px 32px rgba(0,0,0,0.32)",
      },
    },
  },
  plugins: [forms({ strategy: "base" })],
};
