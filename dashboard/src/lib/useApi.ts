"use client";

import { useEffect, useState } from "react";
import { getJson } from "./api";

/** Loads a path; keeps the previous result on screen while the next one loads. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string; data?: T; failed?: boolean }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    getJson<T>(path, controller.signal).then(
      (data) => setState({ path, data }),
      () => !controller.signal.aborted && setState({ path, failed: true }),
    );
    return () => controller.abort();
  }, [path]);
  const current = state?.path === path;
  return {
    data: path && !(current && state?.failed) ? state?.data : undefined,
    loading: path !== null && !current,
    failed: current && !!state?.failed,
  };
}
