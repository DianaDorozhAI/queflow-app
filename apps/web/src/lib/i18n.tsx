/**
 * Lightweight i18n for QueviFlow — no external i18n library.
 *
 * Exports:
 *  - LanguageProvider  — wraps the app; reads/persists locale from localStorage
 *  - useT()            — returns t(key, vars?) translation function
 *  - useLang()         — returns { lang, setLang }
 *  - LangSwitcher      — a compact RU/EN toggle button for the top bar
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import en, { type TranslationKey } from "../locales/en";
import ru from "../locales/ru";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type Locale = "ru" | "en";

type Vars = Record<string, string | number>;

// Both dictionaries share the same shape; ru might lag during development
// so we type it loosely to avoid strict-mode errors on missing keys.
const dictionaries: Record<Locale, Record<string, string>> = { en, ru };

// ---------------------------------------------------------------------------
// Locale detection
// ---------------------------------------------------------------------------

const LS_KEY = "queflow_lang";

function detectLocale(): Locale {
  const stored = localStorage.getItem(LS_KEY);
  if (stored === "ru" || stored === "en") return stored;
  // RIQ is a Russian-first product → default to RU (not EN) for new sessions.
  // The EN option stays available via the header toggle (persists in LS_KEY).
  return "ru";
}

// ---------------------------------------------------------------------------
// Context
// ---------------------------------------------------------------------------

interface LangCtx {
  lang: Locale;
  setLang: (l: Locale) => void;
}

const LangContext = createContext<LangCtx | null>(null);

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Locale>(detectLocale);

  useEffect(() => {
    function sync(event: StorageEvent) {
      if (event.key === LS_KEY && (event.newValue === "ru" || event.newValue === "en")) {
        setLangState(event.newValue);
      }
    }
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  const setLang = useCallback((l: Locale) => {
    localStorage.setItem(LS_KEY, l);
    setLangState(l);
  }, []);

  const value = useMemo(() => ({ lang, setLang }), [lang, setLang]);

  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

// ---------------------------------------------------------------------------
// useLang — expose { lang, setLang }
// ---------------------------------------------------------------------------

export function useLang(): LangCtx {
  const ctx = useContext(LangContext);
  if (!ctx) throw new Error("useLang must be used inside LanguageProvider");
  return ctx;
}

// ---------------------------------------------------------------------------
// useT — returns the t() translation function
// ---------------------------------------------------------------------------

export function useT() {
  const { lang } = useLang();

  /** Look up key in active locale, fall back to EN, then to the key itself.
   *  Supports simple {name}-style interpolation via the optional vars object. */
  const t = useCallback(
    (key: TranslationKey, vars?: Vars): string => {
      const dict = dictionaries[lang];
      const fallback = dictionaries["en"];
      let str: string = dict[key] ?? fallback[key] ?? key;

      if (vars) {
        str = str.replace(/\{(\w+)\}/g, (_, k) =>
          vars[k] !== undefined ? String(vars[k]) : `{${k}}`,
        );
      }

      return str;
    },
    [lang],
  );

  return t;
}

// ---------------------------------------------------------------------------
// LangSwitcher — small RU / EN toggle for the top bar
// ---------------------------------------------------------------------------

export function LangSwitcher() {
  const { lang, setLang } = useLang();

  return (
    <div
      className="flex items-center rounded-md border border-gray-200 bg-white overflow-hidden"
      role="group"
      aria-label={lang === "ru" ? "Переключить язык" : "Switch language"}
    >
      {(["ru", "en"] as Locale[]).map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => setLang(l)}
          className={
            lang === l
              ? "px-2 py-0.5 text-xs font-semibold bg-brand-600 text-white"
              : "px-2 py-0.5 text-xs font-medium text-gray-500 hover:text-gray-700 hover:bg-gray-50"
          }
          aria-pressed={lang === l}
        >
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
