"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { dataRevision, getJson, onDataChange } from "./api";

/** Loads a path; keeps the previous result on screen while the next one loads. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string; data?: T; failed?: boolean }>();
  const revision = useSyncExternalStore(onDataChange, dataRevision, () => 0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    getJson<T>(path, controller.signal).then(
      (data) => setState({ path, data }),
      () => !controller.signal.aborted && setState({ path, failed: true }),
    );
    return () => controller.abort();
  }, [path, revision]);
  const current = state?.path === path;
  return {
    data: path && !(current && state?.failed) ? state?.data : undefined,
    loading: path !== null && !current,
    failed: current && !!state?.failed,
  };
}
