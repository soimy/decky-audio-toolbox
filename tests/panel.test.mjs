import assert from "node:assert/strict";
import test from "node:test";
import React, { act } from "react";
import * as jsx from "react/jsx-runtime";
import { createRoot } from "react-dom/client";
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
    ButtonItem: ({ onClick, disabled, children }) =>
      React.createElement("button", { disabled, onClick }, children),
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
  respond = callback;
  prompt = undefined;
  const root = createRoot(main);
  t.after(async () => {
    await act(async () => root.unmount());
  });
  await act(async () => root.render(plugin().content));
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
    return { output };
  });
  assert.match(main.textContent, /5\.1\.2 ch/);
  assert.match(find("7.1").textContent, /当前/);
  await act(async () => find("2.0").click());
  assert.match(find("2.0").textContent, /当前/);
  await act(async () => find("刷新").click());
  await act(async () => find("重新连接").click());
  assert.deepEqual(actions, [["test", "2.0"]]);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions[1], ["test", "restore"]);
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
