import { definePlugin } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Focusable,
  PanelSection,
  PanelSectionRow,
  showModal,
} from "@decky/ui";
import { useState } from "react";
import { name as pluginName } from "../plugin.json";
import { watchApps } from "./apps";
import { type Audio, errors, type Mode, repairMessages, useAudio } from "./audio";
import { Equalizer } from "./equalizer";
import { t } from "./i18n";
import { Choice, Icon, Overview } from "./panel";
import { Settings } from "./settings";
import { Surround } from "./surround";

function modeName(mode: Mode) {
  return (mode === "2.0" ? t("立体声", "Stereo") : t("环绕声", "Surround")) + " " + mode;
}

function Controls({ audio }: { audio: Audio }) {
  const { current, status, out, blocked, update, visible } = audio;
  const [routing, setRouting] = useState(false);
  const { devices, app, eq } = status;
  const busy = blocked || routing;
  if (!devices?.length) return null;
  const headphones = current?.kind === "headphones" && visible;
  return (
    <PanelSection title={t("输出设置", "Output")}>
      <PanelSectionRow>
        <Choice
          label={t("输出设备", "Output device")}
          value={current?.token}
          options={devices.map((d) => ({ value: d.token, label: d.label }))}
          disabled={busy || (!!current && devices.length === 1)}
          onChange={(token) => void update({ type: "output", token })}
        />
      </PanelSectionRow>
      {out && out.modes.length > 1 && (
        <PanelSectionRow>
          <div style={{ fontSize: 14, color: "#beccda", margin: "7px 0 5px" }}>
            {t("声道模式", "Channel layout")}
          </div>
          <Focusable
            role="group"
            aria-label={t("声道模式", "Channel layout")}
            flow-children="horizontal"
            style={{ display: "flex", gap: 5, paddingBottom: 6 }}
          >
            {out.modes.map((mode) => {
              const active = mode === out.mode;
              return (
                <DialogButton
                  key={mode}
                  aria-label={modeName(mode)}
                  aria-pressed={active}
                  disabled={busy}
                  onOKActionDescription={modeName(mode)}
                  style={{ flex: 1, minWidth: 0, padding: "6px 0", borderRadius: 4 }}
                  onClick={() => {
                    if (!active || (app?.enabled && app.key && app.saved !== mode))
                      void update({ type: "mode", mode });
                  }}
                >
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      fontWeight: active ? 700 : 500,
                    }}
                  >
                    {active && <Icon name="check" />}
                    {mode}
                  </span>
                </DialogButton>
              );
            })}
          </Focusable>
        </PanelSectionRow>
      )}
      {headphones && (
        <>
          <Surround key={current.token} device={current} app={app?.name} busy={busy} setBusy={setRouting} />
          <Equalizer
            key={current.serial}
            device={eq?.devices.find((d) => d.serial === current.serial)}
            busy={busy}
            error={status.eqError || eq?.error}
            apply={(args) => void update({ type: "eq", args })}
          />
        </>
      )}
    </PanelSection>
  );
}

function Toolbox({ audio }: { audio: Audio }) {
  const { status, out, blocked, checking, readOnly, update } = audio;
  const { pairing, recovery } = status;
  const pending = pairing?.pending;
  const canReopen = out && out.modes.length > 1;
  const canRepair = pairing?.recoverable && recovery && (!readOnly || pending);
  const reopen = t("重新连接 HDMI", "Reopen HDMI");
  const recover = pending ? t("重新启用 ARC", "Re-enable ARC") : t("恢复电视与功放音频", "Recover AV audio");

  function confirmRepair() {
    showModal(
      <ConfirmModal
        strTitle={recover}
        strDescription={
          pending
            ? t(
                "上次恢复中断。仅重新启用同一台功放的 ARC。",
                "Finish interrupted recovery by re-enabling ARC on the same receiver.",
              )
            : t(
                "请确认电视选中了这台电脑并使用音响系统。如果功放持续无信号，将短暂关闭并恢复 ARC。",
                "Confirm that the TV uses this PC and the receiver. If audio remains missing, ARC will be briefly disabled and restored.",
              )
        }
        onOK={() => void update({ type: "repair" })}
      />,
    );
  }

  function confirmReopen() {
    showModal(
      <ConfirmModal
        strTitle={reopen}
        strDescription={t(
          "短暂切换到另一模式再恢复，声音会中断。",
          "Audio will pause while the current profile is reopened.",
        )}
        onOK={() => void update({ type: "mode", mode: "restore" })}
      />,
    );
  }

  if (!canReopen && !canRepair) return null;
  return (
    <PanelSection title={t("工具箱", "Toolbox")}>
      {canReopen && (
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={blocked} onClick={confirmReopen}>
            {reopen}
          </ButtonItem>
        </PanelSectionRow>
      )}
      {canRepair && (
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={blocked || checking || (!pending && !out)}
            onClick={confirmRepair}
            description={
              repairMessages[recovery] ||
              errors[recovery] ||
              t("检查 eARC，必要时重置 ARC。", "Check eARC and reset ARC if needed.")
            }
          >
            {recover}
          </ButtonItem>
        </PanelSectionRow>
      )}
    </PanelSection>
  );
}

function Panel() {
  const audio = useAudio();
  const [settings, setSettings] = useState(false);
  if (settings) return <Settings audio={audio} back={() => setSettings(false)} />;
  return (
    <>
      <Overview audio={audio} configure={() => setSettings(true)} />
      <Controls audio={audio} />
      <Toolbox audio={audio} />
    </>
  );
}

export default definePlugin(() => ({
  name: pluginName,
  titleView: <>{pluginName}</>,
  icon: <Icon name="mixer" />,
  content: <Panel />,
  onDismount: watchApps(),
}));
