// A2UI inside MCP Apps (?mcp=a2ui), Scripted mode: the MCP Apps pane talks to
// the server variant whose single ui:// view is the A2UI renderer. Same tool
// calls as the MCP Apps side; clicks go to the app-only ui_action tool.
import { expect, test } from "@playwright/test";
import { SCENARIOS, click, expectVisible, logKinds, mcpViews, openHarness, run } from "./harness";

const MCP_A2UI = "side=mcp&mcp=a2ui";

for (const scenario of SCENARIOS.filter((s) => s.id !== "S5")) {
  test(`A2UI view ${scenario.id} ${scenario.title}`, async ({ page }) => {
    await openHarness(page, `${MCP_A2UI}&scenario=${scenario.id}`);
    await expect(page.getByTestId("pane-title-mcp")).toHaveText("MCP Apps, A2UI view");
    await run(page);
    for (const step of scenario.steps.mcp) {
      if (step.kind === "click") await click(page, "mcp", step.label);
      await expectVisible(page, "mcp", step.expect);
    }
    await expectVisible(page, "mcp", ["Weather data by Open-Meteo.com"]);
  });
}

test("A2UI view: a picker click calls ui_action and redraws in place", async ({ page }) => {
  await openHarness(page, `${MCP_A2UI}&scenario=S2`);
  await run(page);
  await click(page, "mcp", "Illinois");
  await expectVisible(page, "mcp", ["Springfield, Illinois, United States"]);
  expect(mcpViews(page)).toHaveLength(1); // same view, no new tool call from the model
  const kinds = await logKinds(page, "mcp");
  expect(kinds).toContain("ui/update-model-context");
  expect(await page.getByTestId("log-mcp").textContent()).toContain("ui_action");
});
