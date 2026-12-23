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

// Abojani brand theme (default): a clean light surface with the brand olive/lime
// green as the accent and a slate-navy ink, inspired by abojani.com. Chart series
// stay the CVD-validated hues (blue/orange/violet); only the chrome, the "up"
// green and the grid take the brand colors.
export const BRAND: Palette = {
  surface: "#ffffff",
  text: "#283d47", // brand slate-navy
  textSecondary: "#5f7079",
  grid: "#e8ecdf", // green-tinted gridlines
  axis: "#cdd6bf",
  series1: "#257de0", // validated — actual / history
  series2: "#f47230", // validated — predicted (AI)
  baseline: "#6a4ce2", // validated — benchmark overlay
  negative: "#cf2e2e", // brand red — down
  good: "#4e7d1c", // brand olive-green — up (darkened for contrast on white)
};

// Indigo theme (default): dark charcoal surfaces with a vivid purple accent
// (#7d2dff), inspired by the techconsumerjournal reference. Chart series are the
// CVD-validated dark hues (blue/orange/violet), checked against this surface.
export const INDIGO: Palette = {
  surface: "#272433", // card surface (dark, faint purple)
  text: "#f4f4f8",
  textSecondary: "#a7a3b8",
  grid: "#332f42",
  axis: "#4a4560",
  series1: "#338ced", // validated — actual / history
  series2: "#e76624", // validated — predicted (AI)
  baseline: "#9887ef", // validated — benchmark overlay
  negative: "#f16d6d", // down (dark surface)
  good: "#3ecf8e", // up (dark surface)
};

export type ThemeMode = "indigo" | "brand" | "light" | "dark" | "system";
type Resolved = "indigo" | "brand" | "light" | "dark";

function resolve(mode: ThemeMode): Resolved {
  if (mode === "system") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return mode;
}

const PALETTES: Record<Resolved, Palette> = { indigo: INDIGO, brand: BRAND, light: LIGHT, dark: DARK };
// Bumped from "theme" so the new indigo default reaches existing visitors once
// (their old saved value under "theme" is ignored).
const STORE_KEY = "abojani-theme";

export function useTheme() {
  const [mode, setModeState] = useState<ThemeMode>(
    // Default to the indigo theme; a returning user's explicit choice still wins.
    () => (localStorage.getItem(STORE_KEY) as ThemeMode) || "indigo",
  );
  const [resolved, setResolved] = useState<Resolved>(() => resolve(mode));

  // Persist only an explicit user choice, so the code default always wins until
  // the user actually picks a theme (and changing the default later just works).
  const setMode = (m: ThemeMode) => {
    localStorage.setItem(STORE_KEY, m);
    setModeState(m);
  };

  useEffect(() => {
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

  return { mode, setMode, resolved, palette: PALETTES[resolved] };
}
