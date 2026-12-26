// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Tabs } from "../../../src/ui/Tabs";

/** T005 (023) — one tab pattern: arrows, Home and End move the focus only; Enter or Space opens. */

const TABS = [{ id: "uno", label: "Uno" }, { id: "dos", label: "Dos", count: 3 }, { id: "tres", label: "Tres" }];

function setup(selected = "uno") {
  const onSelect = vi.fn();
  render(<Tabs label="Secciones" tabs={TABS} selected={selected} onSelect={onSelect}><p>contenido</p></Tabs>);
  return onSelect;
}

afterEach(cleanup);

describe("Tabs", () => {
  it("names the list, marks the open tab and ties it to its panel", () => {
    setup("dos");
    expect(screen.getByRole("tablist", { name: "Secciones" })).toBeTruthy();
    const tab = screen.getByRole("tab", { selected: true });
    expect(tab.textContent).toContain("Dos");
    const panel = screen.getByRole("tabpanel");
    expect(tab.getAttribute("aria-controls")).toBe(panel.id);
    expect(panel.getAttribute("aria-labelledby")).toBe(tab.id);
    expect(screen.getAllByRole("tab").map((t) => t.tabIndex)).toEqual([-1, 0, -1]);
  });

  it("moves the focus with the arrows, Home and End without opening anything", () => {
    const onSelect = setup();
    const [first, second, third] = screen.getAllByRole("tab");
    first!.focus();
    const press = (key: string) => fireEvent.keyDown(document.activeElement!, { key });
    press("ArrowRight");
    expect(document.activeElement).toBe(second);
    press("End");
    expect(document.activeElement).toBe(third);
    press("ArrowRight");
    expect(document.activeElement).toBe(first);
    press("ArrowLeft");
    expect(document.activeElement).toBe(third);
    press("Home");
    expect(document.activeElement).toBe(first);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("opens the focused tab when it is activated, and does not reopen the open one", () => {
    const onSelect = setup();
    fireEvent.click(screen.getByRole("tab", { name: /Tres/ }));   // a native button turns Enter and Space into a click
    fireEvent.click(screen.getByRole("tab", { name: /Uno/ }));
    expect(onSelect.mock.calls).toEqual([["tres"]]);
  });
});
