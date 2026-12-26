import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { setActiveLocale } from "./i18n";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  document.cookie = "cmh_lang=; Path=/; Max-Age=0";
  setActiveLocale("zh-CN", { persist: false });
});
