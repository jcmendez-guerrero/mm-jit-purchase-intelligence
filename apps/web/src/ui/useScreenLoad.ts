import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

/** The four exclusive states of a screen-level load (contracts/ui-states.md, feature 021). */
export type ScreenLoadState = "loading" | "refused" | "error" | "loaded";

export interface ScreenLoad<T> {
  state: ScreenLoadState;
  data: T | null;
  error: unknown;
  /** A request is on its way; after a success the previous content stays meanwhile. */
  updating: boolean;
  retry: () => Promise<void>;
}

/** A refusal for lack of role: shown as "no access", never as a failure to retry. */
export const isRoleRefusal = (err: unknown): boolean => err instanceof ApiError && err.code === "auth_forbidden_role";

/**
 * Runs a screen's load and reports one state. A reload after a success keeps the content on screen (no placeholder);
 * a failure replaces it. Runs again whenever `load` changes (for example new filters).
 */
export function useScreenLoad<T>(load: () => Promise<T>): ScreenLoad<T> {
  const [result, setResult] = useState<{ state: ScreenLoadState; data: T | null; error: unknown }>({ state: "loading", data: null, error: null });
  const [updating, setUpdating] = useState(true);
  const seq = useRef(0);

  const retry = useCallback(async () => {
    const id = ++seq.current;
    setUpdating(true);
    setResult((r) => (r.state === "loaded" ? r : { ...r, state: "loading", error: null }));
    try {
      const data = await load();
      if (id === seq.current) setResult({ state: "loaded", data, error: null });
    } catch (error) {
      if (id === seq.current) setResult((r) => ({ state: isRoleRefusal(error) ? "refused" : "error", data: r.data, error }));
    }
    if (id === seq.current) setUpdating(false);
  }, [load]);

  useEffect(() => {
    void retry();
    return () => {
      seq.current++;                       // a late answer for an older load (or an unmounted screen) is ignored
    };
  }, [retry]);

  return { ...result, updating, retry };
}
