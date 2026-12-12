import { callable } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DropdownItem,
  PanelSection,
  PanelSectionRow,
  showModal,
  TextField,
  ToggleField,
} from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { t } from "./i18n";

type Preset = { id: string; name: string; source: string; rig: string; preamp?: string };
type Device = {
  id: string;
  label: string;
  serial: string;
  running: boolean;
  supported: boolean;
  enabled?: boolean;
  preset?: Preset;
};
export type EQ = { devices: Device[]; error?: string };
export type EqOperation = [string, string, string, "load" | "on" | "off" | "forget"];
type SearchResult = { total: number; count: number; items: Preset[]; error?: string };
const search = callable<[string, string, number, boolean], SearchResult>("search_eq");

const messages: Record<string, string> = {
  eq_failed: t("无法设置滤镜，请检查 PipeWire 和设备。", "Check PipeWire and the selected device."),
  eq_unsupported: t("设备不支持实时滤镜。", "Live filters unavailable on this device."),
  changed: t("设备已变化，请刷新。", "Device changed. Refresh and retry."),
  preferences: t("无法读取 EQ 设置。", "Could not read EQ preferences."),
  network: t(
    "无法连接 AutoEq。检查网络后重试，已保存的曲线仍可使用。",
    "AutoEq is unreachable. Saved profiles still work.",
  ),
  invalid_curve: t("曲线格式或参数无效，未应用。", "Rejected invalid profile data."),
};
const details = (p: Preset) => [p.source, p.rig, p.preamp].filter(Boolean).join(" · ");

function Picker({ device, busy, load }: { device: Device; busy: boolean; load: (p: Preset) => void }) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const checked = useRef(-1);
  const [results, setResults] = useState<SearchResult>();
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(
      async () => {
        let answer: SearchResult;
        try {
          answer = await search(device.id, query, page, checked.current !== refresh);
          if (!cancelled && !answer.error) checked.current = refresh;
        } catch {
          answer = { error: "network", items: [], total: 0, count: 0 };
        }
        if (!cancelled) {
          setResults(answer);
          setLoading(false);
        }
      },
      query ? 320 : 0,
    );
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [device.id, query, page, refresh]);
  return (
    <>
      <PanelSectionRow>
        <TextField
          label={t("搜索 AutoEq", "Search AutoEq")}
          value={query}
          description={t("留空查看设备推荐。", "Leave blank for suggestions.")}
          onChange={(e) => {
            setPage(0);
            setQuery(e.target.value.slice(0, 96));
          }}
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <div role="status" style={{ fontSize: 13, color: "#b9d7e6", padding: "6px 0" }}>
          {loading
            ? t("正在匹配…", "Searching…")
            : results?.error
              ? messages[results.error]
              : results?.total
                ? t(
                    `找到 ${results.total} 项 · 第 ${page + 1}/${Math.ceil(results.total / 5)} 页`,
                    `${results.total} results · Page ${page + 1}/${Math.ceil(results.total / 5)}`,
                  )
                : t("未找到匹配项，请输入耳机型号。", "No match. Enter your headphone model.")}
        </div>
      </PanelSectionRow>
      {!loading &&
        results?.items.map((p) => (
          <PanelSectionRow key={p.id}>
            <ButtonItem layout="below" disabled={busy} description={details(p)} onClick={() => load(p)}>
              <span style={{ whiteSpace: "normal", overflowWrap: "anywhere" }}>{p.name}</span>
            </ButtonItem>
          </PanelSectionRow>
        ))}
      {page > 0 && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || loading} onClick={() => setPage(page - 1)}>
            {t("上一页", "Previous page")}
          </ButtonItem>
        </PanelSectionRow>
      )}
      {results && results.total > (page + 1) * 5 && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || loading} onClick={() => setPage(page + 1)}>
            {t("下一页", "Next page")}
          </ButtonItem>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={busy || loading}
          onClick={() => {
            setPage(0);
            setRefresh(refresh + 1);
          }}
        >
          {t("刷新在线列表", "Refresh online list")}
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
}

export function Equalizer({
  state,
  busy,
  error,
  apply,
}: {
  state: EQ;
  busy: boolean;
  error?: string;
  apply: (arg: EqOperation) => void;
}) {
  const [target, setTarget] = useState("");
  const [open, setOpen] = useState(false);
  const device =
    state.devices.find((d) => d.id === target) || state.devices.find((d) => d.running) || state.devices[0];
  const notice = error || state.error;
  function select(action: EqOperation[3], preset?: Preset) {
    if (!device) return;
    const run = () => apply([device.id, device.serial, preset?.id || "", action]);
    if (action === "load" || action === "forget" || !device.preset) {
      showModal(
        <ConfirmModal
          strTitle={
            action === "forget"
              ? t("删除本机预设", "Remove saved preset")
              : t("替换耳机滤镜", "Replace headset filter")
          }
          strDescription={[
            device.label,
            preset?.name,
            preset && details(preset),
            action === "forget"
              ? t("停用滤镜，删除此设备的记忆。", "Turn off EQ and forget this device.")
              : t(
                  "将替换该输出的滤镜槽 0。请确认耳机型号并先调低音量。",
                  "This replaces filter slot 0. Check the model and lower volume first.",
                ),
          ]
            .filter(Boolean)
            .join(" · ")}
          onOK={run}
        />,
      );
    } else run();
  }
  return (
    <PanelSection title="AutoEQ">
      {notice && (
        <PanelSectionRow>
          <div role="alert" style={{ color: "#ffd299" }}>
            {messages[notice] || messages.eq_failed}
          </div>
        </PanelSectionRow>
      )}
      {!device && !notice && (
        <PanelSectionRow>
          <div>{t("未找到立体声耳机或模拟输出。", "No stereo headset or analog output found.")}</div>
        </PanelSectionRow>
      )}
      {device && (
        <>
          <PanelSectionRow>
            {state.devices.length > 1 ? (
              <DropdownItem
                label={t("设备", "Device")}
                layout="below"
                rgOptions={state.devices.map((d) => ({ data: d.id, label: d.label }))}
                selectedOption={device.id}
                disabled={busy}
                onChange={(v) => {
                  setTarget(v.data);
                  setOpen(false);
                }}
              />
            ) : (
              <div style={{ fontWeight: 600 }}>{device.label}</div>
            )}
          </PanelSectionRow>
          {!device.supported ? (
            <PanelSectionRow>
              <div>{messages.eq_unsupported}</div>
            </PanelSectionRow>
          ) : (
            <>
              {device.preset && (
                <PanelSectionRow>
                  <ToggleField
                    label={device.preset.name}
                    disabled={busy}
                    checked={!!device.enabled}
                    description={details(device.preset)}
                    onChange={(v) => select(v ? "on" : "off")}
                  />
                </PanelSectionRow>
              )}
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  disabled={busy}
                  onClick={() => {
                    setTarget(device.id);
                    setOpen(!open);
                  }}
                >
                  {open ? t("收起预设", "Close presets") : t("在线匹配与搜索", "Match & search online")}
                </ButtonItem>
              </PanelSectionRow>
              {open && (
                <Picker key={device.id} device={device} busy={busy} load={(p) => select("load", p)} />
              )}
              {!device.preset && (
                <PanelSectionRow>
                  <ButtonItem
                    layout="below"
                    disabled={busy || device.enabled === false}
                    onClick={() => select("off")}
                  >
                    {device.enabled === false
                      ? t("EQ 已关闭", "EQ disabled")
                      : t("关闭现有 EQ", "Disable existing EQ")}
                  </ButtonItem>
                </PanelSectionRow>
              )}
              {device.preset && (
                <PanelSectionRow>
                  <ButtonItem layout="below" disabled={busy} onClick={() => select("forget")}>
                    {t("删除本机预设", "Forget preset")}
                  </ButtonItem>
                </PanelSectionRow>
              )}
            </>
          )}
        </>
      )}
    </PanelSection>
  );
}
