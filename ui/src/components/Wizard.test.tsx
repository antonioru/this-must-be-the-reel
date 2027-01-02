import { MantineProvider } from "@mantine/core";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test, vi } from "vitest";

vi.stubGlobal("location", { pathname: "/" }); // route.ts asks for both at once
vi.stubGlobal("addEventListener", () => {});
const { Opening, Wizard } = await import("./Wizard");
const html = (page: ReactNode) => renderToStaticMarkup(<MantineProvider>{page}</MantineProvider>);

test("a screen reader has a name for each step, also in one hand, where only the signs of the others show", () => {
  expect([...html(<Wizard stage="scenes" />).matchAll(/<button[^>]*? aria-(label|current)="(\w+)"/g)].map(([, , name]) => name)).toEqual(["Upload", "step", "Creative", "Export"]);
});

// In Creative and Export the message could be closed, and then "Opening…" stayed for ever
test("a step that could not be opened says why until it is tried again", () => {
  const page = (error: string | null) => html(<Opening stage="export" error={error} onAgain={() => {}} />);
  expect(page(null)).toContain("Opening…");
  expect(page("No answer.")).toMatch(/No answer\..*Try again/);
  expect(page("No answer.")).not.toMatch(/Opening…|Close/);
});
