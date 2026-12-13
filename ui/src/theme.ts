import { useEffect, useState } from "react";

// Validated dataviz palette (see skills/dataviz/references/palette.md). The dark
// column is the same hues re-stepped for the dark surface, not a flip.
export interface Palette {
  surface: string;
  text: string;
  textSecondary: string;
  grid: string;
  axis: string;
  series1: string; // blue  — actual / history / positive
  series2: string; // orange — predicted
  baseline: string; // violet — drift baseline overlay
  negative: string; // red — negative coefficient / down
  good: string; // green — up / beats benchmark
}

export const LIGHT: Palette = {
  surface: "#ffffff",
  text: "#191919",
  textSecondary: "#666666",
  grid: "#e7e7e7",
  axis: "#c2c2c2",
  series1: "#257de0",
  series2: "#f47230",
  baseline: "#6a4ce2",
  negative: "#ec4647",
  good: "#0aac23",
};

export const DARK: Palette = {
  surface: "#191919",
  text: "#efefef",
  textSecondary: "#9c9c9c",
  grid: "#303030",
  axis: "#474747",
  series1: "#338ced",
  series2: "#e76624",
  baseline: "#9887ef",
  negative: "#eb6263",
  good: "#0aac23",
};

export type ThemeMode = "light" | "dark" | "system";

function resolve(mode: ThemeMode): "light" | "dark" {
  if (mode === "system") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return mode;
}

export function useTheme() {
  const [mode, setMode] = useState<ThemeMode>(
    () => (localStorage.getItem("theme") as ThemeMode) || "system",
  );
  const [resolved, setResolved] = useState<"light" | "dark">(() => resolve(mode));

  useEffect(() => {
    localStorage.setItem("theme", mode);
    const apply = () => {
      const r = resolve(mode);
      setResolved(r);
      document.documentElement.setAttribute("data-theme", r);
    };
    apply();
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    if (mode === "system") {
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
  }, [mode]);

  return { mode, setMode, resolved, palette: resolved === "dark" ? DARK : LIGHT };
}
