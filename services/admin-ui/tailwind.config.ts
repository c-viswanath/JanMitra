import type { Config } from "tailwindcss";
import animate from "tailwindcss-animate";

const config: Config = {
  darkMode: "class",
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Backgrounds — three elevation levels
        "bg-base": "var(--bg-base)",
        "bg-surface": "var(--bg-surface)",
        "bg-elevated": "var(--bg-elevated)",
        // Borders
        border: "var(--border)",
        "border-soft": "var(--border-soft)",
        // Text
        "text-primary": "var(--text-primary)",
        "text-secondary": "var(--text-secondary)",
        "text-muted": "var(--text-muted)",
        // Accent — saffron-burnt, use sparingly
        accent: "var(--accent)",
        "accent-hover": "var(--accent-hover)",
        "accent-fg": "var(--accent-fg)",
        "accent-soft": "var(--accent-soft)",
        // Semantic status
        "status-ok": "var(--status-ok)",
        "status-warn": "var(--status-warn)",
        "status-error": "var(--status-error)",
        "status-info": "var(--status-info)",
        // Mono surfaces
        "mono-bg": "var(--mono-bg)",
        "mono-fg": "var(--mono-fg)",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        mono: ["var(--font-jetbrains-mono)", "SF Mono", "monospace"],
      },
      fontSize: {
        h1: ["24px", { lineHeight: "1.2", fontWeight: "600", letterSpacing: "-0.02em" }],
        h2: ["18px", { lineHeight: "1.3", fontWeight: "600", letterSpacing: "-0.01em" }],
        h3: ["14px", { lineHeight: "1.4", fontWeight: "600", letterSpacing: "0.04em" }],
        body: ["14px", { lineHeight: "1.5", fontWeight: "400" }],
        small: ["12px", { lineHeight: "1.5", fontWeight: "400" }],
        mono: ["13px", { lineHeight: "1.4", fontWeight: "400" }],
        // nano — 11px/400 — status badges, mono IDs, kbd hints, tooltips (§3.2 extension)
        nano: ["11px", { lineHeight: "1.4", fontWeight: "400" }],
      },
      spacing: {
        // Canonical scale: 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64
        1: "4px",
        2: "8px",
        3: "12px",
        4: "16px",
        6: "24px",
        8: "32px",
        12: "48px",
        16: "64px",
      },
      borderRadius: {
        sm: "4px",
        md: "6px",
        lg: "8px",
        full: "9999px",
      },
      transitionDuration: {
        hover: "80ms",
        drawer: "200ms",
        modal: "150ms",
        skeleton: "1400ms",
        row: "120ms",
      },
      transitionTimingFunction: {
        drawer: "cubic-bezier(0.32, 0.72, 0, 1)",
        modal: "cubic-bezier(0.32, 0.72, 0, 1)",
      },
      boxShadow: {
        // No shadows in dark mode; use border for separation
        none: "none",
      },
      animation: {
        "skeleton-pulse": "pulse 1.4s ease-in-out infinite",
        "row-appear": "row-appear 120ms ease-out",
      },
      keyframes: {
        "row-appear": {
          "0%": { opacity: "0", transform: "translateY(-4px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
    },
  },
  plugins: [animate],
};

export default config;
