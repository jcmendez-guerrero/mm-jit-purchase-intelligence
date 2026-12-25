// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { SecondFactorResult } from "../../src/app/SecondFactorResult";
import "../../src/i18n";

afterEach(cleanup);

describe("SecondFactorResult (T100)", () => {
  it.each([
    ["/segundo-factor", "Segundo factor verificado"],
    ["/segundo-factor?error=1", "No se ha podido verificar el segundo factor"],
  ])("tells the result at %s and sends the person back to the other tab", (url, title) => {
    render(
      <MemoryRouter initialEntries={[url]}>
        <SecondFactorResult />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { name: title })).toBeTruthy();
    expect(screen.getByText(/Cierra esta pestaña/)).toBeTruthy();
  });
});
