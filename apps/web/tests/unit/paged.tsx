import { render } from "@testing-library/react";
import type React from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { api, type PageInfo, type PageRequest, type Proposal } from "../../src/api/client";

/** A list paged by the service (023): its state lives in the address, so the screen needs a router. */
export const renderAt = (ui: React.ReactElement, path = "/") => render(ui, { wrapper: ({ children }) => <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter> });

export const pageInfo = (query: PageRequest, total: number, over: Partial<PageInfo> = {}): PageInfo => ({
  total, total_all: total, page: query.page, page_size: query.page_size, sort: null, order: null, version: "v1", changed: false, ...over,
});

/** Answers each paged path with its handler; a path without one is an empty list. */
export const mockPages = (handlers: Record<string, (query: PageRequest) => unknown>) =>
  vi.spyOn(api, "getPage").mockImplementation((async (path: string, query: PageRequest) => handlers[path]?.(query) ?? { items: [], page_info: pageInfo(query, 0) }) as unknown as typeof api.getPage);

/** A handler for a list that fits in one page. */
export const listOf = <T,>(items: T[]) => (query: PageRequest) => ({ items, page_info: pageInfo(query, items.length) });

/** A proposal and its lines in pages, as the service answers them. */
export function mockProposal(p: Proposal) {
  const counts = [...new Set(p.lines.map((l) => l.supplier_id))].map((id) => {
    const mine = p.lines.filter((l) => l.supplier_id === id);
    return { supplier_id: id, supplier_name: mine[0]!.supplier_name, count: mine.length };
  });
  const pages = mockPages({
    [`/proposals/${p.id}/lines`]: (q) => {
      const items = p.lines.filter((l) => (!q.supplier_id || l.supplier_id === q.supplier_id) && (!q.sku || l.sku === q.sku));
      return { items, page_info: pageInfo(q, items.length, { total_all: p.lines.length }), supplier_counts: counts };
    },
  });
  return { pages, get: vi.spyOn(api, "getProposal").mockResolvedValue(p) };
}
