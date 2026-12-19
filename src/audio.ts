import { callable, useQuickAccessVisible } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { observeApps } from "./apps";
import type { EQ, EqOperation } from "./equalizer";
import { t } from "./i18n";

export type Mode = "2.0" | "5.1" | "7.1";
export type Device = {
  token: string;
  serial: string;
  selected: boolean;
  label: string;
  kind: "hdmi" | "headphones" | "digital" | "speaker" | "other";
  muted: boolean;
  format: string;
  channels: number;
};
type Output = { token: string; mode: Mode; modes: Mode[] };
type Preference = "enable" | "pause" | "forget";
type Operation =
  | { type: "read" | "repair" }
  | { type: "output"; token: string }
  | { type: "mode"; mode: Mode | "restore" }
  | { type: "preference"; action: Preference }
  | { type: "eq"; args: EqOperation }
  | { type: "pair"; address: string };
type App = { key: string; name: string; enabled: boolean; saved?: Mode; warning?: string };
type Status = {
  devices?: Device[];
  output?: Output;
  error?: string;
  app?: App;
  eq?: EQ;
  eqError?: string;
  pairing?: { ip?: string; model?: string; readOnly?: boolean; recoverable?: boolean; pending?: boolean };
  pairError?: string;
  recovery?: string;
};
export type Receiver = {
  state: "ok" | "no_signal" | "offline" | "mismatch" | "off";
  reason?: string;
  readOnly?: boolean;
  source?: string;
  codec?: string;
  rate?: string;
  channels?: string;
  listening?: string;
  speakers?: string;
};

const read = callable<[], Status>("get_status");
const change = callable<[string, Mode | "restore", string], Status>("set_mode");
const edit = callable<[string, Preference], Status>("edit_preference");
const eq = callable<EqOperation, Status>("set_eq");
const pair = callable<[string], Status>("pair_receiver");
const repair = callable<[string], Status>("start_recovery");
const readReceiver = callable<[string], Receiver>("get_receiver");
const select = callable<[string], Status>("set_output");

export const errors: Record<string, string> = {
  preferences: t("无法读写偏好文件。", "Could not read or save preferences."),
  search_failed: t(
    "无法搜索局域网，可手动输入 IP 地址。",
    "Could not search the LAN. Enter an IP address manually.",
  ),
  pair_failed: t(
    "请检查局域网地址与功放网络控制设置。",
    "Check the LAN address and receiver network control.",
  ),
  pair_timeout: t(
    "功放查询超时。请确认网络控制已开启，再试一次。",
    "Receiver query timed out. Check network control and retry.",
  ),
  pending_arc: t("请先恢复中断的 ARC 操作。", "Complete pending ARC recovery first."),
  no_output: t("未找到可用的音频输出。", "No audio outputs found."),
  no_hdmi: t("未找到已启用的 HDMI PCM 输出。", "No active HDMI PCM output found."),
  ambiguous: t("检测到多个 HDMI 输出，请先在系统中选择。", "Select an HDMI output in system settings first."),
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
  eq_switch_failed: t("输出设备已切换，请检查 AutoEQ 状态。", "Output changed. Check AutoEQ status."),
  offline: t("功放未连接或配置无效", "Receiver offline or invalid configuration"),
  receiver_timeout: t(
    "功放查询超时。请稍后刷新，若持续无响应可重启功放。",
    "Receiver query timed out. Refresh or restart the receiver if the problem persists.",
  ),
  receiver_refused: t(
    "功放拒绝连接，请检查网络控制设置。",
    "Receiver refused the connection. Check network control.",
  ),
  mismatch: t("功放身份不匹配", "Receiver identity mismatch"),
  no_signal: t("未检测到数字音频", "No digital signal reported"),
};
export const repairMessages: Record<string, string> = {
  running: t("正在检查电视与功放，请稍候…", "Checking TV and receiver…"),
  healthy: t("功放已有有效信号，未重置 ARC。", "Signal already valid. No ARC reset needed."),
  repaired: t("功放已恢复音频输入。", "Receiver audio restored."),
  skipped: t("恢复条件未满足，已跳过。", "Recovery checks did not pass. No reset performed."),
  limited: t("近期已重置 ARC，请稍后重试。", "ARC reset rate limit reached."),
  reenabled: t("已重新启用 ARC。", "ARC re-enabled."),
  failed: t("恢复未成功，请检查电视与功放。", "Recovery failed. Check the TV and receiver."),
};

export function useAudio() {
  const [status, setStatus] = useState<Status>({});
  const [receiver, setReceiver] = useState<Receiver>();
  const [pending, setPending] = useState<Operation["type"]>();
  const [checking, setChecking] = useState(false);
  const sequence = useRef(0);
  const working = useRef(false);
  const visible = useQuickAccessVisible?.() ?? true;
  const repairing = status.recovery === "running";
  const current = status.devices?.find((d) => d.selected);
  const out = status.output;

  async function update(op: Operation = { type: "read" }) {
    if (working.current) return;
    working.current = true;
    const request = ++sequence.current;
    setPending(op.type);
    setChecking(false);
    let result: Status;
    try {
      const key = status.app?.key ?? "";
      switch (op.type) {
        case "output":
          result = await select(op.token);
          break;
        case "mode":
          result = await change(out?.token ?? "", op.mode, key);
          break;
        case "eq":
          result = await eq(...op.args);
          break;
        case "pair":
          result = await pair(op.address.trim());
          break;
        case "preference":
          result = await edit(key, op.action);
          break;
        case "repair":
          result = await repair(out?.token ?? "");
          break;
        default:
          result = await read();
      }
    } catch {
      result = { error: "verify" };
    } finally {
      working.current = false;
    }
    if (request !== sequence.current) return;
    setStatus(result);
    setPending(undefined);
    if (op.type === "pair" || !result.pairing?.ip || result.recovery === "running") {
      setReceiver(undefined);
    }
    if (!result.pairing?.ip || result.recovery === "running") return;
    setChecking(true);
    const expected = op.type === "mode" && !result.error ? result.output?.mode : "";
    const info = await readReceiver(expected || "").catch(() => ({ state: "offline" }) as Receiver);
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

  return {
    status,
    current,
    out,
    receiver,
    update,
    visible,
    pending,
    checking,
    blocked: !!pending || repairing,
    readOnly: status.pairing?.readOnly || receiver?.readOnly,
  };
}

export type Audio = ReturnType<typeof useAudio>;
