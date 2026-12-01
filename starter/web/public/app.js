import { identity } from "./identity.js";
import { connectPlugin } from "./sdk/index.js";

const messages = {
  "en-US": {
    title: "Plugin diagnostics",
    button: "Check host connection",
    standalone: "Open this page in the Soha host to check the connection.",
    ready: "Connected to Soha.",
    success: "The host replied to the diagnostic action.",
    failure: "The host could not run the diagnostic action.",
  },
  "zh-CN": {
    title: "插件诊断",
    button: "检查宿主连接",
    standalone: "请在 Soha 宿主中打开此页面以检查连接。",
    ready: "已连接 Soha。",
    success: "宿主已响应诊断操作。",
    failure: "宿主未能执行诊断操作。",
  },
};

const root = document.documentElement;
const heading = document.querySelector("#heading");
const button = document.querySelector("#probe");
const status = document.querySelector("#status");
const allowedActions = new Set(["demo.ping"]);
let state = "ready";

function render() {
  const copy = messages[root.lang] ?? messages[(root.lang || "").startsWith("zh") ? "zh-CN" : "en-US"];
  document.title = copy.title;
  heading.textContent = copy.title;
  button.textContent = copy.button;
  status.textContent = copy[state];
}

function cssTokenName(name) {
  if (name.startsWith("--")) return name;
  return `--soha-${name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`;
}

function syncContext({ theme, locale, palette, tokens }) {
  if (theme) root.dataset.theme = theme;
  if (locale) root.lang = locale;
  if (palette && typeof palette === "string") root.dataset.palette = palette;
  const values = tokens && typeof tokens === "object" ? tokens : {};
  for (const [name, value] of Object.entries(values)) {
    if (typeof value === "string" || typeof value === "number") {
      root.style.setProperty(cssTokenName(name), String(value));
    }
  }
}

function connect() {
  return connectPlugin({
    ...identity,
    onContext(context) {
      syncContext(context);
      button.disabled = false;
      render();
    },
  });
}

let bridge;
try {
  bridge = connect();
} catch {
  state = "standalone";
  render();
}

if (bridge) {
  button.addEventListener("click", async () => {
    if (button.getAttribute("aria-disabled") === "true") return;
    const action = button.dataset.action ?? "demo.ping";
    if (!allowedActions.has(action)) {
      state = "failure";
      render();
      return;
    }
    button.setAttribute("aria-disabled", "true");
    try {
      await bridge.invokePluginAction(action, {});
      state = "success";
    } catch {
      state = "failure";
    } finally {
      button.removeAttribute("aria-disabled");
      render();
    }
  });
}
