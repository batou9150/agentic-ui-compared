// A2UI inside MCP Apps: one MCP App view that is an A2UI renderer.
//
// The MCP server ships this file as its only ui:// resource (MCP_APPS_UI=a2ui,
// mcp-apps/server/src/mcp_apps_server/a2ui_server.py). Tool results carry A2UI
// messages as embedded `application/a2ui+json` resources; the official
// MessageProcessor applies them with the same weather catalog as the A2UI
// client. A click calls the app-only `ui_action` tool through the host and
// applies the A2UI messages it returns, then tells the model what changed.
import "@a2ui/lit";
import { injectBasicCatalogStyles, setMarkdownRenderer } from "@a2ui/web_core/catalogs/basic/v1";
import { MessageProcessor, type ActionPayload } from "@a2ui/web_core/v1_0";
import type { CallToolResult } from "@modelcontextprotocol/client";
import { App, applyDocumentTheme, type McpUiHostContext } from "@modelcontextprotocol/ext-apps";
import { weatherCatalog } from "./catalog";
import { renderMarkdown } from "./markdown";

const A2UI_MIME_TYPES = new Set(["application/a2ui+json", "application/json+a2ui"]);
type Message = Record<string, unknown>;

setMarkdownRenderer(renderMarkdown);
injectBasicCatalogStyles(document);

const root = document.getElementById("root")!;
const app = new App({ name: "Weather (A2UI)", version: "0.1.0" }, {}, { autoResize: true });
const processor = new MessageProcessor([weatherCatalog], (action) => void onAction(action));

processor.onSurfaceCreated((surface) => {
  const box = document.createElement("div");
  box.className = "surface";
  box.dataset.testid = `surface-${surface.id}`;
  const el = document.createElement("a2ui-surface") as HTMLElement & { surface: unknown };
  el.surface = surface;
  box.append(el);
  root.querySelector("[data-testid=view-loading]")?.remove();
  root.append(box);
});

/** The A2UI messages embedded in a tool result. */
export function a2uiMessages(result: CallToolResult): Message[] {
  const out: Message[] = [];
  for (const c of result.content ?? []) {
    if (c.type !== "resource" || !("text" in c.resource)) continue;
    if (!A2UI_MIME_TYPES.has(c.resource.mimeType ?? "")) continue;
    const parsed: unknown = JSON.parse(c.resource.text);
    out.push(...((Array.isArray(parsed) ? parsed : [parsed]) as Message[]));
  }
  return out;
}

function textOf(result: CallToolResult): string {
  return (result.content ?? [])
    .map((c) => (c.type === "text" ? c.text : ""))
    .join("\n")
    .trim();
}

function showError(message: string): void {
  const p = document.createElement("p");
  p.className = "error";
  p.dataset.testid = "view-error";
  p.textContent = message;
  root.append(p);
}

function apply(result: CallToolResult): void {
  // A data-only call (show_ui=false) still gets a view from the host, since
  // the tool is linked to this resource: leave it empty rather than loading.
  root.querySelector("[data-testid=view-loading]")?.remove();
  if (result.isError) return showError(textOf(result) || "Something went wrong.");
  const messages = a2uiMessages(result);
  if (!messages.length) return;
  try {
    processor.processMessages(messages as never);
  } catch (error) {
    showError(`Invalid A2UI: ${(error as Error).message}`);
  }
}

async function onAction(action: ActionPayload): Promise<void> {
  const box = root.querySelector<HTMLElement>(`[data-testid="surface-${action.surfaceId}"]`);
  box?.setAttribute("aria-busy", "true");
  try {
    const result = await app.callServerTool({
      name: "ui_action",
      arguments: { surface_id: action.surfaceId, name: action.name, context: action.context },
    });
    apply(result);
    const note = textOf(result);
    if (!result.isError && note) {
      await app.updateModelContext({ content: [{ type: "text", text: note }] });
    }
  } catch (error) {
    showError(`Update failed: ${(error as Error).message}`);
  } finally {
    box?.removeAttribute("aria-busy");
  }
}

// The host owns the look: its theme and style variables, mapped onto the
// A2UI renderer's variables (the basic catalog reads --a2ui-color-*).
const VARIABLE_MAP: Record<string, string[]> = {
  "--color-background-primary": ["--a2ui-color-background", "--a2ui-color-surface"],
  "--color-background-secondary": ["--a2ui-color-secondary", "--a2ui-color-input"],
  "--color-text-primary": ["--a2ui-color-on-background", "--a2ui-color-on-surface", "--a2ui-color-on-input"],
  "--color-border-primary": ["--a2ui-color-border"],
  "--color-ring-primary": ["--a2ui-color-primary"],
};

function applyHostContext(ctx: McpUiHostContext): void {
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
    document.documentElement.classList.toggle("a2ui-dark", ctx.theme === "dark");
    document.documentElement.classList.toggle("a2ui-light", ctx.theme !== "dark");
  }
  const vars = ctx.styles?.variables ?? {};
  for (const [host, targets] of Object.entries(VARIABLE_MAP)) {
    const value = vars[host as keyof typeof vars];
    if (value) for (const t of targets) document.documentElement.style.setProperty(t, value);
  }
}

app.onhostcontextchanged = (ctx) => applyHostContext(ctx);
app.ontoolinput = () => {
  if (!root.childElementCount) {
    const p = document.createElement("p");
    p.className = "muted";
    p.dataset.testid = "view-loading";
    p.textContent = "Loading…";
    root.append(p);
  }
};
app.ontoolresult = (result) => apply(result as CallToolResult);
app.onerror = console.error;

await app.connect();
const ctx = app.getHostContext();
if (ctx) applyHostContext(ctx);
