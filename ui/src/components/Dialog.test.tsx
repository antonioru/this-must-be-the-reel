import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { Dialog } from "./Dialog";

// In 0.1.0 it did: a click on a language in Upload opened the question about its download and closed it again, so the list stayed at English
test("the tap that opens a dialog does not close it", () => {
  expect(renderToStaticMarkup(<Dialog title="A question" onClose={() => {}}>Yes?</Dialog>)).not.toContain("closedby");
});
