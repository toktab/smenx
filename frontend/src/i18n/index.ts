import { useCallback } from "react";
import en from "./en.json";
import ka from "./ka.json";
import { useSettings, type Lang } from "../stores/settingsStore";

type Dict = Record<string, string>;
const dicts: Record<Lang, Dict> = { en, ka };

export type TKey = keyof typeof en;

export function translate(lang: Lang, key: TKey, vars?: Record<string, string | number>): string {
  let s = dicts[lang]?.[key] ?? (en as Dict)[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v));
  return s;
}

export function useT() {
  const lang = useSettings((s) => s.language);
  return useCallback((key: TKey, vars?: Record<string, string | number>) => translate(lang, key, vars), [lang]);
}

export function tNow(key: TKey, vars?: Record<string, string | number>) {
  return translate(useSettings.getState().language, key, vars);
}
