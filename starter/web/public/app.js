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
let state = "ready";

function render() {
  const copy = messages[root.lang];
  document.title = copy.title;
  heading.textContent = copy.title;
  button.textContent = copy.button;
  status.textContent = copy[state];
}

function connect() {
  return connectPlugin({
    ...identity,
    onContext({ theme, locale }) {
      root.dataset.theme = theme;
      root.lang = locale;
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
    button.setAttribute("aria-disabled", "true");
    try {
      await bridge.invokePluginAction("demo.ping", {});
      state = "success";
    } catch {
      state = "failure";
    } finally {
      button.removeAttribute("aria-disabled");
      render();
    }
  });
}
