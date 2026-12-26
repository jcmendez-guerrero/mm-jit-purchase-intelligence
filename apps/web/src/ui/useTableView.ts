import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, type PageInfo, type PageRequest } from "../api/client";
import { preferencesStore, usePreferences } from "./usePreferences";
import { isRoleRefusal } from "./useScreenLoad";

/** One filter of a table: `param` is its Spanish name in the address, `query` its name in the service. */
export interface TableFilter {
  param: string;
  query: string;
  label: string;
  /** A choice from a list; without it the filter is a text or date box. */
  options?: Array<{ value: string; label: string }>;
  type?: "date" | "text";
}

interface Options<A> {
  /** The id in contracts/list-register.md; also names the display preferences. */
  id: string;
  /** Asks the service for one page. Memoise it: a new function means a new list (for example other screen filters). */
  load: (query: PageRequest) => Promise<A>;
  /** Sort keys this user may use. */
  sorts: readonly string[];
  filters?: TableFilter[];
  /** False where the service has no text search for the list. */
  search?: boolean;
  /** Fewest characters of a search; 1 where the service accepts it. */
  minSearch?: number;
  /** Several tables on the screen: each parameter carries the table id. */
  prefixed?: boolean;
  /** Parameters that can hold personal data: they stay in memory, never in the address or the history. */
  inMemory?: readonly string[];
}

export interface TableView<A = unknown> {
  id: string;
  answer: A | null;
  info: PageInfo | null;
  state: "loading" | "ready" | "error" | "refused";
  error: unknown;
  updating: boolean;
  searchable: boolean;
  text: string;
  search: (text: string) => void;
  sorts: readonly string[];
  sort: { key: string; order: "asc" | "desc" } | null;
  sortBy: (key: string) => void;
  filters: TableFilter[];
  values: Record<string, string>;
  setFilter: (param: string, value: string) => void;
  /** What narrows the list now, as text for the pills and the no-match message. */
  active: Array<{ param: string; label: string }>;
  clear: () => void;
  setPage: (page: number) => void;
  /** The list differs from the one whose pages were being read. */
  changed: boolean;
  refresh: () => void;
  /** Address parameters that were not understood or not allowed. */
  ignored: string[];
}

export const SEARCH_WAIT_MS = 300;
const SEARCH = "buscar", SORT = "orden", ORDER = "sentido", PAGE = "pagina";
const ORDERS = { asc: "ascendente", desc: "descendente" } as const;
/** Parameters that belong to a screen, not to its table. */
const SCREEN_PARAMS = ["almacen", "categoria", "conjunto", "desde", "detalle", "escenario", "familia", "hasta", "pedido", "producto", "propuesta", "proveedor", "sku", "volver"];

/** Search, filters, sort and page of a list that the service pages (contracts/ui-patterns.md §5). They live in the page address, so a view can be shared. */
export function useTableView<A extends { page_info: PageInfo }>({ id, load, sorts, filters = [], search = true, minSearch = 2, prefixed = false, inMemory = [] }: Options<A>): TableView<A> {
  const [params, setParams] = useSearchParams();
  const validText = (q: string) => q.length >= minSearch && q.length <= 60;
  const [memory, setMemory] = useState<Record<string, string>>({});
  usePreferences();                                                 // renders again when rows per page changes
  const pageSize = preferencesStore.getTable(id).size;
  const nameOf = (name: string) => (prefixed ? `${id}.${name}` : name);
  const read = (name: string) => (inMemory.includes(name) ? memory[name] : params.get(nameOf(name))) || undefined;

  const asked = useRef(params);                                      // the last address asked for: a second quick click comes before the first one is drawn
  useEffect(() => { asked.current = params; }, [params]);
  const write = (patch: Record<string, string | undefined>, replace = false) => {
    const kept = Object.entries(patch).filter(([k]) => inMemory.includes(k));
    if (kept.length > 0) setMemory((m) => ({ ...m, ...Object.fromEntries(kept.map(([k, v]) => [k, v ?? ""])) }));
    const shared = Object.entries(patch).filter(([k]) => !inMemory.includes(k));
    if (!shared.some(([k, v]) => (asked.current.get(nameOf(k)) ?? undefined) !== v)) return;
    const next = new URLSearchParams(asked.current);
    for (const [k, v] of shared) if (v) next.set(nameOf(k), v); else next.delete(nameOf(k));
    asked.current = next;
    setParams(next, { replace });
  };

  const ignored: string[] = [];
  const known = (name: string, valid: (v: string) => boolean): string | undefined => {
    const v = read(name);
    if (v !== undefined && !valid(v)) ignored.push(name);
    return v !== undefined && valid(v) ? v : undefined;
  };
  const [refusedSort, setRefusedSort] = useState(false);
  const q = search ? known(SEARCH, (v) => validText(v.trim())) : undefined;
  const sortKey = known(SORT, (v) => sorts.includes(v));
  const direction = known(ORDER, (v) => v === ORDERS.asc || v === ORDERS.desc);
  const order = direction === ORDERS.desc ? "desc" : "asc";
  const page = Number(known(PAGE, (v) => /^[1-9]\d{0,5}$/.test(v)) ?? 1);
  const values: Record<string, string> = {};
  for (const f of filters) {
    const v = known(f.param, (x) => (f.options ? f.options.length === 0 || f.options.some((o) => o.value === x) : f.type === "date" ? /^\d{4}-\d{2}-\d{2}$/.test(x) : x.length <= 120));
    if (v !== undefined) values[f.param] = v;
  }
  if (refusedSort) ignored.push(SORT);
  // a name that no longer exists, in an old link
  const names = [SEARCH, SORT, ORDER, PAGE, ...filters.map((f) => f.param)].filter((n) => !inMemory.includes(n));
  const strange = [...params.keys()].filter((k) => (prefixed ? k.startsWith(`${id}.`) : !k.includes(".") && !SCREEN_PARAMS.includes(k)) && !names.some((n) => nameOf(n) === k));

  // --- typing: shown at once, applied after a pause
  const [text, setText] = useState(q ?? "");
  const [applied, setApplied] = useState(q);
  if (applied !== q) {                                              // the address changed by itself (back, a link)
    setApplied(q);
    if ((q ?? "") !== text.trim()) setText(q ?? "");
  }
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const latestWrite = useRef(write);
  latestWrite.current = write;
  const type = (value: string) => {
    setText(value);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => latestWrite.current({ [SEARCH]: validText(value.trim()) ? value.trim() : undefined, [PAGE]: undefined }, true), SEARCH_WAIT_MS);
  };

  // --- loading: only the last request counts, and the rows stay until it answers
  const [result, setResult] = useState<{ state: TableView["state"]; answer: A | null; error: unknown }>({ state: "loading", answer: null, error: null });
  const [updating, setUpdating] = useState(true);
  const [changed, setChanged] = useState(false);
  const [round, setRound] = useState(0);
  const seq = useRef(0);
  const list = useRef<{ load: unknown; key: string; version: string | undefined }>({ load, key: "", version: undefined });
  const listKey = JSON.stringify([q, sortKey, order, values, pageSize, round]);

  useEffect(() => {
    const other = list.current.load !== load;
    list.current.load = load;
    if (other) list.current.key = "";
    if (other && page > 1) {                                        // another list starts at its first page
      latestWrite.current({ [PAGE]: undefined }, true);
      return;
    }
    const mine = ++seq.current;
    const samePages = list.current.key === listKey;
    const [text, sort, dir, chosen] = JSON.parse(listKey) as [string | null, string | null, "asc" | "desc", Record<string, string>];
    const request: PageRequest = { page, page_size: pageSize };
    if (text) request.q = text;
    if (sort) Object.assign(request, { sort, order: dir });
    for (const f of filters) if (chosen[f.param]) request[f.query] = chosen[f.param];
    if (samePages && list.current.version) request.version = list.current.version;
    setUpdating(true);
    load(request).then(
      (answer) => {
        if (mine !== seq.current) return;
        if (!samePages) list.current = { load, key: listKey, version: answer.page_info.version };
        setChanged((was) => (samePages && was) || answer.page_info.changed);
        setResult({ state: "ready", answer, error: null });
        setUpdating(false);
      },
      (error: unknown) => {
        if (mine !== seq.current) return;
        if (sort && error instanceof ApiError && error.code === "role_not_allowed") {      // a shared link ordered by an amount this role may not see
          setRefusedSort(true);
          latestWrite.current({ [SORT]: undefined, [ORDER]: undefined }, true);
          return;
        }
        setResult((r) => ({ state: isRoleRefusal(error) ? "refused" : "error", answer: r.answer, error }));
        setUpdating(false);
      },
    );
  }, [load, listKey, page, pageSize]);
  useEffect(() => () => void seq.current++, []);                    // a late answer for a closed screen is ignored

  const refresh = useCallback(() => {
    list.current.version = undefined;
    setChanged(false);
    setRound((n) => n + 1);
  }, []);

  const active = [
    ...(q ? [{ param: SEARCH, label: q }] : []),
    ...filters.filter((f) => values[f.param]).map((f) => ({ param: f.param, label: `${f.label}: ${f.options?.find((o) => o.value === values[f.param])?.label ?? values[f.param]}` })),
  ];
  const reset = (param: string, value: string) => {
    if (param === SEARCH) {
      clearTimeout(timer.current);
      setText(value);
    }
    write({ [param]: value || undefined, [PAGE]: undefined });
  };

  return {
    id, answer: result.answer, info: result.answer?.page_info ?? null, state: result.state, error: result.error, updating,
    searchable: search, text, search: type,
    sorts, sort: sortKey ? { key: sortKey, order } : null,
    sortBy: (key) => {
      setRefusedSort(false);
      write({ [SORT]: key, [ORDER]: asked.current.get(nameOf(SORT)) === key && asked.current.get(nameOf(ORDER)) !== ORDERS.desc ? ORDERS.desc : undefined, [PAGE]: undefined });
    },
    filters, values, setFilter: reset, active,
    clear: () => {
      clearTimeout(timer.current);
      setText("");
      write({ [SEARCH]: undefined, [PAGE]: undefined, ...Object.fromEntries(filters.map((f) => [f.param, undefined])) });
    },
    setPage: (n) => write({ [PAGE]: n > 1 ? String(n) : undefined }),
    changed, refresh, ignored: [...new Set([...ignored.map(nameOf), ...strange])],
  };
}
