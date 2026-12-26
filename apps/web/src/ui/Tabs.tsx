import React, { useEffect, useId, useRef } from "react";
import { formatNumber } from "../i18n/formatters";

export interface TabItem {
  id: string;
  label: string;
  /** Shown after the label, for example the number of lines of a supplier. */
  count?: number;
}

interface Props {
  /** Names the row of tabs. */
  label: string;
  tabs: readonly TabItem[];
  selected: string;
  /** Called when a tab that is not open is activated. The caller decides whether it opens (unsaved changes, address). */
  onSelect: (id: string) => void;
  /** The content of the open tab. */
  children: React.ReactNode;
}

/** The one tab pattern of the app (contracts/ui-patterns.md §4): arrows, Home and End move the focus; Enter or Space opens. */
export const Tabs: React.FC<Props> = ({ label, tabs, selected, onSelect, children }) => {
  const base = useId();
  const listRef = useRef<HTMLDivElement>(null);
  const tabId = (id: string) => `${base}-tab-${id}`;

  useEffect(() => {
    const show = () => listRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    show();
    void document.fonts?.ready.then(show);                          // the tabs get wider when the typeface arrives
  }, [selected]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const items = [...(listRef.current?.querySelectorAll<HTMLElement>('[role="tab"]') ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowRight: (at + 1) % items.length, ArrowLeft: (at - 1 + items.length) % items.length, Home: 0, End: items.length - 1 }[e.key];
    if (at < 0 || to === undefined) return;
    e.preventDefault();
    items[to]?.focus();
  };

  return (
    <>
      <div className="mmi-tabs">
      <div ref={listRef} role="tablist" aria-label={label} className="mmi-tabs__row" onKeyDown={onKeyDown}>
        {tabs.map((tab) => (
          <button
            key={tab.id}
            id={tabId(tab.id)}
            type="button"
            role="tab"
            className="mmi-tabs__tab"
            aria-selected={tab.id === selected}
            aria-controls={`${base}-panel`}
            tabIndex={tab.id === selected ? 0 : -1}
            onClick={() => tab.id !== selected && onSelect(tab.id)}
          >
            {tab.label}
            {tab.count !== undefined && <span className="mmi-tabs__count">{formatNumber(tab.count)}</span>}
          </button>
        ))}
      </div>
      </div>
      <div id={`${base}-panel`} role="tabpanel" aria-labelledby={tabId(selected)}>
        {children}
      </div>
    </>
  );
};
