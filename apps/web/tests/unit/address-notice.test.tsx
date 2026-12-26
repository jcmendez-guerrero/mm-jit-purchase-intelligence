// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { unresolvedPortfolio } from "../../src/features/quality/PortfolioView";
import "../../src/i18n";
import { AddressNotice } from "../../src/ui/AddressNotice";
import { renderAt } from "./paged";

/** T118: a shared link never loses a part of itself in silence. */
afterEach(cleanup);

it("names unknown parameters and unresolved values, and nothing when all is understood", () => {
  renderAt(<AddressNotice known={["proveedor", "proveedores."]} unresolved={["proveedor"]} />, "/?proveedor=x&proveedores.pagina=2&estado=y");
  expect(screen.getByRole("note").textContent).toContain(": estado, proveedor.");
  cleanup();
  renderAt(<AddressNotice known={["proveedores."]} />, "/?proveedores.pagina=2");
  expect(screen.queryByRole("note")).toBeNull();
});

it("finds the portfolio values that are not one of the choices", () => {
  expect(unresolvedPortfolio(new URLSearchParams("cartera-grupo=class:AX&cartera-categoria=Z&cartera-origen=erp"))).toEqual(["cartera-categoria", "cartera-origen"]);
  expect(unresolvedPortfolio(new URLSearchParams("cartera-grupo=eligibility:otra"))).toEqual(["cartera-grupo"]);
  expect(unresolvedPortfolio(new URLSearchParams("cartera-grupo=nada"))).toEqual(["cartera-grupo"]);
});
