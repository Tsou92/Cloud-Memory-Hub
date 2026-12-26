import { devicesEn, devicesZh } from "./locales/devices";
import { errorsEn, errorsZh } from "./locales/errors";
import { settingsEn, settingsZh } from "./locales/settings";
import { shellEn, shellZh } from "./locales/shell";
import { viewsEn, viewsZh } from "./locales/views";

export type Locale = "zh-CN" | "en";

export const SUPPORTED_LOCALES: readonly Locale[] = ["zh-CN", "en"];
export const DEFAULT_LOCALE: Locale = "zh-CN";
export const STORAGE_KEY = "cmh_console_locale";
export const LANG_COOKIE = "cmh_lang";

export type Messages = Record<string, string>;

export const CATALOGS: Record<Locale, Messages> = {
  "zh-CN": {
    ...errorsZh,
    ...shellZh,
    ...viewsZh,
    ...devicesZh,
    ...settingsZh,
  },
  en: {
    ...errorsEn,
    ...shellEn,
    ...viewsEn,
    ...devicesEn,
    ...settingsEn,
  },
};

export function normalizeLocale(value: string | null | undefined): Locale | null {
  if (typeof value !== "string") return null;
  const normalized = value.trim().toLowerCase().replaceAll("_", "-");
  if (!normalized) return null;
  if (normalized === "en" || normalized.startsWith("en-")) return "en";
  if (normalized === "zh" || normalized.startsWith("zh-")) return "zh-CN";
  return null;
}

export function readCookieLocale(): Locale | null {
  if (typeof document === "undefined") return null;
  try {
    const entries = document.cookie.split(";");
    for (const entry of entries) {
      const [rawKey, ...rest] = entry.split("=");
      if (rawKey?.trim() === LANG_COOKIE) {
        return normalizeLocale(decodeURIComponent(rest.join("=").trim()));
      }
    }
  } catch {
    return null;
  }
  return null;
}

export function readInitialLocale(): Locale {
  if (typeof window !== "undefined") {
    try {
      const stored = normalizeLocale(window.localStorage.getItem(STORAGE_KEY));
      if (stored) return stored;
    } catch {
      // Ignore unavailable storage.
    }
  }
  return readCookieLocale() ?? DEFAULT_LOCALE;
}

export function persistLocale(locale: Locale): void {
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, locale);
    } catch {
      // Private browsing falls back to in-memory locale.
    }
  }
  if (typeof document !== "undefined") {
    try {
      document.cookie = `${LANG_COOKIE}=${locale}; Path=/; Max-Age=31536000; SameSite=Lax`;
      document.documentElement.lang = locale;
    } catch {
      // Ignore restricted cookie contexts.
    }
  }
}

let activeLocale: Locale = DEFAULT_LOCALE;
const listeners = new Set<() => void>();

export function getActiveLocale(): Locale {
  return activeLocale;
}

export function setActiveLocale(
  next: Locale,
  options: { persist?: boolean } = {},
): void {
  const resolved = normalizeLocale(next) ?? DEFAULT_LOCALE;
  activeLocale = resolved;
  if (typeof document !== "undefined") {
    document.documentElement.lang = resolved;
  }
  if (options.persist !== false) {
    persistLocale(resolved);
  }
  for (const listener of listeners) listener();
}

export function subscribeLocale(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function translate(
  locale: Locale | string | null | undefined,
  key: string,
  params?: Record<string, string | number>,
): string {
  const resolved = normalizeLocale(locale) ?? DEFAULT_LOCALE;
  const template =
    CATALOGS[resolved]?.[key] ?? CATALOGS[DEFAULT_LOCALE]?.[key] ?? key;
  if (!params) return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name: string) => {
    if (Object.hasOwn(params, name)) {
      return String(params[name]);
    }
    return match;
  });
}

export function t(
  key: string,
  params?: Record<string, string | number>,
): string {
  return translate(activeLocale, key, params);
}
