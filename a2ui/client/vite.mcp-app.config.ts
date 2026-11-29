// The A2UI-in-MCP-Apps view: renderer + weather catalog + ext-apps App, as one
// self-contained HTML file (MCP Apps views cannot load other files). Built in
// this workspace so it shares the client's single @a2ui/web_core copy.
//
// @modelcontextprotocol/ext-apps is not declared here: it needs zod 4 as a
// peer and this workspace pins zod 3 for @a2ui/web_core, so npm refuses it.
// It resolves from the root node_modules (mcp-apps/views declares it, with
// zod 4), and the bundle ends up with both zod versions.
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

export default defineConfig({
  plugins: [viteSingleFile()],
  build: {
    outDir: "dist-mcp-app",
    emptyOutDir: true,
    target: "es2022",
    rolldownOptions: { input: "mcp-app.html" },
  },
});
