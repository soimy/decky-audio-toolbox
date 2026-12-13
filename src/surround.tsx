import { callable } from "@decky/api";
import { PanelSectionRow, ToggleField } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import type { Device } from "./audio";
import { t } from "./i18n";
import { Choice, Notice } from "./panel";

const name = "Virtual Surround Sound";
type Sink = { name: string; index: number };
type Stream = { name: string; index: number; sink: number; target_object?: string };
type Methods = {
  get_sinks: [[], Sink[]];
  get_sink_inputs: [[], Stream[]];
  get_enabled_apps_list: [[], string[]];
  enable_for_app: [[string], boolean];
  disable_for_app: [[string], boolean];
  set_sink_for_application: [[string, string], boolean];
};

// @decky/api scopes callable() to this plugin. Keep the optional Decky Loader
// bridge isolated and use only the methods exposed by the running VSS plugin.
const host = window as Window & {
  DeckyPluginLoader?: { plugins: { name: string }[] };
  DeckyBackend?: {
    call: (path: string, plugin: string, method: string, ...args: string[]) => Promise<unknown>;
  };
};
const installed = () =>
  !!host.DeckyBackend?.call && host.DeckyPluginLoader?.plugins?.some((p) => p.name === name);
const read = callable<[], { devices: Device[] }>("get_status");

async function vss<K extends keyof Methods>(method: K, ...args: Methods[K][0]): Promise<Methods[K][1]> {
  if (!installed()) throw Error("unavailable");
  return (await host.DeckyBackend!.call("loader/call_plugin_method", name, method, ...args)) as Methods[K][1];
}

async function snapshot(device: Device) {
  const [sinks, inputs, enabled] = await Promise.all([
    vss("get_sinks"),
    vss("get_sink_inputs"),
    vss("get_enabled_apps_list"),
  ]);
  if (!Array.isArray(sinks) || !Array.isArray(inputs) || !Array.isArray(enabled)) {
    throw Error("unavailable");
  }
  const surround = sinks.find((s) => s.name === "input.virtual-surround-sound")?.index;
  const direct = sinks.find((s) => s.name === "input.virtual-sink")?.index;
  const streams = inputs.filter(
    (s) =>
      s.name &&
      !s.target_object?.trim() &&
      (s.sink === device.index || s.sink === surround || s.sink === direct),
  );
  const apps = [...new Set(streams.map((s) => s.name))];
  return { surround, direct, streams, apps, enabled };
}

type Snapshot = Awaited<ReturnType<typeof snapshot>>;
function routed(state: Snapshot, app: string, on: boolean) {
  const streams = state.streams.filter((s) => s.name === app);
  return streams.length > 0 && streams.every((s) => (s.sink === state.surround) === on);
}

async function toggle(device: Device, app: string, on: boolean) {
  const before = await snapshot(device);
  if (
    before.surround === undefined ||
    !before.apps.includes(app) ||
    !(await read()).devices.some((d) => d.selected && d.token === device.token)
  ) {
    throw Error("changed");
  }
  if (!(await vss(on ? "enable_for_app" : "disable_for_app", app))) throw Error("failed");
  let after = await snapshot(device);
  // VSS 0.0.5 skips routing when its optional passthrough sink is absent.
  // Use its own routing API for the same unpinned streams only.
  if (after.direct === undefined && after.surround === before.surround && !routed(after, app, on)) {
    const target = on ? before.surround : device.index;
    for (const stream of after.streams) {
      if (
        stream.name === app &&
        stream.sink !== target &&
        before.streams.some((s) => s.index === stream.index && s.name === app)
      ) {
        await vss("set_sink_for_application", String(stream.index), String(target));
      }
    }
    after = await snapshot(device);
  }
  if (after.enabled.includes(app) !== on || !routed(after, app, on)) throw Error("failed");
  return after;
}

export function Surround({
  device,
  app,
  busy,
  setBusy,
}: {
  device: Device;
  app?: string;
  busy: boolean;
  setBusy: (saving: boolean) => void;
}) {
  const [state, setState] = useState<Snapshot>();
  const [target, setTarget] = useState("");
  const [error, setError] = useState("");
  const working = useRef(false);
  const available = installed();
  useEffect(() => {
    if (!available) return;
    let cancelled = false;
    let polling = false;
    async function refresh() {
      if (polling || working.current) return;
      polling = true;
      try {
        const result = await snapshot(device);
        if (!cancelled && !working.current) {
          setState(result);
          setError("");
        }
      } catch {
        if (!cancelled) setError(t("无法读取虚拟环绕声状态。", "Surround status unavailable."));
      } finally {
        polling = false;
      }
    }
    void refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [device, available]);

  if (!available) return null;
  const apps = state?.apps ?? [];
  const selected = apps.includes(target) ? target : apps.find((a) => a === app) || apps[0];
  const enabled = !!state && !!selected && state.enabled.includes(selected);
  const ready = state?.surround !== undefined && !!selected;
  const mismatch = state && ready && !routed(state, selected, enabled);

  async function change(on: boolean) {
    if (!ready || working.current) return;
    working.current = true;
    setBusy(true);
    try {
      setState(await toggle(device, selected, on));
      setError("");
    } catch {
      setError(t("未能确认音频流切换，请刷新后重试。", "Could not verify routing. Refresh and retry."));
    } finally {
      working.current = false;
      setBusy(false);
    }
  }

  return (
    <>
      {apps.length > 1 && (
        <PanelSectionRow>
          <Choice
            label={t("环绕声应用", "Surround app")}
            value={selected}
            disabled={busy}
            onChange={setTarget}
            options={apps.map((a) => ({ value: a, label: a }))}
          />
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ToggleField
          label={name}
          checked={enabled}
          disabled={busy || !ready}
          description={
            !state && !error
              ? t("正在读取…", "Checking…")
              : state?.surround === undefined
                ? t("虚拟输出不可用", "Virtual output unavailable")
                : !selected
                  ? t("请先在应用中播放音频", "Start playback in an app")
                  : apps.length === 1
                    ? selected
                    : undefined
          }
          onChange={(v) => void change(v)}
        />
        {error || mismatch ? (
          <Notice warning>
            {error ||
              t(
                "实际输出与插件设置不同，请重新切换。",
                "Routing differs from the saved setting. Toggle again.",
              )}
          </Notice>
        ) : null}
      </PanelSectionRow>
    </>
  );
}
