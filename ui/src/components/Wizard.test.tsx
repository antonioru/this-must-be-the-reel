import { MantineProvider } from "@mantine/core";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test, vi } from "vitest";

vi.stubGlobal("location", { pathname: "/" }); // route.ts asks for both at once
vi.stubGlobal("addEventListener", () => {});
const { Wizard } = await import("./Wizard");

test("a screen reader has a name for each step, also in one hand, where only the signs of the others show", () => {
  const page = renderToStaticMarkup(<MantineProvider><Wizard stage="scenes" /></MantineProvider>);
  expect([...page.matchAll(/<button[^>]*? aria-(label|current)="(\w+)"/g)].map(([, , name]) => name)).toEqual(["Upload", "step", "Creative", "Export"]);
});
