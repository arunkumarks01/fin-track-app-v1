"use client";

import { useCallback, useEffect, useState } from "react";

export type AppMode = "beginner" | "pro";
const STORAGE_KEY = "ft_app_mode";

export function useMode() {
  // Default pro — SSR renders pro, client hydrates from localStorage
  const [mode, setMode] = useState<AppMode>("pro");

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "beginner" || stored === "pro") setMode(stored);
  }, []);

  const toggle = useCallback(() => {
    setMode((prev) => {
      const next: AppMode = prev === "pro" ? "beginner" : "pro";
      localStorage.setItem(STORAGE_KEY, next);
      return next;
    });
  }, []);

  const setExplicit = useCallback((next: AppMode) => {
    localStorage.setItem(STORAGE_KEY, next);
    setMode(next);
  }, []);

  return { mode, isBeginner: mode === "beginner", toggle, setExplicit };
}
