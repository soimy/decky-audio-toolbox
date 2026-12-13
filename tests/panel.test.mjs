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
    Navigation: {},
    Focusable: ({ children, onCancelButton, onBlur, onKeyDown, role, "aria-label": label }) =>
      React.createElement(
        "div",
        {
          role,
          "aria-label": label,
          onBlur,
          onKeyDown: (event) => {
            if (event.key === "GamepadCancel" || (event.key === "Escape" && !onKeyDown))
              onCancelButton?.(event);
            else onKeyDown?.(event);
          },
        },
        children,
      ),
    DialogButton: ({
      children,
      disabled,
      onClick,
      ref,
      "aria-label": label,
      "aria-expanded": expanded,
      "aria-pressed": pressed,
    }) =>
      React.createElement(
        "button",
        { disabled, onClick, ref, "aria-label": label, "aria-expanded": expanded, "aria-pressed": pressed },
        children,
      ),
    TextField: ({ label, value, onChange }) =>
      React.createElement("input", { "aria-label": label, value, onChange }),
    ToggleField: ({ label, checked, disabled, onChange }) =>
      React.createElement(
        "button",
        { disabled, "aria-checked": checked, onClick: () => onChange(!checked) },
        label,
      ),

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
    assert.equal(name, "Audio Toolbox");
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
const tv = {
  token: "tv",
  index: 40,
  kind: "hdmi",
  label: "Test display",
  selected: true,
  channels: 8,
  format: base.format,
  serial: "50",
};
const headset = {
  token: "usb",
  index: 51,
  kind: "headphones",
  label: "USB headphones",
  selected: true,
  channels: 2,
  format: "s16le 2ch 44100Hz",
  serial: "9",
};
const main = document.querySelector("main");
const control = (label) => main.querySelector(`[aria-label="${label}"]`);
const clickIcon = (label) => act(async () => control(label).click());
const modeButtons = () => Array.from(control("声道模式").querySelectorAll("button"));
const currentMode = () => control("声道模式").querySelector('[aria-pressed="true"]')?.textContent;
async function choose(label, value) {
  const picker = control(label);
  assert.ok(picker && !picker.disabled);
  if (label !== "声道模式") await act(async () => picker.click());
  const group = label === "声道模式" ? picker : control("可选项");
  const item = Array.from(group.querySelectorAll("button")).find((el) => el.textContent === value);
  assert.ok(item);
  await act(async () => item.click());
}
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

test("the Decky plugin and its localized panel share the Audio Toolbox name", () => {
  respond = async () => false;
  const instance = plugin();
  try {
    assert.equal(instance.name, "Audio Toolbox");
    assert.equal(instance.titleView.props.children, "Audio Toolbox");
  } finally {
    instance.onDismount();
  }
});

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
    return { devices: [tv], output, pairing: { ip: "local" } };
  });
  assert.match(main.textContent, /5\.1\.2 ch/);
  assert.equal(currentMode(), "7.1");
  await choose("声道模式", "2.0");
  assert.equal(currentMode(), "2.0");
  await clickIcon("刷新状态");
  await act(async () => find("重新连接").click());
  assert.deepEqual(actions, [["test", "2.0", ""]]);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions[1], ["test", "restore", ""]);
});

test("toolbar, status, output changes and context-specific controls", async (t) => {
  let selected = "tv";
  const calls = [];
  await mount(t, async (route, token) => {
    if (route === "set_output") {
      calls.push(token);
      selected = token;
    }
    return {
      devices: [tv, headset].map((d) => ({ ...d, selected: d.token === selected })),
      output: selected === "tv" ? base : undefined,
      eq: { devices: [{ serial: "9", label: headset.label, supported: true }] },
    };
  });
  assert.deepEqual(
    [...main.querySelectorAll("button")].slice(0, 2).map((b) => b.getAttribute("aria-label")),
    ["刷新状态", "设置"],
  );
  assert.match(main.textContent, /Test display.*48 kHz.*输出设置.*工具箱/);
  assert.equal(find("连接功放"), undefined);
  assert.equal(find("AutoEQ"), undefined);
  assert.equal(control("输出设备").textContent, tv.label);
  await choose("输出设备", headset.label);
  assert.match(main.textContent, /耳机.*44.1 kHz/);
  assert.equal(control("声道模式"), null);
  assert.ok(find("AutoEQ"));
  assert.equal(find("Virtual Surround Sound"), undefined);
  assert.equal(find("重新连接"), undefined);
  await choose("输出设备", tv.label);
  assert.deepEqual(calls, ["usb", "tv"]);
  assert.equal(currentMode(), "7.1");
});

test("a single HDMI profile and non-headphone devices have no optional controls", async (t) => {
  let analog = false;
  await mount(t, async () =>
    analog
      ? { devices: [{ ...headset, kind: "speaker" }] }
      : { devices: [tv], output: { ...base, modes: ["7.1"] } },
  );
  assert.equal(control("声道模式"), null);
  assert.equal(control("输出设备").disabled, true);
  analog = true;
  await clickIcon("刷新状态");
  assert.equal(find("AutoEQ"), undefined);
  assert.equal(control("声道模式"), null);
  assert.equal(find("重新连接"), undefined);
});

test("a failed change shows the restored mode while an offline receiver stays hidden", async (t) => {
  await mount(t, async (route) => {
    if (route === "get_receiver") throw Error("offline");
    return {
      devices: [tv],
      pairing: { ip: "local" },
      output: { ...base, modes: ["2.0", "7.1"] },
      error: route === "set_mode" ? "rolled_back" : undefined,
    };
  });
  assert.deepEqual(
    modeButtons().map((o) => o.textContent),
    ["2.0", "7.1"],
  );
  await choose("声道模式", "2.0");
  assert.match(main.textContent, /已恢复原配置/);
  assert.doesNotMatch(main.textContent, /功放未连接|正在查询功放/);
  assert.equal(currentMode(), "7.1");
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
    return { devices: [tv], output: base, app: { ...app } };
  });
  assert.equal(find("按应用"), undefined);
  assert.doesNotMatch(main.textContent, /当前应用|Example|已记住/);
  await clickIcon("设置");
  assert.match(main.textContent, /应用偏好当前应用Example已记住未设置/);
  assert.ok(find("记住当前声道"));
  await act(async () => find("记住当前声道").click());
  await clickIcon("返回");
  assert.doesNotMatch(main.textContent, /当前应用|Example|已记住/);
  await clickIcon("设置");
  assert.match(main.textContent, /当前应用Example已记住7\.1/);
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
      d.enabled = args[3] !== "off";
    }
    return {
      devices: [headset],
      eq: { devices: [{ id: "other", serial: "7", running: true, supported: true }, { ...d }] },
    };
  });
  assert.equal(find("在线匹配"), undefined);
  await act(async () => find("AutoEQ").click());
  assert.equal(actions.length, 0);
  await act(async () => find("在线匹配").click());
  await act(async () => new Promise((r) => setTimeout(r, 15)));
  await act(async () => find("Example One").click());
  assert.equal(actions.length, 0);
  await act(async () => prompt.onOK());
  assert.deepEqual(actions[0], ["target", "9", "abc", "load"]);
  await act(async () => find("AutoEQ").click());
  assert.equal(find("在线匹配"), undefined);
  assert.deepEqual(actions[1], ["target", "9", "", "off"]);
});

test("pairing can retry a timeout, show read-only audio and verify again for ARC", async (t) => {
  const ip = "192.168.1.10";
  const attempts = [];
  const status = { devices: [tv], output: base, recovery: "idle" };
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
  await clickIcon("设置");
  const input = document.querySelector("input");
  await act(async () => {
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(input, ip);
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
  });
  await act(async () => find("验证并保存").click());
  assert.match(main.textContent, /功放查询超时/);
  await act(async () => find("验证并保存").click());
  assert.match(main.textContent, /TX-RZ50 · 只读/);
  assert.match(main.textContent, /重新验证 NRI/);
  assert.equal(find("恢复电视"), undefined);
  await clickIcon("返回");
  assert.match(main.textContent, /PCM/);
  assert.equal(find("恢复电视"), undefined);
  await clickIcon("设置");
  assert.equal(document.querySelector("input").value, ip);
  await act(async () => find("验证并保存").click());
  assert.deepEqual(attempts, [[ip], [ip], [ip]]);
  assert.doesNotMatch(main.textContent, /只读/);
  await clickIcon("返回");
  assert.ok(find("恢复电视"));
});

test("receiver recovery requires a separate confirmation", async (t) => {
  const actions = [];
  await mount(t, async (route, ...args) => {
    if (route === "get_receiver") return { state: "ok", channels: "7.1 ch" };
    if (route === "start_recovery") actions.push(args);
    return { devices: [tv], output: base, pairing: { ip: "local", recoverable: true }, recovery: "idle" };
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

test("settings contain the repository link and metadata and support controller back", async (t) => {
  let url;
  DFL.Navigation.NavigateToExternalWeb = (value) => {
    url = value;
  };
  await mount(t, async () => ({ devices: [tv], output: base }));
  assert.equal(control("局域网 IPv4 地址"), null);
  await clickIcon("设置");
  assert.equal(control("输出设备"), null);
  assert.ok(control("局域网 IPv4 地址"));
  assert.match(main.textContent, /Audio Toolbox.*v\d+\.\d+\.\d+.*作者.*soimy/);
  const repo = find("GitHub");
  await act(async () => repo.click());
  assert.equal(url, "https://github.com/soimy/decky-audio-toolbox");
  await act(async () =>
    repo.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })),
  );
  assert.equal(control("输出设备").textContent, tv.label);
});

function surroundBridge(t, streams, calls, direct = false) {
  const name = "Virtual Surround Sound";
  const enabled = new Set();
  window.DeckyPluginLoader = { plugins: [{ name }] };
  window.DeckyBackend = {
    call: async (path, plugin, method, ...args) => {
      assert.equal(path, "loader/call_plugin_method");
      assert.equal(plugin, name);
      if (method === "get_sinks")
        return [
          { index: headset.index, name: "USB" },
          { index: 99, name: "input.virtual-surround-sound" },
          ...(direct ? [{ index: 100, name: "input.virtual-sink" }] : []),
        ];
      if (method === "get_enabled_apps_list") return [...enabled];
      if (method === "get_sink_inputs") return structuredClone(streams);
      calls.push([method, ...args]);
      if (method === "set_sink_for_application") {
        streams.find((s) => String(s.index) === args[0]).sink = Number(args[1]);
      } else {
        if (method === "enable_for_app") enabled.add(args[0]);
        else if (method === "disable_for_app") enabled.delete(args[0]);
        else assert.fail(method);
        if (direct) streams.find((s) => s.name === args[0]).sink = enabled.has(args[0]) ? 99 : 100;
      }
      return true;
    },
  };
  t.after(() => {
    delete window.DeckyPluginLoader;
    delete window.DeckyBackend;
  });
}

test("VSS targets only the selected playback app and verifies the fallback routing", async (t) => {
  const streams = [
    { name: "Music", index: 1, sink: headset.index },
    { name: "Game", index: 2, sink: headset.index },
    { name: "Pinned", index: 3, sink: headset.index, target_object: "fixed" },
    { name: "TV app", index: 4, sink: tv.index },
  ];
  const calls = [];
  surroundBridge(t, streams, calls);
  await mount(t, async () => ({ devices: [headset], app: { name: "Game" } }));
  const toggle = () => find("Virtual Surround Sound");
  assert.equal(control("环绕声应用").textContent, "Game");
  await clickIcon("环绕声应用");
  assert.deepEqual(
    Array.from(control("可选项").querySelectorAll("button"), (o) => o.textContent),
    ["Music", "Game"],
  );
  await clickIcon("环绕声应用");
  await act(async () => toggle().click());
  assert.equal(toggle().getAttribute("aria-checked"), "true");
  await act(async () => toggle().click());
  assert.equal(toggle().getAttribute("aria-checked"), "false");
  assert.deepEqual(calls, [
    ["enable_for_app", "Game"],
    ["set_sink_for_application", "2", "99"],
    ["disable_for_app", "Game"],
    ["set_sink_for_application", "2", "51"],
  ]);
});

test("VSS respects its native routing and never activates without a stream", async (t) => {
  const streams = [],
    calls = [];
  surroundBridge(t, streams, calls, true);
  await mount(t, async () => ({ devices: [{ ...headset }] }));
  assert.equal(find("Virtual Surround Sound").disabled, true);
  streams.push({ name: "Game", index: 12, sink: headset.index });
  await clickIcon("刷新状态");
  await act(async () => find("Virtual Surround Sound").click());
  await act(async () => find("Virtual Surround Sound").click());
  assert.deepEqual(calls, [
    ["enable_for_app", "Game"],
    ["disable_for_app", "Game"],
  ]);
});

test("a stale device selection shows the system output and enables retry", async (t) => {
  const calls = [];
  await mount(t, async (route, token) => {
    if (route === "set_output") calls.push(token);
    return {
      devices: [tv, { ...headset, selected: false }],
      output: base,
      error: route === "set_output" ? "changed" : undefined,
    };
  });
  await choose("输出设备", headset.label);
  assert.equal(control("输出设备").textContent, tv.label);
  assert.equal(currentMode(), "7.1");
  assert.match(main.textContent, /输出设备已变化/);
  assert.deepEqual(calls, ["usb"]);
  await clickIcon("刷新状态");
  assert.doesNotMatch(main.textContent, /输出设备已变化/);
});

test("a hotplug before VSS activation cancels the write", async (t) => {
  const calls = [];
  surroundBridge(t, [{ name: "Game", index: 12, sink: headset.index }], calls);
  let swapped = false;
  await mount(t, async () => ({ devices: [swapped ? tv : headset] }));
  swapped = true;
  await act(async () => find("Virtual Surround Sound").click());
  assert.deepEqual(calls, []);
  assert.match(main.textContent, /未能确认音频流切换/);
});

test("inline output picker consumes the first cancel and returns focus without switching", async (t) => {
  const calls = [];
  await mount(t, async (route) => {
    calls.push(route);
    return { devices: [tv, { ...headset, selected: false }], output: base };
  });
  assert.equal(main.querySelector("select"), null);
  const trigger = control("输出设备");
  for (const key of ["GamepadCancel", "Escape"]) {
    await act(async () => trigger.click());
    assert.equal(trigger.getAttribute("aria-expanded"), "true");
    const option = control("可选项").querySelectorAll("button")[1];
    const cancel = new window.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
    await act(async () => {
      option.focus();
      option.dispatchEvent(cancel);
    });
    assert.equal(cancel.defaultPrevented, true);
    assert.equal(document.activeElement, trigger);
    assert.equal(control("可选项"), null);
    assert.equal(trigger.getAttribute("aria-expanded"), "false");
    assert.ok(find("重新连接"));
  }
  const next = new window.KeyboardEvent("keydown", { key: "GamepadCancel", bubbles: true, cancelable: true });
  trigger.dispatchEvent(next);
  assert.equal(next.defaultPrevented, false);
  assert.deepEqual(calls, ["get_status"]);
});

test("focusing a channel never switches it without activation", async (t) => {
  const calls = [];
  await mount(t, async (route, ...args) => {
    if (route === "set_mode") calls.push(args);
    return { devices: [tv], output: base };
  });
  await act(async () => modeButtons()[0].focus());
  assert.equal(currentMode(), "7.1");
  assert.deepEqual(calls, []);
});

test("the main panel only shows a receiver when it has readings", async (t) => {
  let info = { state: "ok", codec: "PCM", channels: "7.1 ch" };
  await mount(t, async (route) =>
    route === "get_receiver"
      ? info
      : {
          devices: [tv],
          output: base,
          pairing: { ip: "192.168.1.12", model: "TX-RZ50" },
        },
  );
  assert.match(main.textContent, /TX-RZ50/);
  for (const state of ["offline", "off", "mismatch", "no_signal"]) {
    info = { state, reason: "receiver_timeout" };
    await clickIcon("刷新状态");
    assert.doesNotMatch(main.textContent, /TX-RZ50|功放|未检测到/);
    assert.equal(main.querySelector('[role="alert"]'), null);
  }
  info = { state: "ok", codec: "PCM", channels: "7.1 ch" };
  await clickIcon("刷新状态");
  assert.match(main.textContent, /TX-RZ50/);
});

test("a single discovery fills an empty field and only explicit verification saves it", async (t) => {
  const ip = "192.168.1.22";
  const calls = [];
  await mount(t, async (route, ...args) => {
    if (route === "get_status") return { devices: [tv] };
    calls.push([route, ...args]);
    if (route === "search_receivers") return { items: [{ ip, model: "TX-RZ50" }] };
    if (route === "pair_receiver") return { devices: [tv], pairing: { ip, model: "TX-RZ50" } };
    return { state: "off" };
  });
  await clickIcon("设置");
  assert.deepEqual(calls, []);
  await act(async () => find("自动搜索功放").click());
  assert.equal(control("局域网 IPv4 地址").value, ip);
  assert.match(main.textContent, /已找到 TX-RZ50/);
  assert.deepEqual(calls, [["search_receivers"]]);
  await act(async () => find("验证并保存").click());
  assert.deepEqual(calls[1], ["pair_receiver", ip]);
});

test("search preserves existing IP, supports manual fallback and selects in the panel", async (t) => {
  const first = { ip: "192.168.1.1", model: "TX-RZ50" };
  const second = { ip: "192.168.1.2", model: "TX-NR6100" };
  const results = [
    { items: [] },
    { items: [], error: "search_failed" },
    { items: [second] },
    { items: [first, second] },
  ];
  const writes = [];
  await mount(t, async (route, ...args) => {
    if (route === "search_receivers") return results.shift();
    if (route === "get_receiver") return { state: "offline" };
    if (route === "pair_receiver") writes.push(args);
    return { devices: [tv], pairing: first };
  });
  await clickIcon("设置");
  const search = () => act(async () => find("自动搜索功放").click());
  const input = control("局域网 IPv4 地址");
  await search();
  assert.match(main.textContent, /未发现功放/);
  assert.equal(input.disabled, false);
  await search();
  assert.match(main.textContent, /无法搜索局域网/);
  await search();
  assert.equal(input.value, first.ip);
  await search();
  assert.ok(find("TX-RZ50 · 192.168.1.1"));
  await act(async () => find("TX-NR6100").click());
  assert.equal(input.value, second.ip);
  assert.deepEqual(writes, []);
  await clickIcon("返回");
  await clickIcon("设置");
  assert.equal(control("局域网 IPv4 地址").value, first.ip);
});
