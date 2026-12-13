import { callable } from "@decky/api";
import {
  ButtonItem,
  DialogButton,
  Focusable,
  Navigation,
  PanelSection,
  PanelSectionRow,
  TextField,
  ToggleField,
} from "@decky/ui";
import { useState } from "react";
import { author, repository, version } from "../package.json";
import { name as pluginName } from "../plugin.json";
import { type Audio, errors } from "./audio";
import { Icon, Info, Notice, Toolbar } from "./panel";
import { t } from "./i18n";

const repo = repository.replace(/^github:/, "");

type Candidate = { ip: string; model: string };
type SearchResult = { items: Candidate[]; error?: string };
const searchReceivers = callable<[], SearchResult>("search_receivers");

export function Settings({ audio, back }: { audio: Audio; back: () => void }) {
  const { status, readOnly, pending, blocked, update, out } = audio;
  const { app, pairing, pairError } = status;
  const [draft, setDraft] = useState<string>();
  const address = draft ?? pairing?.ip ?? "";
  const clear = !address.trim();
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchResult>();
  const [submitted, setSubmitted] = useState(false);

  function editAddress(value: string) {
    setDraft(value);
    setResults(undefined);
    setSubmitted(false);
  }

  async function search() {
    if (blocked || searching) return;
    setResults(undefined);
    setSubmitted(false);
    setSearching(true);
    try {
      const result = await searchReceivers();
      setResults(result);
      if (result.items.length === 1 && clear) setDraft(result.items[0].ip);
    } catch {
      setResults({ items: [], error: "search_failed" });
    } finally {
      setSearching(false);
    }
  }

  return (
    <Focusable
      onCancelActionDescription={t("返回", "Back")}
      onCancelButton={(event) => {
        event.stopPropagation();
        event.preventDefault();
        back();
      }}
    >
      <PanelSection>
        <PanelSectionRow>
          <Toolbar audio={audio} settings navigate={back} />
          {status.error && <Notice warning>{errors[status.error] || errors.verify}</Notice>}
        </PanelSectionRow>
      </PanelSection>
      {app && (
        <PanelSection title={t("应用偏好", "App preferences")}>
          <PanelSectionRow>
            <Info label={t("当前应用", "App")} value={app.name || t("无", "None")} />
            {app.key && (
              <Info
                label={t("已记住", "Saved")}
                value={
                  (app.saved || t("未设置", "Not set")) + (app.enabled ? "" : t(" · 已暂停", " · Paused"))
                }
              />
            )}
            {app.warning && <Notice warning>{errors[app.warning] || errors.verify}</Notice>}
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField
              label={
                <span style={{ fontSize: 14, whiteSpace: "nowrap" }}>
                  {t("按应用记忆声道", "Remember per app")}
                </span>
              }
              checked={app.enabled}
              disabled={blocked}
              description={t(
                "自动保存所选声道，下次进入时应用。",
                "Save HDMI layouts on selection and apply them on launch.",
              )}
              onChange={(v) => void update({ type: "preference", action: v ? "enable" : "pause" })}
            />
          </PanelSectionRow>
          {app.key && app.enabled && out && app.saved !== out.mode && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={blocked}
                onClick={() => void update({ type: "mode", mode: out.mode })}
              >
                {t("记住当前声道", "Save current layout")} · {out.mode}
              </ButtonItem>
            </PanelSectionRow>
          )}
          {app.saved && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={blocked}
                onClick={() => void update({ type: "preference", action: "forget" })}
              >
                {t("忘记当前应用偏好", "Forget this app")}
              </ButtonItem>
            </PanelSectionRow>
          )}
        </PanelSection>
      )}
      <PanelSection title={t("功放连接", "Receiver setup")}>
        <PanelSectionRow>
          {pairing?.model ? (
            <Info
              label={t("已保存", "Saved")}
              value={pairing.model + (readOnly ? t(" · 只读", " · Read-only") : "")}
            />
          ) : (
            <Notice>{t("可选，支持安桥 eISCP。", "Optional Onkyo eISCP support.")}</Notice>
          )}
          {readOnly && pairing?.model === "TX-RZ50" && !pairing.pending && (
            <Notice>
              {t(
                "当前为只读连接。重新验证 NRI 身份后可使用 ARC 恢复功能。",
                "Read-only connection. Verify the NRI identity again to enable ARC recovery.",
              )}
            </Notice>
          )}
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={blocked || searching} onClick={() => void search()}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 8, whiteSpace: "nowrap" }}>
              <Icon name="search" />
              {searching ? t("正在搜索功放…", "Searching…") : t("自动搜索功放", "Find receivers")}
            </span>
          </ButtonItem>
          {results &&
            (results.error ? (
              <Notice warning>{errors[results.error] || errors.search_failed}</Notice>
            ) : results.items.length === 0 ? (
              <Notice>
                {t("未发现功放，可直接输入 IP 地址。", "No receivers found. Enter an IP address manually.")}
              </Notice>
            ) : results.items.length === 1 && results.items[0].ip === address.trim() ? (
              <Notice>
                {t("已找到", "Found")} {results.items[0].model} · {results.items[0].ip}
              </Notice>
            ) : (
              <div
                style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 5, padding: "4px 0" }}
              >
                {results.items.map((item) => (
                  <DialogButton
                    key={item.ip}
                    disabled={blocked}
                    style={{
                      width: "100%",
                      boxSizing: "border-box",
                      minWidth: 0,
                      padding: "7px 10px",
                      height: "auto",
                      lineHeight: "20px",
                      whiteSpace: "normal",
                      overflowWrap: "anywhere",
                    }}
                    onOKActionDescription={t("填入地址", "Use address")}
                    onClick={() => editAddress(item.ip)}
                  >
                    {item.model} · {item.ip}
                  </DialogButton>
                ))}
              </div>
            ))}
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label={t("局域网 IPv4 地址", "LAN IPv4 address")}
            value={address}
            disabled={blocked || searching}
            bShowClearAction
            onChange={(event) => editAddress(event.target.value.slice(0, 15))}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={blocked || searching || (clear && !pairing?.ip)}
            onClick={() => {
              setResults(undefined);
              setSubmitted(true);
              void update({ type: "pair", address });
            }}
          >
            {clear && pairing?.ip
              ? t("清除连接", "Remove connection")
              : pending === "pair"
                ? t("正在验证功放…", "Verifying receiver…")
                : t("验证并保存", "Verify & save")}
          </ButtonItem>
          {submitted && pending !== "pair" && pairError && (
            <Notice warning>{errors[pairError] || errors.pair_failed}</Notice>
          )}
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title={t("关于插件", "About")}>
        <PanelSectionRow>
          <Info label={pluginName} value={`v${version}`} />
          <Info label={t("作者", "Author")} value={author} />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            description={repo}
            onClick={() => Navigation.NavigateToExternalWeb("https://github.com/" + repo)}
          >
            <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
              {t("GitHub 仓库", "GitHub repository")} <Icon name="link" />
            </span>
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </Focusable>
  );
}
