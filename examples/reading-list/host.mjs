import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import {
  Client,
  StreamableHTTPClientTransport,
} from "@modelcontextprotocol/client";
import {
  getToolUiResourceUri,
  RESOURCE_MIME_TYPE,
} from "@modelcontextprotocol/ext-apps/app-bridge";
import { build } from "esbuild";
import { chromium } from "playwright";

const endpoint = new URL(process.env.MCP_URL ?? "http://127.0.0.1:9876/mcp");
assert.equal(endpoint.hostname, "127.0.0.1", "Use a disposable loopback app");
assert.equal(endpoint.pathname, "/mcp");
const output = resolve(process.env.CAPTURE_DIR ?? "build/host");
await mkdir(output, { recursive: true });
const requests = [];
const bearer = process.env.MCP_BEARER;
delete process.env.MCP_BEARER;
const transport = new StreamableHTTPClientTransport(endpoint, {
  requestInit: { headers: bearer ? { Authorization: "Bearer " + bearer } : {} },
  fetch: async (url, options) => {
    if (options.body) requests.push(JSON.parse(options.body).method);
    return fetch(url, { ...options, redirect: "error" });
  },
});
const client = new Client(
  { name: "Toolframe test host", version: "0.1.0" },
  {
    capabilities: {
      extensions: {
        "io.modelcontextprotocol/ui": { mimeTypes: [RESOURCE_MIME_TYPE] },
      },
    },
  },
);
const shell = await readFile("host.html", "utf8");
const script = (
  await build({
    entryPoints: ["bridge.js"],
    bundle: true,
    minify: true,
    write: false,
  })
).outputFiles[0].text;
const browser = await chromium.launch({
  channel: process.env.CHROME_CHANNEL || "chromium",
});
const evidence = { requests, captures: [] };

async function run(html, result, theme, record) {
  const viewport = { width: 760, height: 530 };
  const page = await browser.newPage({
    viewport,
    deviceScaleFactor: 1,
    colorScheme: theme,
    locale: "en-US",
    recordVideo: record ? { dir: output, size: viewport } : undefined,
  });
  const network = [];
  await page.route("**/*", (route) => {
    network.push(route.request().method());
    return route.abort();
  });
  page.on("pageerror", (error) => console.error(error.message));
  await page.route("https://host.example.test/", (route) =>
    route.fulfill({ contentType: "text/html", body: shell }),
  );
  await page.goto("https://host.example.test/");
  await page.addScriptTag({ content: script });
  await page.evaluate((data) => window.mountPreview(data), {
    html,
    result,
    theme,
  });
  const preview = page.frameLocator("iframe");
  const row = preview.getByRole("button", { name: /Letters from Europa/ });
  await row.waitFor({ timeout: 8000 });
  await page.waitForFunction(
    () => document.querySelector("iframe").offsetHeight > 200,
  );
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(250);
  assert.equal(
    await preview
      .locator("body")
      .evaluate((el) => getComputedStyle(el).backgroundColor),
    "rgba(0, 0, 0, 0)",
  );
  const loaded = await page.locator("iframe").boundingBox();
  const selection = await row.boundingBox();
  const calls = requests.length;
  if (!record) await page.screenshot({ path: resolve(output, theme + ".png") });
  if (record) {
    await page.waitForTimeout(850);
    for (let step = 0; step <= 30; step++) {
      const x = 530 - ((530 - selection.x - 180) * step) / 30;
      const y = 416 - ((416 - selection.y - 36) * step) / 30;
      await page.mouse.move(x, y);
      await page.evaluate(
        ({ x, y }) => {
          Object.assign(document.querySelector("#pointer").style, {
            left: x + "px",
            top: y + "px",
          });
        },
        { x, y },
      );
      await page.waitForTimeout(20);
    }
    await page.mouse.click(selection.x + 180, selection.y + 36);
  } else {
    await row.click();
  }
  await page
    .locator("output")
    .filter({ hasText: "Letters from Europa" })
    .waitFor({ timeout: 4000 });
  await page.waitForTimeout(record ? 1900 : 250);
  assert.equal(await row.getAttribute("aria-pressed"), "true");
  if (!record)
    await page.screenshot({ path: resolve(output, theme + "-selected.png") });
  const events = await page.evaluate(() => window.events);
  assert.equal(
    events.filter((e) => e.method === "ui/update-model-context").length,
    1,
  );
  assert(!events.some((e) => e.method === "tools/call"));
  assert.equal(requests.length, calls);
  assert.deepEqual(network, []);
  const capture = {
    theme,
    record,
    viewport,
    loaded,
    selection,
    events,
    network,
    mcpRequestsAfterSelection: requests.length - calls,
  };
  if (!record) {
    await page.setViewportSize({ width: 400, height: 730 });
    await page.waitForFunction(
      (height) => document.querySelector("iframe").offsetHeight > height,
      loaded.height,
    );
    capture.narrow = await page.locator("iframe").boundingBox();
    // Let the child paint at the new height before capturing its bottom edge.
    await row.evaluate(async () => {
      await new Promise(requestAnimationFrame);
      await new Promise(requestAnimationFrame);
    });
    await page.screenshot({ path: resolve(output, theme + "-narrow.png") });
  }
  evidence.captures.push(capture);
  const video = page.video();
  await page.close();
  if (video) await video.saveAs(resolve(output, "selection.webm"));
}

try {
  await client.connect(transport);
  const tool = (await client.listTools()).tools.find(
    (item) => item.name === "reading-list__list",
  );
  assert(tool);
  const uri = getToolUiResourceUri(tool);
  assert(
    (await client.listResources()).resources.some((item) => item.uri === uri),
  );
  const [asset] = (await client.readResource({ uri })).contents;
  assert.equal(asset.mimeType, RESOURCE_MIME_TYPE);
  const result = await client.callTool({ name: tool.name, arguments: {} });
  assert(!result.isError);
  const marker = result._meta.testMarker;
  assert(
    marker &&
      !JSON.stringify([result.content, result.structuredContent]).includes(
        marker,
      ),
  );
  for (const theme of ["light", "dark"])
    await run(asset.text, result, theme, false);
  await run(asset.text, result, "light", true);
  const text = result.content[0].text;
  const fallback = await browser.newPage({
    viewport: { width: 760, height: 310 },
    colorScheme: "light",
  });
  await fallback.setContent(shell);
  await fallback.evaluate((value) => {
    document.querySelector("header span").textContent =
      "Toolframe · Text client";
    document.querySelector("section").remove();
    const plain = document.createElement("pre");
    plain.textContent = value;
    document.querySelector("iframe").replaceWith(plain);
  }, text);
  await fallback.screenshot({ path: resolve(output, "text.png") });
  await writeFile(
    resolve(output, "events.json"),
    JSON.stringify(evidence, null, 2),
  );
  assert.equal(requests.filter((m) => m === "tools/call").length, 1);
  console.log("App resource, context, resizing and text verified.", requests);
} finally {
  await client.close();
  await browser.close();
}
