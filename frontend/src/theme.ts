import { useSyncExternalStore } from "react";

/** Light or dark, shared by every screen (including the ones before sign-in) and remembered on this PC. */
const KEY = "hrag.theme";
const listeners = new Set<() => void>();
let dark = false;
try { dark = localStorage.getItem(KEY) === "dark"; } catch { /* storage unavailable: start light */ }
const apply = () => document.documentElement.classList.toggle("dark", dark);
apply();

export const toggleTheme = () => {
  dark = !dark;
  try { localStorage.setItem(KEY, dark ? "dark" : "light"); } catch { /* not remembered */ }
  apply();
  listeners.forEach(f => f());
};
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
export const useDark = () => useSyncExternalStore(subscribe, () => dark);
