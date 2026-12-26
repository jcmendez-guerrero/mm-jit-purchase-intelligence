import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { errorMessage } from "../api/client";
import { formatNumber } from "../i18n/formatters";
import { Button } from "./Button";
import { DensityToggle } from "./DensityToggle";
import { EmptyState } from "./EmptyState";
import { Icon } from "./Icon";
import { ScreenState } from "./ScreenState";
import { PAGE_SIZES, preferencesStore, usePreferences } from "./usePreferences";
import type { Tone } from "./statusVocabulary";
import type { TableView } from "./useTableView";

export interface Column<T> {
  id: string;
  header: string;
  cell: (row: T) => React.ReactNode;
  /** Present when ordering by this column is meaningful. A list paged by the service orders by `id` when the view allows it. */
  sortValue?: (row: T) => string | number | null;
  align?: "start" | "end";
}

interface Props<T> {
  /** The id in contracts/list-register.md; names the display preferences. */
  id: string;
  /** Names the table and its scroll region. */
  ariaLabel: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  /** Search, filters, sort and pages made by the service over the whole list; `rows` is then one page. */
  view?: TableView | undefined;
  /** The last page the service can open, when it cannot open them all. The screen says how to reach the rest. */
  lastPage?: number | undefined;
  /** Colours the row's leading edge: risk is shown by position and tone, never by colour alone elsewhere in the row. */
  rowTone?: (row: T) => Tone | undefined;
  emptyTitle?: string;
  emptyHint?: string;
  /** For short lists inside a panel. */
  hideToolbar?: boolean;
}

type Sort = { column: string; dir: "ascending" | "descending" } | null;

function compare(a: string | number, b: string | number): number {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "es", { numeric: true, sensitivity: "base" });
}

/** The pages offered around the current one; 0 stands for a gap. */
export function pageNumbers(current: number, pages: number): number[] {
  const near = [1, current - 1, current, current + 1, pages].filter((p) => p >= 1 && p <= pages);
  const shown = [...new Set(near)].sort((a, b) => a - b);
  return shown.flatMap((p, i) => (i > 0 && p - shown[i - 1]! > 1 ? [0, p] : [p]));
}

/** An exact value (a person, an action): asked for when it is complete, with Enter or on leaving the box, not at each key. */
const TextFilter: React.FC<{ id: string; value: string; onCommit: (value: string) => void }> = ({ id, value, onCommit }) => {
  const [text, setText] = useState(value);
  const [applied, setApplied] = useState(value);
  if (applied !== value) {
    setApplied(value);
    setText(value);
  }
  const commit = () => {
    if (text.trim() !== value) onCommit(text.trim());
  };
  return <input id={id} maxLength={120} autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />;
};

/** Shared table: sticky header, sortable columns, search and filters, column choice, density, numbered pages, own scroll region (contracts/ui-patterns.md §5). */
export function DataTable<T>({ id, ariaLabel, columns, rows, rowKey, view, lastPage, rowTone, emptyTitle, emptyHint, hideToolbar }: Props<T>) {
  const { t } = useTranslation();
  const { density } = usePreferences();
  const { hidden, size } = preferencesStore.getTable(id);
  const [localSort, setLocalSort] = useState<Sort>(null);
  const [localPage, setLocalPage] = useState(1);
  const [choosing, setChoosing] = useState(false);
  const columnsRef = useRef<HTMLDivElement>(null);
  const fieldId = useId();
  const identifying = columns[0]?.id ?? "";
  const shownColumns = columns.filter((c) => c.id === identifying || !hidden.includes(c.id));

  const sorted = useMemo(() => {
    const get = view ? undefined : columns.find((c) => c.id === localSort?.column)?.sortValue;
    if (!get || !localSort) return rows;
    const factor = localSort.dir === "ascending" ? 1 : -1;
    const keyed = rows.map((row) => ({ row, value: get(row) }));
    const known = keyed.filter((k): k is { row: T; value: string | number } => k.value !== null);        // no value: last in both directions
    known.sort((x, y) => factor * compare(x.value, y.value));
    return [...known, ...keyed.filter((k) => k.value === null)].map((k) => k.row);
  }, [rows, columns, localSort, view]);

  const total = view?.info?.total ?? rows.length;
  const all = view?.info?.total_all ?? rows.length;
  const pages = Math.min(lastPage ?? Infinity, Math.max(1, Math.ceil(total / (view?.info?.page_size ?? size))));
  const current = view ? (view.info?.page ?? 1) : Math.min(localPage, pages);
  useEffect(() => {
    if (!view && localPage !== current) setLocalPage(current);
  }, [view, localPage, current]);
  const goTo = (n: number) => (view ? view.setPage(n) : setLocalPage(n));
  const visible = view ? rows : sorted.slice((current - 1) * size, current * size);

  const sortState = (c: Column<T>): "none" | "ascending" | "descending" | undefined => {
    if (view) return view.sorts.includes(c.id) ? (view.sort?.key === c.id ? (view.sort.order === "asc" ? "ascending" : "descending") : "none") : undefined;
    return c.sortValue ? (localSort?.column === c.id ? localSort.dir : "none") : undefined;
  };
  const toggle = (column: string) =>
    view ? view.sortBy(column) : setLocalSort((prev) => ({ column, dir: prev?.column === column && prev.dir === "ascending" ? "descending" : "ascending" }));

  if (view?.state === "refused") return <ScreenState state="error" errorHint={t("errors.auth_forbidden_role")} />;
  if (!view && rows.length === 0) {
    return <EmptyState {...(emptyTitle ? { title: emptyTitle } : {})} {...(emptyHint ? { hint: emptyHint } : {})} />;
  }
  const narrowed = view !== undefined && view.active.length > 0;
  const failed = view?.state === "error";
  const waiting = view?.state === "loading";
  const setColumns = (next: string[]) => preferencesStore.setTable(id, { hidden: next, size }, identifying);

  return (
    <div className="mmi-table-block">
      {view && view.ignored.length > 0 && <p role="note">{t("ui.table.ignored", { names: view.ignored.join(", ") })}</p>}
      {view?.changed && (
        <p role="status" className="mmi-banner">
          {t("ui.table.changed")}{" "}
          <Button variant="secondary" small onClick={view.refresh}>
            {t("ui.table.refresh")}
          </Button>
        </p>
      )}
      {!hideToolbar && (
        <div className="mmi-table-toolbar">
          {view?.searchable && (
            <div className="mmi-filterbar__field">
              <label htmlFor={`${fieldId}-q`}>{t("ui.table.search")}</label>
              <input id={`${fieldId}-q`} type="search" maxLength={60} autoComplete="off" aria-label={t("ui.table.search_in", { name: ariaLabel })} value={view.text} onChange={(e) => view.search(e.target.value)} />
            </div>
          )}
          {view?.filters.map((f) => (
            <div key={f.param} className="mmi-filterbar__field">
              <label htmlFor={`${fieldId}-${f.param}`}>{f.label}</label>
              {f.options ? (
                <select id={`${fieldId}-${f.param}`} value={view.values[f.param] ?? ""} onChange={(e) => view.setFilter(f.param, e.target.value)}>
                  <option value="">{t("ui.table.filter_all")}</option>
                  {f.options.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              ) : f.type === "date" ? (
                <input id={`${fieldId}-${f.param}`} type="date" value={view.values[f.param] ?? ""} onChange={(e) => view.setFilter(f.param, e.target.value)} />
              ) : (
                <TextFilter id={`${fieldId}-${f.param}`} value={view.values[f.param] ?? ""} onCommit={(v) => view.setFilter(f.param, v)} />
              )}
            </div>
          ))}
          <span className="mmi-table-toolbar__count" aria-live="polite">
            {waiting || failed ? "" : total === all ? t("ui.table.rows", { n: formatNumber(total) }) : t("ui.table.count_of", { shown: formatNumber(total), all: formatNumber(all) })}
          </span>
          {columns.length > 2 && (
            <div ref={columnsRef} className="mmi-table-columns" onKeyDown={(e) => { if (e.key === "Escape" && choosing) { setChoosing(false); columnsRef.current?.querySelector("button")?.focus(); } }}>
              <Button variant="quiet" small aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>
                {t("ui.table.columns")}
              </Button>
              {choosing && (
                <div role="group" aria-label={t("ui.table.columns")} className="mmi-table-columns__list">
                  {columns.filter((c) => c.header !== "").map((c) => (
                    <label key={c.id}>
                      <input
                        type="checkbox"
                        checked={shownColumns.includes(c)}
                        disabled={c.id === identifying}
                        onChange={(e) => setColumns(e.target.checked ? hidden.filter((h) => h !== c.id) : [...hidden, c.id])}
                      />{" "}
                      {c.header}
                    </label>
                  ))}
                  <Button variant="quiet" small disabled={hidden.length === 0} onClick={() => setColumns([])}>
                    {t("ui.table.columns_reset")}
                  </Button>
                </div>
              )}
            </div>
          )}
          <DensityToggle />
        </div>
      )}
      {narrowed && (
        <ul className="mmi-chips" aria-label={t("ui.filters.label")}>
          {view.active.map((a) => (
            <li key={a.param} className="mmi-chip">
              <span id={`${fieldId}-chip-${a.param}`}>{a.label}</span>
              <button type="button" aria-label={t("ui.filters.remove")} aria-describedby={`${fieldId}-chip-${a.param}`} onClick={() => view.setFilter(a.param, "")}>
                <Icon name="close" />
              </button>
            </li>
          ))}
          <li>
            <Button variant="quiet" small onClick={view.clear}>
              {t("ui.filters.clear")}
            </Button>
          </li>
        </ul>
      )}
      {failed ? (
        <ScreenState state="error" errorHint={errorMessage(view.error, t("ui.error.hint"))} onRetry={view.refresh} />
      ) : waiting ? (
        <ScreenState state="loading" skeletonShape="table" />
      ) : visible.length === 0 ? (
        narrowed ? (
          <EmptyState title={t("ui.table.no_match")} hint={t("ui.table.no_match_hint", { names: view.active.map((a) => a.label).join(", ") })} />
        ) : (
          <EmptyState {...(emptyTitle ? { title: emptyTitle } : {})} {...(emptyHint !== undefined ? { hint: emptyHint } : {})} />
        )
      ) : (
        <div className="mmi-table-region" role="region" tabIndex={0} aria-label={t("ui.table.scroll_region", { name: ariaLabel })} aria-busy={view?.updating ?? false}>
          <table aria-label={ariaLabel} className={`mmi-table mmi-table--data${density === "compact" ? " mmi-table--compact" : ""}`}>
            <thead className="mmi-table__head">
              <tr>
                {shownColumns.map((c, i) => {
                  const state = sortState(c);
                  return (
                    <th
                      key={c.id}
                      scope="col"
                      className={`mmi-table__th${i === 0 ? " mmi-table__cell--sticky" : ""}${c.align === "end" ? " mmi-table__cell--end" : ""}`}
                      {...(state ? { "aria-sort": state } : {})}
                    >
                      {state ? (
                        <button type="button" className="mmi-table__sort" title={t("ui.table.sort_by", { column: c.header })} onClick={() => toggle(c.id)}>
                          {c.header}
                          <Icon name={state === "ascending" ? "chevron-up" : state === "descending" ? "chevron-down" : "sort"} />
                        </button>
                      ) : (
                        c.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visible.map((row) => {
                const tone = rowTone?.(row);
                return (
                  <tr key={rowKey(row)} className={tone ? `mmi-row--${tone}` : undefined}>
                    {shownColumns.map((c, i) => (
                      <td key={c.id} className={`mmi-table__cell${i === 0 ? " mmi-table__cell--sticky" : ""}${c.id === "sku" ? " mmi-table__cell--code" : ""}${c.align === "end" ? " mmi-table__cell--end" : ""}`}>
                        {c.cell(row)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!waiting && !failed && total > PAGE_SIZES[0]! && (
        <div className="mmi-pagination">
          {hideToolbar && <span>{t("ui.table.rows", { n: total })}</span>}
          <label>
            {t("ui.table.page_size")}{" "}
            <select value={size} onChange={(e) => { preferencesStore.setTable(id, { hidden, size: Number(e.target.value) }, identifying); goTo(1); }}>
              {PAGE_SIZES.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          {pages > 1 && (
            <nav aria-label={t("ui.table.pagination")} className="mmi-pagination__pages">
              <Button variant="quiet" small disabled={current === 1} onClick={() => goTo(1)}>{t("ui.table.first")}</Button>
              <Button variant="quiet" small disabled={current === 1} onClick={() => goTo(current - 1)}>{t("ui.table.prev")}</Button>
              {pageNumbers(current, pages).map((p, i) => (p === 0 ? (
                <span key={`gap-${i}`} aria-hidden="true">…</span>
              ) : (
                <Button key={p} variant={p === current ? "secondary" : "quiet"} small aria-label={t("ui.table.go_to", { page: p })} {...(p === current ? { "aria-current": "page" as const } : {})} onClick={() => goTo(p)}>
                  {p}
                </Button>
              )))}
              <Button variant="quiet" small disabled={current >= pages} onClick={() => goTo(current + 1)}>{t("ui.table.next")}</Button>
              <Button variant="quiet" small disabled={current >= pages} onClick={() => goTo(pages)}>{t("ui.table.last")}</Button>
              <span>{t("ui.table.page", { page: current, pages })}</span>
            </nav>
          )}
        </div>
      )}
    </div>
  );
}
