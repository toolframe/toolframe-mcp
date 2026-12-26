import {
  AppBridge,
  PostMessageTransport,
} from "@modelcontextprotocol/ext-apps/app-bridge";

window.mountPreview = async ({ html, result, theme }) => {
  const frame = document.querySelector("iframe");
  const target = frame.contentWindow;
  const events = (window.events = []);
  window.addEventListener("message", (event) => {
    if (event.source === target && event.data?.method)
      events.push({ method: event.data.method });
  });

  // Advertise only the ability to update context. There is no tool proxy.
  const bridge = new AppBridge(
    null,
    { name: "Toolframe test host", version: "0.1.0" },
    { updateModelContext: { text: {} } },
    { hostContext: { theme, displayMode: "inline", locale: "en-US" } },
  );
  bridge.oninitialized = async () => {
    await bridge.sendToolInput({ arguments: {} });
    await bridge.sendToolResult(result);
  };
  bridge.onsizechange = ({ height }) => {
    if (height > 0 && height < 2000) {
      frame.style.height = height + "px";
      events.push({ height });
    }
  };
  bridge.onupdatemodelcontext = async ({ content }) => {
    const [item] = content;
    if (item.type !== "text") throw new Error("Text context required");
    document.querySelector("output").textContent = item.text;
    events.push({ context: item.text });
    return {};
  };
  await bridge.connect(new PostMessageTransport(target, target));
  frame.srcdoc = html;
};
