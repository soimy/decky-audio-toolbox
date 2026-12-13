import { callable } from "@decky/api";
import { ButtonItem, ConfirmModal, PanelSectionRow, showModal, TextField, ToggleField } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { t } from "./i18n";

type Preset = { id: string; name: string; source: string; rig: string; preamp?: string };
export type EqDevice = {
  id: string;
  label: string;
  serial: string;
  running: boolean;
  supported: boolean;
  enabled?: boolean;
  preset?: Preset;
};
export type EQ = { devices: EqDevice[]; error?: string };
export type EqOperation = [string, string, string, "load" | "on" | "off" | "forget"];
type SearchResult = { total: number; count: number; items: Preset[]; error?: string };
const search = callable<[string, string, number, boolean], SearchResult>("search_eq");

const messages: Record<string, string> = {
  eq_failed: t("无法设置滤镜，请检查 PipeWire 和设备。", "Check PipeWire and the selected device."),
  eq_unsupported: t("设备不支持实时滤镜。", "Live filters unavailable on this device."),
  changed: t("设备已变化，请刷新。", "Device changed. Refresh and retry."),
  preferences: t("无法读取 EQ 设置。", "Could not read EQ preferences."),
  certificate: t(
    "无法验证 AutoEQ 服务器证书，请检查系统时间与受信任证书。",
    "Cannot verify the AutoEQ server certificate. Check the system clock and trusted certificates.",
  ),
  network: t(
    "无法连接 AutoEq。检查网络后重试，已保存的曲线仍可使用。",
    "AutoEq is unreachable. Saved profiles still work.",
  ),
  invalid_curve: t("曲线格式或参数无效，未应用。", "Rejected invalid profile data."),
};
const details = (p: Preset) => [p.source, p.rig, p.preamp].filter(Boolean).join(" · ");

function Picker({ device, busy, load }: { device: EqDevice; busy: boolean; load: (p: Preset) => void }) {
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
              ? messages[results.error] || messages.network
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
  device,
  busy,
  error,
  apply,
}: {
  device?: EqDevice;
  busy: boolean;
  error?: string;
  apply: (arg: EqOperation) => void;
}) {
  const [setup, setSetup] = useState(false);
  const [open, setOpen] = useState(false);
  const active = !!device?.enabled || (!device?.preset && setup);
  const preset = device?.preset;
  useEffect(() => {
    if (preset || device?.enabled === false) {
      setSetup(false);
      setOpen(false);
    }
  }, [preset?.id, device?.enabled]);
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
    <>
      <PanelSectionRow>
        <ToggleField
          label="AutoEQ"
          checked={active}
          disabled={busy || !device?.supported}
          description={
            !device?.supported
              ? messages.eq_unsupported
              : preset
                ? preset.name
                : active
                  ? t("选定预设后生效", "Choose a preset to apply EQ")
                  : undefined
          }
          onChange={(on) => {
            setOpen(false);
            if (preset) select(on ? "on" : "off");
            else setSetup(on);
          }}
        />
        {error && (
          <div role="alert" style={{ color: "#ffd299" }}>
            {messages[error] || messages.eq_failed}
          </div>
        )}
      </PanelSectionRow>
      {device?.supported && active && (
        <>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              description={preset && details(preset)}
              onClick={() => setOpen(!open)}
            >
              {open ? t("收起预设", "Close presets") : t("在线匹配与搜索", "Match & search online")}
            </ButtonItem>
          </PanelSectionRow>
          {open && <Picker device={device} busy={busy} load={(p) => select("load", p)} />}
          {preset ? (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={() => select("forget")}>
                {t("删除本机预设", "Forget preset")}
              </ButtonItem>
            </PanelSectionRow>
          ) : (
            device.enabled !== false && (
              <PanelSectionRow>
                <ButtonItem layout="below" disabled={busy} onClick={() => select("off")}>
                  {t("关闭现有 EQ", "Disable existing EQ")}
                </ButtonItem>
              </PanelSectionRow>
            )
          )}
        </>
      )}
    </>
  );
}
