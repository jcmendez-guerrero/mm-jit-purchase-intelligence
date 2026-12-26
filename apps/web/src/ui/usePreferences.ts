import { useSyncExternalStore } from "react";

export type Appearance = "system" | "light" | "dark";
export type Density = "comfortable" | "compact";
export type NavState = "expanded" | "collapsed";
export interface Preferences {
  appearance: Appearance;
  density: Density;
  nav: NavState;
}
export interface TablePreferences {
  /** Ids of the columns the user has hidden. */
  hidden: string[];
  size: number;
}

export const APPEARANCE_KEY = "mmi.ui.appearance";
export const DENSITY_KEY = "mmi.ui.density";
export const NAV_KEY = "mmi.ui.nav";
export const tableKey = (id: string) => `mmi.ui.table.${id}`;
export const PAGE_SIZES: readonly number[] = [25, 50, 100, 200];
const TABLE_DEFAULT: TablePreferences = { hidden: [], size: 50 };

const APPEARANCES: readonly Appearance[] = ["system", "light", "dark"];
const DENSITIES: readonly Density[] = ["comfortable", "compact"];
const NAV_STATES: readonly NavState[] = ["expanded", "collapsed"];

function read<T extends string>(storage: Storage | undefined, key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = storage?.getItem(key);
    return allowed.includes(value as T) ? (value as T) : fallback;
  } catch {
    return fallback;
  }
}

function readTable(storage: Storage | undefined, id: string): TablePreferences {
  try {
    const value = JSON.parse(storage?.getItem(tableKey(id)) ?? "null") as Partial<TablePreferences> | null;
    if (value && PAGE_SIZES.includes(value.size as number) && Array.isArray(value.hidden) && value.hidden.every((c) => typeof c === "string")) return { hidden: value.hidden, size: value.size as number };
  } catch {
    /* damaged or blocked: the default */
  }
  return TABLE_DEFAULT;
}

/** Browser-local UI preferences (contracts §3). No other storage, no business or personal data. */
export function createPreferencesStore(storage: Storage | undefined) {
  let state: Preferences = {
    appearance: read(storage, APPEARANCE_KEY, APPEARANCES, "system"),
    density: read(storage, DENSITY_KEY, DENSITIES, "comfortable"),
    nav: read(storage, NAV_KEY, NAV_STATES, "expanded"),
  };
  const tables = new Map<string, TablePreferences>();
  const listeners = new Set<() => void>();

  const persist = (key: string, value: string) => {
    try {
      storage?.setItem(key, value);
    } catch {
      /* storage blocked: keep the choice for this page view only */
    }
  };
  const emit = () => listeners.forEach((l) => l());

  return {
    get: (): Preferences => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    setAppearance(value: Appearance) {
      if (!APPEARANCES.includes(value)) return;
      state = { ...state, appearance: value };
      persist(APPEARANCE_KEY, value);
      emit();
    },
    setDensity(value: Density) {
      if (!DENSITIES.includes(value)) return;
      state = { ...state, density: value };
      persist(DENSITY_KEY, value);
      emit();
    },
    setNav(value: NavState) {
      if (!NAV_STATES.includes(value)) return;
      state = { ...state, nav: value };
      persist(NAV_KEY, value);
      emit();
    },
    getTable(id: string): TablePreferences {
      let value = tables.get(id);
      if (!value) tables.set(id, (value = readTable(storage, id)));
      return value;
    },
    /** `identifying` is the column that names the row: it can never be hidden. */
    setTable(id: string, value: TablePreferences, identifying: string) {
      const next = { hidden: value.hidden.filter((c) => c !== identifying), size: PAGE_SIZES.includes(value.size) ? value.size : TABLE_DEFAULT.size };
      tables.set(id, next);
      persist(tableKey(id), JSON.stringify(next));
      state = { ...state };                        // a new snapshot, so the tables on screen render again
      emit();
    },
  };
}

function browserStorage(): Storage | undefined {
  try {
    return typeof window !== "undefined" ? window.localStorage : undefined;
  } catch {
    return undefined;
  }
}

export const preferencesStore = createPreferencesStore(browserStorage());

export function usePreferences() {
  const prefs = useSyncExternalStore(preferencesStore.subscribe, preferencesStore.get, preferencesStore.get);
  return { ...prefs, setAppearance: preferencesStore.setAppearance, setDensity: preferencesStore.setDensity, setNav: preferencesStore.setNav };
}
