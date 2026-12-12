import { callable, definePlugin, useQuickAccessVisible } from "@decky/api";
import { ButtonItem, ConfirmModal, PanelSection, PanelSectionRow, showModal } from "@decky/ui";
import { useEffect, useRef, useState } from "react";

type Mode = "2.0" | "5.1" | "7.1";
type Action = Mode | "restore";
type Output = {
  token: string;
  monitor: string;
  port: string;
  mode: Mode;
  modes: Mode[];
  selected: boolean;
  muted: boolean;
  format: string;
};
type Status = { output?: Output; error?: string };
type Receiver = {
  state: "ok" | "no_signal" | "offline" | "mismatch" | "off";
  source?: string;
  codec?: string;
  rate?: string;
  channels?: string;
  listening?: string;
  speakers?: string;
};

const read = callable<[], Status>("get_status");
const change = callable<[string, Action], Status>("set_mode");
const readReceiver = callable<[string], Receiver>("get_receiver");
const modes: Mode[] = ["2.0", "5.1", "7.1"];

function language() {
  const steam = (window as Window & { LocalizationManager?: { m_strLanguage?: string } })
    .LocalizationManager?.m_strLanguage;
  return /^(zh|[st]chinese)/i.test(steam || navigator.language);
}

const zh = language();
const t = (cn: string, en: string) => (zh ? cn : en);
const errors: Record<string, string> = {
  no_hdmi: t("未找到已启用的 HDMI PCM 输出。", "No active HDMI PCM output found."),
  ambiguous: t(
    "检测到多个 HDMI 输出，请先在系统中选择。",
    "Select an HDMI output in system settings first.",
  ),
  pulse: t("无法读取音频服务，请刷新。", "Audio service unavailable. Refresh to retry."),
  no_pactl: t("系统缺少 pactl。", "pactl is missing."),
  busy: t("正在切换或唤醒，请稍后刷新。", "Audio is busy. Refresh after resume."),
  lock: t("无法锁定音频设置。", "Cannot lock audio settings."),
  changed: t("输出设备已变化，请重新选择。", "Output changed. Select again."),
  unsupported: t("当前端口不支持此模式。", "Mode unavailable on this port."),
  not_default: t("请先选用 HDMI 输出。", "Select HDMI as the output first."),
  rolled_back: t("切换失败，已恢复原配置。", "Switch failed. Previous profile restored."),
  rollback_failed: t("自动恢复失败，请检查系统音频设置。", "Restore failed. Check system audio settings."),
  verify: t("无法确认输出状态，请刷新。", "Could not verify output. Refresh to check."),
  offline: t("功放未连接或配置无效", "Receiver offline or invalid configuration"),
  mismatch: t("功放身份不匹配", "Receiver identity mismatch"),
  no_signal: t("未检测到数字音频", "No digital signal reported"),
};
const accent = "#68e6d1";

function Icon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      width="1em"
      height="1em"
      aria-hidden
    >
      <path d="M2 6h20v8l-4 4H6l-4-4Z M6 10v3m4-3v3m4-3v3m4-3v3" />
    </svg>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        display: "flex",
        gap: 8,
        justifyContent: "space-between",
        alignItems: "baseline",
        lineHeight: "19px",
        padding: "3px 0",
        fontSize: 13,
      }}
    >
      <span style={{ color: "#b7c7d4", flexShrink: 0 }}>{label}</span>
      <span style={{ textAlign: "right", overflowWrap: "anywhere" }}>{value}</span>
    </div>
  );
}

function ReceiverInfo({ receiver, mode }: { receiver: Receiver; mode?: Mode }) {
  const { state, source, codec, rate, channels, listening, speakers } = receiver;
  if (state === "off") return null;
  return (
    <PanelSection title={t("功放回报", "Receiver")}>
      <PanelSectionRow>
        {state !== "ok" && (
          <div style={{ color: "#ffd299", fontSize: 13, marginBottom: 5 }}>
            {source && source + " · "}
            {errors[state]}
          </div>
        )}
        {state === "ok" && (
          <>
            <Info label={source || t("输入", "Input")} value={[codec, rate].filter(Boolean).join(" · ")} />
            <Info label={t("输入声道", "Channels")} value={channels || "—"} />
          </>
        )}
        {state === "ok" && mode && channels && !channels.startsWith(mode) && (
          <div style={{ color: "#ffd299", fontSize: 13 }}>
            {t("与电脑声道数不同，请在播放时刷新。", "Channel count differs. Refresh during playback.")}
          </div>
        )}
        {listening && <Info label={t("聆听模式", "Mode")} value={listening} />}
        {speakers && <Info label={t("输出布局", "Speakers")} value={speakers} />}
      </PanelSectionRow>
    </PanelSection>
  );
}

function Panel() {
  const [status, setStatus] = useState<Status>({});
  const [receiver, setReceiver] = useState<Receiver>();
  const [pending, setPending] = useState<Action | "read">();
  const [checking, setChecking] = useState(false);
  const sequence = useRef(0);
  const working = useRef(false);
  const visible = useQuickAccessVisible?.() ?? true;
  const out = status.output;

  async function update(action?: Action) {
    if (working.current || (action && !out)) return;
    working.current = true;
    const request = ++sequence.current;
    setPending(action || "read");
    setReceiver(undefined);
    setChecking(false);
    let result: Status;
    try {
      result = action && out ? await change(out.token, action) : await read();
    } catch {
      result = { error: "verify" };
    } finally {
      working.current = false;
    }
    if (request !== sequence.current) return;
    setStatus(result);
    setPending(undefined);
    if (!result.output) return;
    setChecking(true);
    const info = await readReceiver(action && !result.error ? result.output.mode : "").catch(
      () => ({ state: "offline" }) as Receiver,
    );
    if (request === sequence.current) {
      setReceiver(info);
      setChecking(false);
    }
  }

  useEffect(() => {
    if (visible) void update();
  }, [visible]);

  const recovery = out?.selected ? t("重新连接 HDMI", "Reopen HDMI") : t("设为默认输出", "Use HDMI output");
  function confirmRestore() {
    showModal(
      <ConfirmModal
        strTitle={recovery}
        strDescription={
          out?.selected
            ? t(
                "短暂切换到另一模式再恢复，声音会中断。",
                "Audio will pause while the current profile is reopened.",
              )
            : t("将系统默认输出切换到此 HDMI 设备。", "Use this HDMI device as the system default.")
        }
        onOK={() => void update("restore")}
      />,
    );
  }

  return (
    <>
      <PanelSection title={t("电脑输出", "PC output")}>
        <PanelSectionRow>
          {out && (
            <div
              style={{
                padding: "10px 12px",
                borderRadius: 5,
                background: "#132a38",
                borderLeft: "3px solid " + (out.selected ? accent : "#ffd299"),
                marginBottom: 6,
              }}
            >
              <div
                style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}
              >
                <span style={{ fontWeight: 600, overflowWrap: "anywhere" }}>{out.monitor}</span>
                <strong style={{ color: accent, fontSize: 21 }}>{out.mode}</strong>
              </div>
              <div style={{ color: "#bdd0db", fontSize: 12, marginTop: 3 }}>
                {out.selected ? out.format : t("当前默认输出是其他设备", "Another output is selected")}
                {out.muted && t(" · 已静音", " · Muted")}
              </div>
            </div>
          )}
          {pending ? (
            <div role="status">
              {pending === "read" ? t("读取中…", "Reading…") : t("正在切换…", "Switching…")}
            </div>
          ) : (
            status.error && (
              <div role="alert" style={{ color: "#ffd299" }}>
                {errors[status.error] || errors.verify}
              </div>
            )
          )}
        </PanelSectionRow>
        {out?.selected &&
          modes.map((mode) => {
            const active = mode === out.mode;
            const allowed = out.modes.includes(mode);
            return (
              <PanelSectionRow key={mode}>
                <ButtonItem
                  layout="below"
                  disabled={!!pending || !allowed}
                  onClick={() => {
                    if (allowed && !active) void update(mode);
                  }}
                >
                  <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span aria-hidden style={{ fontSize: 17 }}>
                      {active ? "◉" : "○"}
                    </span>
                    {mode === "2.0" ? t("立体声", "Stereo") : t("环绕声", "Surround")} {mode}
                    {active && (
                      <span style={{ marginLeft: "auto", fontSize: 12 }}>{t("当前", "Active")}</span>
                    )}
                  </span>
                </ButtonItem>
              </PanelSectionRow>
            );
          })}
      </PanelSection>
      {receiver && <ReceiverInfo receiver={receiver} mode={out?.selected ? out.mode : undefined} />}
      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!!pending || checking} onClick={() => void update()}>
            {checking ? t("正在查询功放…", "Checking receiver…") : t("刷新状态", "Refresh status")}
          </ButtonItem>
        </PanelSectionRow>
        {out && (!out.selected || out.modes.length > 1) && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={!!pending} onClick={confirmRestore}>
              {recovery}
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => ({
  name: "HDMI Audio",
  titleView: <>{t("HDMI 音频", "HDMI Audio")}</>,
  icon: <Icon />,
  content: <Panel />,
}));
