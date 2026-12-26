import {
  createContext,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  getActiveLocale,
  type Locale,
  readInitialLocale,
  setActiveLocale,
  subscribeLocale,
  translate,
} from "./index";

export interface I18nContextValue {
  locale: Locale;
  setLocale(next: Locale): void;
  toggleLocale(): void;
  t(key: string, params?: Record<string, string | number>): string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => {
    const initial = readInitialLocale();
    setActiveLocale(initial, { persist: false });
    return initial;
  });

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  // Keep React state synced with external setActiveLocale() calls.
  useEffect(() => {
    return subscribeLocale(() => {
      const current = getActiveLocale();
      setLocaleState(current);
      document.documentElement.lang = current;
    });
  }, []);

  const setLocale = useCallback((next: Locale) => {
    setActiveLocale(next, { persist: true });
    setLocaleState(next);
  }, []);

  const toggleLocale = useCallback(() => {
    setLocale(locale === "zh-CN" ? "en" : "zh-CN");
  }, [locale, setLocale]);

  const translateFn = useCallback(
    (key: string, params?: Record<string, string | number>) =>
      translate(locale, key, params),
    [locale],
  );

  const value = useMemo<I18nContextValue>(
    () => ({ locale, setLocale, toggleLocale, t: translateFn }),
    [locale, setLocale, toggleLocale, translateFn],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext);
  if (context) return context;
  const fallbackLocale = getActiveLocale();
  return {
    locale: fallbackLocale,
    setLocale: (next) => setActiveLocale(next, { persist: true }),
    toggleLocale: () =>
      setActiveLocale(fallbackLocale === "zh-CN" ? "en" : "zh-CN", {
        persist: true,
      }),
    t: (key, params) => translate(fallbackLocale, key, params),
  };
}

export function LanguageSwitch({ className = "" }: { className?: string }) {
  const { locale, setLocale, t } = useI18n();
  const zhRef = useRef<HTMLButtonElement>(null);
  const enRef = useRef<HTMLButtonElement>(null);

  function onKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault();
      const target =
        document.activeElement === zhRef.current ? enRef.current : zhRef.current;
      target?.focus();
    }
  }

  return (
    <div
      className={`cmh-lang-switch${className ? ` ${className}` : ""}`}
      role="group"
      aria-label={t("shell.languageSwitch")}
      onKeyDown={onKeyDown}
    >
      <button
        ref={zhRef}
        type="button"
        className="cmh-lang-switch__btn"
        aria-pressed={locale === "zh-CN"}
        onClick={() => setLocale("zh-CN")}
      >
        中文
      </button>
      <button
        ref={enRef}
        type="button"
        className="cmh-lang-switch__btn"
        aria-pressed={locale === "en"}
        onClick={() => setLocale("en")}
      >
        EN
      </button>
    </div>
  );
}
