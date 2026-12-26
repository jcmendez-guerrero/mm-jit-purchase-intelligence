import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api, type ProductSearch } from "../api/client";
import { Icon } from "../ui/Icon";
import { closeDialog, openDialog } from "../ui/dialog";
import { SEARCH_WAIT_MS } from "../ui/useTableView";
import { normalizeText, tabsFor, type NavItem } from "./routes";

interface Props {
  /** Screens already filtered for the signed-in role. Products are offered to whoever sees the Panel, which holds their page. */
  items: NavItem[];
  /** Decides which tabs of those screens are offered. */
  roles?: readonly string[];
}

interface Target {
  id: string;
  path: string;
  icon: NavItem["icon"];
  label: string;
  /** Where it sits: the menu group of a screen, or the screen of a tab. */
  place: string;
}

const MIN_PRODUCT_TEXT = 3;

const isMac = () => typeof navigator !== "undefined" && /mac/i.test(navigator.platform);

/** Search of screens and products (FR-003, feature 023 US6): opens with Ctrl/Cmd+K or the visible button; combobox + listbox on a native dialog. */
export const CommandPalette: React.FC<Props> = ({ items, roles = [] }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const name = t(items.some((i) => i.id === "panel") ? "shell.palette.open_products" : "shell.palette.open");
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(-1);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const wasOpen = useRef(false);

  const withProducts = items.some((i) => i.id === "panel");
  const text = query.trim();
  const [found, setFound] = useState<{ text: string; answer: ProductSearch | null } | null>(null);        // answer null: the search failed
  useEffect(() => {
    if (!open || !withProducts || text.length < MIN_PRODUCT_TEXT) return;
    let live = true;                                                 // only the last text counts
    const timer = setTimeout(() => {
      api.searchProducts(text).then(
        (answer) => live && setFound({ text, answer }),
        () => live && setFound({ text, answer: null }),
      );
    }, SEARCH_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [open, withProducts, text]);

  const screens = useMemo(() => {
    const q = normalizeText(query);
    const all: Target[] = items.map((i) => ({ id: i.id, path: i.path, icon: i.icon, label: t(i.labelKey), place: t(`nav.group.${i.group}`) }));
    if (q === "") return all;
    const tabs: Target[] = items.flatMap((i) => tabsFor(i.id, roles).map((x) => ({ id: `${i.id}-${x.id}`, path: `${i.path}/${x.id}`, icon: i.icon, label: t(x.labelKey), place: t(i.labelKey) })));
    // exact label first, then labels starting with the text, then labels containing it (stable within each rank)
    const rank = (i: Target) => {
      const label = normalizeText(i.label);
      return label === q ? 0 : label.startsWith(q) ? 1 : label.includes(q) ? 2 : 3;
    };
    return [...all, ...tabs].filter((i) => rank(i) < 3).sort((a, b) => rank(a) - rank(b));
  }, [items, query, roles, t]);

  const asked = withProducts && text.length >= MIN_PRODUCT_TEXT;
  const answered = asked && found?.text === text ? found : null;
  const products: Target[] = (answered?.answer?.products ?? []).map((p) => ({
    id: `product-${encodeURIComponent(p.sku)}`,
    path: `/panel/skus/${encodeURIComponent(p.sku)}`,
    icon: "search",
    label: `${p.sku}${p.name ? ` · ${p.name}` : ""}`,
    place: p.origin === "local_export" ? t("shell.palette.local") : t("common.product"),
  }));
  const results = [...screens, ...products];
  const productNote = !asked ? null : !answered ? "searching" : !answered.answer ? "failed" : products.length === 0 ? "no_products" : answered.answer.total > products.length ? "more" : null;

  const show = useCallback(() => {
    setQuery("");
    setActive(-1);
    setOpen(true);
  }, []);

  const close = useCallback(() => {
    closeDialog(dialogRef.current);
    setOpen(false);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        show();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [show]);

  useEffect(() => {
    if (open) {
      openDialog(dialogRef.current);
      inputRef.current?.focus();
      wasOpen.current = true;
    } else if (wasOpen.current) {
      wasOpen.current = false;
      triggerRef.current?.focus();
    }
  }, [open]);

  const choose = (item: Target | undefined) => {
    if (!item) return;
    close();
    navigate(item.path);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (results.length === 0 ? -1 : (a + 1) % results.length));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (results.length === 0 ? -1 : (a <= 0 ? results.length - 1 : a - 1)));
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(results[active >= 0 ? active : 0]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  };

  const optionId = (i: Target) => `palette-option-${i.id}`;
  const group = (titleKey: string, targets: Target[], from: number) =>
    targets.length > 0 && (
      <div role="group" aria-label={t(titleKey)}>
        <p className="mmi-palette__title" aria-hidden="true">{t(titleKey)}</p>
        {targets.map((item, i) => (
          <div
            key={item.id}
            id={optionId(item)}
            role="option"
            aria-selected={from + i === active}
            className={`mmi-palette__option${from + i === active ? " mmi-palette__option--active" : ""}`}
            onMouseMove={() => setActive(from + i)}
            onClick={() => choose(item)}
          >
            <Icon name={item.icon} />
            <span>{item.label}</span>
            <span className="mmi-palette__group">{item.place}</span>
          </div>
        ))}
      </div>
    );
  const activeItem = active >= 0 ? results[active] : undefined;
  const activeId = activeItem && optionId(activeItem);
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeId]);

  return (
    <>
      <button ref={triggerRef} type="button" className="mmi-palette-trigger" aria-label={name} aria-haspopup="dialog" onClick={show}>
        <Icon name="search" />
        <span className="mmi-palette-trigger__label">{name}</span>
        <kbd aria-hidden="true">{isMac() ? "⌘ K" : "Ctrl K"}</kbd>
      </button>
      {open && (
        <dialog
          ref={dialogRef}
          className="mmi-palette"
          aria-label={name}
          onCancel={(e) => {
            e.preventDefault();
            close();
          }}
          onClick={(e) => {
            if (e.target === dialogRef.current) close();
          }}
        >
          <div className="mmi-palette__box">
            <input
              ref={inputRef}
              className="mmi-palette__input"
              type="text"
              role="combobox"
              aria-expanded="true"
              aria-controls="palette-listbox"
              aria-autocomplete="list"
              {...(activeItem ? { "aria-activedescendant": optionId(activeItem) } : {})}
              aria-label={t(withProducts ? "shell.palette.placeholder_products" : "shell.palette.placeholder")}
              placeholder={t(withProducts ? "shell.palette.placeholder_products" : "shell.palette.placeholder")}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setActive(-1);
              }}
              onKeyDown={onKeyDown}
            />
            <div id="palette-listbox" role="listbox" aria-label={t("shell.palette.results")} className="mmi-palette__list">
              {group("shell.palette.screens", screens, 0)}
              {group("shell.palette.products", products, screens.length)}
            </div>
            <div aria-live="polite">
              {screens.length === 0 && <p className="mmi-palette__empty">{t("shell.palette.empty")}</p>}
              {productNote && <p className="mmi-palette__empty">{t(`shell.palette.${productNote}`, { shown: products.length, total: answered?.answer?.total })}</p>}
            </div>
          </div>
        </dialog>
      )}
    </>
  );
};
