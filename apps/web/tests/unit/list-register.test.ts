import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** Feature 023, T069: every table of the app is in the list register, and no list is cut outside the table. */

const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : /\.tsx?$/.test(e.name) ? [join(dir, e.name)] : []));
const sources = files("src").filter((f) => !f.startsWith(join("src", "ui")) && !f.includes("generated")).map((f) => [f, readFileSync(f, "utf8")] as const);
const register = readFileSync("../../specs/023-stitch-ui-upgrade/contracts/list-register.md", "utf8");
const service = register.slice(register.indexOf("## Service"), register.indexOf("## Browser"));

/** The name a table is given: a text, or a constant that holds one. */
const resolve = (raw: string) => (raw.startsWith('"') ? raw.slice(1, -1) : sources.map(([, s]) => new RegExp(`const ${raw} = "([^"]+)"`).exec(s)?.[1]).find(Boolean));

describe("list register", () => {
  it("names every table that the service pages, and only those", () => {
    const paged = sources.flatMap(([, s]) => [...s.matchAll(/useTableView(?:<[^(]*>)?\(\{\s*id: ("[^"]+"|\w+)/g)].map((m) => resolve(m[1]!)));
    expect(paged.length).toBeGreaterThan(15);
    expect([...new Set(paged)].sort()).toEqual([...service.matchAll(/^\| `([^`]+)`/gm)].map((m) => m[1]).sort());
  });

  it("names every other table", () => {
    const ids = sources.flatMap(([, s]) => [...s.matchAll(/<DataTable(?:<[^>]*>)?\s+id=(?:"([^"]+)"|\{(\w+)\})/g)].map((m) => m[1] ?? resolve(m[2]!)).filter(Boolean));
    expect(ids.length).toBeGreaterThan(20);
    for (const id of ids) expect(register, id).toContain(`\`${id}\``);
  });

  it("no list is cut with slice(0, number) in a screen", () => {
    // ids and dates are shortened as text: x.id.slice(0, 8), iso.slice(0, 10)
    const cuts = sources.flatMap(([f, s]) => [...s.matchAll(/[\w.)\]"]+\.slice\(0, *([\w.]+)\)/g)].filter((m) => !["7", "8", "10"].includes(m[1]!)).map((m) => `${f}: ${m[0]}`));
    expect(cuts).toEqual([]);
  });
});
