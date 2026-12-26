import { build } from "esbuild";
import { mkdir, readFile, writeFile } from "node:fs/promises";

await mkdir("build", { recursive: true });
const result = await build({
  entryPoints: ["view.js"],
  bundle: true,
  minify: true,
  write: false,
  format: "iife",
  target: "es2022",
  legalComments: "inline",
});
const html = (await readFile("view.html", "utf8")).replace(
  "<!-- app -->",
  () => "<script>" + result.outputFiles[0].text + "</script>",
);
if (Buffer.byteLength(html) > 256 * 1024)
  throw new Error("App exceeds the resource limit");
await writeFile("build/list.html", html);
