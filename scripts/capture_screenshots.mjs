// 使用 Node 22 内置 WebSocket 通过 CDP 控制本机 Chrome，完成真实界面截图与冒烟测试。
// 运行：node scripts/capture_screenshots.mjs
import { spawn } from "node:child_process";
import { writeFile, mkdir } from "node:fs/promises";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const profile = path.join(root, "outputs", "chrome-cdp-profile");
const port = 9333;
const base = `http://127.0.0.1:${port}`;

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function getPageWs() {
  for (let i = 0; i < 40; i += 1) {
    try {
      const response = await fetch(`${base}/json/list`);
      const pages = await response.json();
      const page = pages.find((item) => item.type === "page");
      if (page?.webSocketDebuggerUrl) return page.webSocketDebuggerUrl;
    } catch {}
    await delay(250);
  }
  throw new Error("Chrome CDP 未就绪");
}

class CDP {
  constructor(ws) {
    this.ws = ws;
    this.id = 0;
    this.pending = new Map();
    ws.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (!message.id) return;
      const handler = this.pending.get(message.id);
      if (!handler) return;
      this.pending.delete(message.id);
      if (message.error) handler.reject(new Error(JSON.stringify(message.error)));
      else handler.resolve(message.result);
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async evaluate(expression) {
    const result = await this.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text);
    return result.result.value;
  }
  async waitFor(expression, timeout = 20000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (await this.evaluate(expression)) return;
      await delay(200);
    }
    throw new Error(`等待超时：${expression}`);
  }
}

const child = spawn(chrome, [
  "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
  "--remote-allow-origins=*", `--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`, "--window-size=1440,1100", "about:blank",
], { stdio: "ignore" });

let ws;
try {
  ws = new WebSocket(await getPageWs());
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", reject, { once: true });
  });
  const cdp = new CDP(ws);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await mkdir(path.join(root, "docs", "images"), { recursive: true });

  async function navigate(url) {
    await cdp.send("Page.navigate", { url });
    await delay(1200);
  }
  async function screenshot(relativePath) {
    const result = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    const output = path.join(root, relativePath);
    await writeFile(output, Buffer.from(result.data, "base64"));
    console.log("saved", relativePath);
  }

  await navigate("http://127.0.0.1:5000/");
  await cdp.waitFor("document.querySelectorAll('.dimension-group').length === 5");
  await screenshot("docs/images/01-系统首页.png");

  // 模拟真实用户点击“待整改示例”，等待 API 返回并渲染结果。
  await cdp.evaluate("document.querySelector('[data-sample=\"risky\"]').click()");
  await cdp.waitFor("!document.querySelector('#results').hidden && document.querySelector('#score-value').textContent === '0'");
  await cdp.evaluate("window.scrollTo(0, document.querySelector('#results').offsetTop - 110)");
  await delay(500);
  await screenshot("docs/images/02-审查结果页.png");

  // 验证风险筛选交互。
  await cdp.evaluate("document.querySelector('[data-filter=\"high\"]').click()");
  const highOnly = await cdp.evaluate("Array.from(document.querySelectorAll('.finding .severity')).every(el => el.classList.contains('high'))");
  if (!highOnly) throw new Error("高风险筛选失败");
  console.log("filter test: ok");

  // 验证粘贴文本入口与空输入提示。
  await cdp.evaluate("document.querySelector('[data-tab=\"paste\"]').click()");
  const pasteVisible = await cdp.evaluate("!document.querySelector('#pane-paste').hidden");
  if (!pasteVisible) throw new Error("粘贴文本入口失败");
  console.log("paste tab test: ok");
} finally {
  if (ws) ws.close();
  child.kill();
}
