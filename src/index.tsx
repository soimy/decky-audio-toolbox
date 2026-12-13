import { callable, definePlugin, useQuickAccessVisible } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  PanelSection,
  PanelSectionRow,
  TextField,
  ToggleField,
  showModal,
} from "@decky/ui";
import { useEffect, useRef, useState } from "react";

import { t } from "./i18n";
import { Equalizer, type EQ, type EqOperation } from "./equalizer";
import { watchApps, observeApps } from "./apps";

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
type Preference = "enable" | "pause" | "forget";
type Operation = Action | Preference | "eq" | "pair" | "repair";
type App = { key: string; name: string; enabled: boolean; saved?: Mode; warning?: string };
type Status = {
  output?: Output;
  error?: string;
  app?: App;
  eq?: EQ;
  eqError?: string;
  pairing?: { ip?: string; model?: string; readOnly?: boolean; recoverable?: boolean; pending?: boolean };
  pairError?: string;
  recovery?: string;
};
type Receiver = {
  state: "ok" | "no_signal" | "offline" | "mismatch" | "off";
  readOnly?: boolean;
  source?: string;
  codec?: string;
  rate?: string;
  channels?: string;
  listening?: string;
  speakers?: string;
};

const read = callable<[], Status>("get_status");
const change = callable<[string, Action, string], Status>("set_mode");
const edit = callable<[string, Preference], Status>("edit_preference");
const eq = callable<EqOperation, Status>("set_eq");
const pair = callable<[string], Status>("pair_receiver");
const repair = callable<[string], Status>("start_recovery");
const readReceiver = callable<[string], Receiver>("get_receiver");
const modes: Mode[] = ["2.0", "5.1", "7.1"];

const errors: Record<string, string> = {
  preferences: t("无法读写偏好文件。", "Could not read or save preferences."),
  pair_failed: t(
    "请检查局域网地址与功放网络控制设置。",
    "Check the LAN address and receiver network control.",
  ),
  pair_timeout: t(
    "功放查询超时。请确认网络控制已开启，再试一次。",
    "Receiver query timed out. Check network control and retry.",
  ),
  pending_arc: t("请先恢复中断的 ARC 操作。", "Complete pending ARC recovery first."),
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
const repairMessages: Record<string, string> = {
  running: t("正在检查电视与功放，请稍候…", "Checking TV and receiver…"),
  healthy: t("功放已有有效信号，未重置 ARC。", "Signal already valid. No ARC reset needed."),
  repaired: t("功放已恢复音频输入。", "Receiver audio restored."),
  skipped: t("恢复条件未满足，已跳过。", "Recovery checks did not pass. No reset performed."),
  limited: t("近期已重置 ARC，请稍后重试。", "ARC reset rate limit reached."),
  reenabled: t("已重新启用 ARC。", "ARC re-enabled."),
  failed: t("恢复未成功，请检查电视与功放。", "Recovery failed. Check the TV and receiver."),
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
  const [pending, setPending] = useState<Operation | "read">();
  const [checking, setChecking] = useState(false);
  const sequence = useRef(0);
  const working = useRef(false);
  const visible = useQuickAccessVisible?.() ?? true;
  const out = status.output;
  const [editing, setEditing] = useState(false);
  const [address, setAddress] = useState("");

  const app = status.app;
  const readOnly = status.pairing?.readOnly || receiver?.readOnly;
  const repairing = status.recovery === "running";
  const blocked = !!pending || repairing;

  async function update(action?: Operation, args?: EqOperation) {
    if (working.current) return;
    working.current = true;
    const request = ++sequence.current;
    setPending(action || "read");
    setReceiver(undefined);
    setChecking(false);
    let result: Status;
    try {
      const key = app?.key ?? "";
      if (action === "eq" && args) result = await eq(...args);
      else if (action === "pair") {
        result = await pair(address.trim());
        if (!result.pairError) setEditing(false);
      } else if (action === "enable" || action === "pause" || action === "forget")
        result = await edit(key, action);
      else if (action === "repair") result = await repair(out?.token || "");
      else if (action && out) result = await change(out.token, action as Action, key);
      else result = await read();
    } catch {
      result = { error: "verify" };
    } finally {
      working.current = false;
    }
    if (request !== sequence.current) return;
    setStatus(result);
    setPending(undefined);
    if (!result.pairing?.ip || result.recovery === "running") return;
    setChecking(true);
    const info = await readReceiver(
      action && !result.error && result.output && (action === "restore" || modes.includes(action as Mode))
        ? result.output.mode
        : "",
    ).catch(() => ({ state: "offline" }) as Receiver);
    if (request === sequence.current) {
      setReceiver(info);
      setChecking(false);
    }
  }

  useEffect(() => {
    if (!visible) return;
    void update();
    return observeApps(() => void update());
  }, [visible]);

  useEffect(() => {
    if (!visible || !repairing) return;
    const id = window.setInterval(() => void update(), 2000);
    return () => window.clearInterval(id);
  }, [visible, repairing]);

  function confirmRepair() {
    showModal(
      <ConfirmModal
        strTitle={t("恢复电视与功放音频", "Recover TV and receiver audio")}
        strDescription={
          status.pairing?.pending
            ? t(
                "上次恢复中断。仅重新启用同一台功放的 ARC。",
                "Finish interrupted recovery by re-enabling ARC on the same receiver.",
              )
            : t(
                "请确认电视选中了这台电脑并使用音响系统。如果功放持续无信号，将短暂关闭并恢复 ARC。",
                "Confirm that the TV uses this PC and the receiver. If audio remains missing, ARC will be briefly disabled and restored.",
              )
        }
        onOK={() => void update("repair")}
      />,
    );
  }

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
              {pending === "read" ? t("读取中…", "Reading…") : t("正在更新…", "Updating…")}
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
                  disabled={blocked || !allowed}
                  onClick={() => {
                    if (allowed && (!active || (app?.enabled && app.key && app.saved !== mode)))
                      void update(mode);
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
      {app && (
        <PanelSection title={t("应用偏好", "App preferences")}>
          <PanelSectionRow>
            <Info label={t("当前应用", "App")} value={app.name || t("无", "None")} />
            {app.key && <Info label={t("已记住", "Saved")} value={app.saved || t("未设置", "Not set")} />}
            {app.warning && (
              <div role="alert" style={{ color: "#ffd299", fontSize: 13 }}>
                {errors[app.warning] || errors.verify}
              </div>
            )}
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField
              label={t("按应用记忆声道", "Remember per app")}
              checked={app.enabled}
              description={t(
                "选中声道即保存，下次进入自动应用。",
                "Select a layout to save it for the next launch.",
              )}
              disabled={blocked}
              onChange={(v) => void update(v ? "enable" : "pause")}
            />
          </PanelSectionRow>
          {app.saved && (
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={blocked} onClick={() => void update("forget")}>
                {t("忘记当前应用偏好", "Forget this app")}
              </ButtonItem>
            </PanelSectionRow>
          )}
        </PanelSection>
      )}
      {visible && status.eq && (
        <Equalizer
          state={status.eq}
          busy={blocked}
          error={status.eqError}
          apply={(arg) => void update("eq", arg)}
        />
      )}
      {receiver && <ReceiverInfo receiver={receiver} mode={out?.selected ? out.mode : undefined} />}
      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!!pending || checking} onClick={() => void update()}>
            {checking ? t("正在查询功放…", "Checking receiver…") : t("刷新状态", "Refresh status")}
          </ButtonItem>
        </PanelSectionRow>
        {out && (!out.selected || out.modes.length > 1) && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={blocked} onClick={confirmRestore}>
              {recovery}
            </ButtonItem>
          </PanelSectionRow>
        )}
        {status.pairing?.recoverable && status.recovery && (!readOnly || status.pairing.pending) && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={blocked || checking || (!status.pairing.pending && !out?.selected)}
              onClick={confirmRepair}
              description={
                repairMessages[status.recovery] ||
                errors[status.recovery] ||
                t("检查 eARC，必要时重置 ARC。", "Check eARC and reset ARC if needed.")
              }
            >
              {status.pairing.pending
                ? t("重新启用 ARC", "Re-enable ARC")
                : t("恢复电视与功放音频", "Recover AV audio")}
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
      <PanelSection title={t("功放连接", "Receiver setup")}>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={blocked}
            description={
              status.pairing?.model
                ? status.pairing.model + (readOnly ? t(" · 只读", " · Read-only") : "")
                : t("可选，支持安桥 eISCP。", "Optional Onkyo eISCP support.")
            }
            onClick={() => {
              setAddress(status.pairing?.ip || "");
              setEditing(!editing);
            }}
          >
            {editing
              ? t("取消", "Cancel")
              : status.pairing?.ip
                ? t("编辑连接", "Edit connection")
                : t("连接功放", "Connect receiver")}
          </ButtonItem>
        </PanelSectionRow>
        {readOnly && status.pairing?.model === "TX-RZ50" && !status.pairing.pending && (
          <PanelSectionRow>
            <div style={{ fontSize: 13, color: "#bdd0db" }}>
              {t(
                "功放未响应 NRI 身份查询，仍可查看音频状态。使用 ARC 恢复功能前，请在「编辑连接」中重新验证。",
                "The receiver did not answer NRI. Audio status is available. Verify again in Edit connection to enable ARC recovery.",
              )}
            </div>
          </PanelSectionRow>
        )}
        {editing && (
          <>
            <PanelSectionRow>
              <TextField
                label={t("局域网 IPv4 地址", "LAN IPv4 address")}
                value={address}
                onChange={(e) => setAddress(e.target.value.slice(0, 15))}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={blocked || (!address.trim() && !status.pairing?.ip)}
                onClick={() => void update("pair")}
              >
                {pending === "pair" && address.trim()
                  ? t("正在验证功放…", "Verifying receiver…")
                  : address.trim()
                    ? t("验证并保存", "Verify & save")
                    : t("清除连接", "Remove connection")}
              </ButtonItem>
            </PanelSectionRow>
            {status.pairError && (
              <PanelSectionRow>
                <div role="alert">{errors[status.pairError] || errors.pair_failed}</div>
              </PanelSectionRow>
            )}
          </>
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
  onDismount: watchApps(),
}));
