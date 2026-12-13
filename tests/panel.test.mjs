import assert from "node:assert/strict";
import test from "node:test";
import React, { act } from "react";
import * as jsx from "react/jsx-runtime";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<main></main>");
const document = dom.window.document;
let prompt,
  respond,
  visible = true;
Object.assign(globalThis, {
  document,
  window: dom.window,
  IS_REACT_ACT_ENVIRONMENT: true,
  SP_REACT: React,
  SP_JSX: jsx,
  DFL: {
    PanelSection: ({ title, children }) => React.createElement("section", {}, title, children),
    PanelSectionRow: "div",
    Router: {},
    TextField: ({ label, value, onChange }) =>
      React.createElement("input", { "aria-label": label, value, onChange }),
    DropdownItem: () => React.createElement("select"),
    ToggleField: ({ label, checked, disabled, onChange }) =>
      React.createElement("button", { disabled, onClick: () => onChange(!checked) }, label),

    ButtonItem: ({ onClick, disabled, children, description }) =>
      React.createElement("button", { disabled, onClick, title: description }, children),
    ConfirmModal: "dialog",
    showModal: (element) => {
      prompt = element.props;
    },
  },
});
window.LocalizationManager = { m_strLanguage: "schinese" };
window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit = {
  connect: (version, name) => {
    assert.equal(name, "HDMI Audio");
    return {
      _version: version,
      useQuickAccessVisible: () => visible,
      callable:
        (route) =>
        (...args) =>
          respond(route, ...args),
    };
  },
};
// Initialize the DOM before React's text input event detection.
const { createRoot } = await import("react-dom/client");
const plugin = (await import("../dist/index.js")).default;
const base = {
  token: "test",
  mode: "7.1",
  modes: ["2.0", "5.1", "7.1"],
  selected: true,
  monitor: "Example TV",
  muted: false,
  format: "s16le 8ch 48000Hz",
};
const main = document.querySelector("main");
const find = (text) => [...document.querySelectorAll("button")].find((el) => el.textContent.includes(text));

async function mount(t, callback) {
  respond = (route, ...args) => (route === "sync_app" ? false : callback(route, ...args));
  prompt = undefined;
  const root = createRoot(main);
  const instance = plugin();
  t.after(() => instance.onDismount());
  t.after(async () => {
    await act(async () => root.unmount());
  });
  await act(async () => root.render(instance.content));
  return root;
}

test("the hidden panel makes no requests", async (t) => {
  visible = false;
  await mount(t, () => {
    assert.fail("queried while hidden");
  });
  visible = true;
});

test("switch, refresh, receiver info and recovery confirmation", async (t) => {
  const actions = [];
  let output = base;
  await mount(t, async (route, ...args) => {
    if (route === "get_receiver") return { state: "ok", codec: "PCM", speakers: "5.1.2 ch" };
    if (route === "set_mode") {
      actions.push(args);
      output = { ...base, mode: args[1] === "restore" ? "2.0" : args[1] };
    }
    return { output, pairing: { ip: "local" } };
  });
  assert.match(main.textContent, /5\.1\.2 ch/);
  assert.match(find("7.1").textContent, /当前/);
  await act(async () => find("2.0").click());
  assert.match(find("2.0").textContent, /当前/);
  await act(async () => find("刷新").click());
  await act(async () => find("重新连接").click());
  assert.deepEqual(actions, [["test", "2.0", ""]]);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions[1], ["test", "restore", ""]);
});

test("headset default requires explicit confirmation", async (t) => {
  await mount(t, async (route) =>
    route === "get_receiver" ? { state: "off" } : { output: { ...base, selected: false } },
  );
  assert.equal(find("7.1"), undefined);
  await act(async () => find("设为默认").click());
  assert.ok(prompt.onOK);
});

test("a failed change keeps the restored mode visible and reports receiver failures independently", async (t) => {
  await mount(t, async (route) => {
    if (route === "get_receiver") throw Error("offline");
    return {
      pairing: { ip: "local" },
      output: { ...base, modes: ["2.0", "7.1"] },
      error: route === "set_mode" ? "rolled_back" : undefined,
    };
  });
  assert.equal(find("5.1").disabled, true);
  await act(async () => find("2.0").click());
  assert.match(main.textContent, /已恢复原配置/);
  assert.match(main.textContent, /功放未连接/);
  assert.match(find("7.1").textContent, /当前/);
});

test("selecting the current mode saves it for the active app, with separate forget and pause actions", async (t) => {
  const calls = [];
  const app = { key: "steam:27", name: "Example", enabled: true };
  await mount(t, async (route, ...args) => {
    if (route === "set_mode") {
      calls.push(args);
      app.saved = args[1];
    }
    if (route === "edit_preference") {
      calls.push(args);
      delete app.saved;
    }
    return { output: base, app: { ...app } };
  });
  await act(async () => find("7.1").click());
  await act(async () => find("忘记当前应用").click());
  await act(async () => find("按应用").click());
  assert.deepEqual(calls, [
    ["test", "7.1", "steam:27"],
    ["steam:27", "forget"],
    ["steam:27", "pause"],
  ]);
});

test("AutoEq search only downloads the selected profile after confirmation", async (t) => {
  const actions = [];
  const d = { id: "target", serial: "9", supported: true, label: "Example USB" };
  const profile = { id: "abc", name: "Example One", source: "Lab", rig: "test" };
  await mount(t, async (route, ...args) => {
    if (route === "search_eq") return { items: [profile], total: 1, count: 1 };
    if (route === "set_eq") {
      actions.push(args);
      d.preset = profile;
      d.enabled = true;
    }
    return { eq: { devices: [d] }, output: base };
  });
  await act(async () => find("在线匹配").click());
  await act(async () => new Promise((r) => setTimeout(r, 15)));
  await act(async () => find("Example One").click());
  assert.equal(actions.length, 0);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions[0], ["target", "9", "abc", "load"]);
  await act(async () => find("Example One").click());
  assert.deepEqual(actions[1], ["target", "9", "", "off"]);
});

test("pairing can retry a timeout, show read-only audio and verify again for ARC", async (t) => {
  const ip = "192.168.1.10";
  const attempts = [];
  const status = { output: base, recovery: "idle" };
  await mount(t, async (route, ...args) => {
    if (route === "pair_receiver") {
      attempts.push(args);
      if (attempts.length === 1) return { ...status, pairError: "pair_timeout" };
      const readOnly = attempts.length === 2;
      status.pairing = { ip, model: "TX-RZ50", readOnly, recoverable: !readOnly };
    }
    if (route === "get_receiver") {
      return { state: "ok", codec: "PCM", channels: "7.1 ch", readOnly: status.pairing.readOnly };
    }
    return { ...status };
  });
  await act(async () => find("连接功放").click());
  const input = document.querySelector("input");
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(input, ip);
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
  });
  await act(async () => find("验证并保存").click());
  assert.match(main.textContent, /功放查询超时/);
  await act(async () => find("验证并保存").click());
  assert.match(main.textContent, /PCM/);
  assert.match(find("编辑连接").title, /TX-RZ50 · 只读/);
  assert.match(main.textContent, /未响应 NRI/);
  assert.equal(find("恢复电视"), undefined);
  await act(async () => find("编辑连接").click());
  await act(async () => find("验证并保存").click());
  assert.deepEqual(attempts, [[ip], [ip], [ip]]);
  assert.equal(find("编辑连接").title, "TX-RZ50");
  assert.ok(find("恢复电视"));
});

test("receiver recovery requires a separate confirmation", async (t) => {
  const actions = [];
  await mount(t, async (route, ...args) => {
    if (route === "get_receiver") return { state: "ok", channels: "7.1 ch" };
    if (route === "start_recovery") actions.push(args);
    return { output: base, pairing: { ip: "local", recoverable: true }, recovery: "idle" };
  });
  await act(async () => find("恢复电视").click());
  assert.equal(actions.length, 0);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions, [["test"]]);
});

test("the plugin observes the main app with its panel closed and stops on unload", async () => {
  const samples = [];
  visible = false;
  const savedTimer = window.setInterval;
  const savedClear = window.clearInterval;
  let tick;
  window.setInterval = (fn) => {
    tick = fn;
    return 8;
  };
  window.clearInterval = (id) => {
    assert.equal(id, 8);
  };
  respond = async (route, ...args) => {
    if (route === "sync_app") samples.push(args);
    return false;
  };
  DFL.Router.MainRunningApp = { appid: 25, display_name: "Youtube" };
  const instance = plugin();
  await Promise.resolve();
  DFL.Router.MainRunningApp = undefined;
  await tick();
  instance.onDismount();
  await tick();
  assert.deepEqual(samples, [
    ["25", "Youtube"],
    ["", ""],
  ]);
  window.setInterval = savedTimer;
  window.clearInterval = savedClear;
  visible = true;
});
