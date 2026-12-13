import { DialogButton, Focusable, PanelSection, PanelSectionRow } from "@decky/ui";
import { type ReactNode, useRef, useState } from "react";
import { t } from "./i18n";
import { type Audio, type Device, errors } from "./audio";

const glyphs = {
  mixer: "M5 3v9m0 5v4 M12 3v3m0 5v10 M19 3v11m0 5v2 M2.5 12h5v5h-5z M9.5 6h5v5h-5z M16.5 14h5v5h-5z",
  hdmi: "M3 6h18v8l-4 4H7l-4-4Z M8 10v3m4-3v3m4-3v3",
  headphones: "M3 15v-3a9 9 0 0 1 18 0v3 M3 14h4v7H5a2 2 0 0 1-2-2Z M21 14h-4v7h2a2 2 0 0 0 2-2Z",
  speaker: "M3 9h4l5-4v14l-5-4H3Z M16 9a4 4 0 0 1 0 6 M19 6a8 8 0 0 1 0 12",
  receiver: "M2 6h20v12H2Z M6 10h5 M6 14h1 M10 14h1 M19 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  refresh: "M20 5v5h-5 M4 19v-5h5 M20 10a8.2 8.2 0 0 0-15-2 M4 14a8.2 8.2 0 0 0 15 2",
  settings:
    "M10 3h4l.6 2.4 2.1 1.2 2.4-.7 2 3.5-1.8 1.7v2l1.8 1.7-2 3.5-2.4-.7-2.1 1.2L14 21h-4l-.6-2.2-2.1-1.2-2.4.7-2-3.5 1.8-1.7v-2L2.9 9.4l2-3.5 2.4.7 2.1-1.2Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  expand: "M5 9l7 7 7-7",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6",
  check: "M4 12l5 5L20 6",
  back: "M20 12H4m7-7-7 7 7 7",
  link: "M14 4h6v6 M20 4l-9 9 M10 5H4v15h15v-6",
};

export function Icon({ name }: { name: keyof typeof glyphs }) {
  return (
    <svg
      width="1em"
      height="1em"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.9}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={glyphs[name]} />
    </svg>
  );
}

function IconButton({
  name,
  label,
  disabled,
  click,
}: {
  name: keyof typeof glyphs;
  label: string;
  disabled?: boolean;
  click: () => void;
}) {
  return (
    <DialogButton
      aria-label={label}
      onOKActionDescription={label}
      disabled={disabled}
      style={{ padding: 0, minWidth: 36, width: 36, height: 34, borderRadius: 4, flexShrink: 0 }}
      onClick={click}
    >
      <span title={label} style={{ display: "grid", placeItems: "center", fontSize: 20 }}>
        <Icon name={name} />
      </span>
    </DialogButton>
  );
}

export function Toolbar({
  audio,
  settings,
  navigate,
}: {
  audio: Audio;
  settings: boolean;
  navigate: () => void;
}) {
  const { pending, checking, update } = audio;
  return (
    <Focusable
      flow-children="horizontal"
      role="toolbar"
      style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}
    >
      {settings && <IconButton name="back" label={t("返回", "Back")} click={navigate} />}
      <strong style={{ fontSize: 16, flex: 1 }}>
        {settings ? t("设置", "Settings") : t("音频状态", "Audio status")}
      </strong>
      {!settings && (
        <>
          <IconButton
            name="refresh"
            disabled={!!pending || checking}
            label={t("刷新状态", "Refresh status")}
            click={() => void update()}
          />
          <IconButton name="settings" label={t("设置", "Settings")} click={navigate} />
        </>
      )}
    </Focusable>
  );
}

// Keep focus inside Quick Access. Steam's popup menu closes the plugin on cancel.
export function Choice({
  label,
  value,
  options,
  disabled,
  onChange,
}: {
  label: string;
  value?: string;
  options: { value: string; label: string }[];
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLDivElement>(null);
  const expanded = open && !disabled;
  const current = options.find((o) => o.value === value);
  const cancel = (event: Pick<Event, "preventDefault" | "stopPropagation">) => {
    event.preventDefault();
    event.stopPropagation();
    trigger.current?.focus();
    setOpen(false);
  };
  const row = {
    boxSizing: "border-box" as const,
    width: "100%",
    minWidth: 0,
    padding: "8px 10px",
    borderRadius: 4,
    height: "auto",
    lineHeight: "20px",
  };
  const content = {
    display: "flex",
    alignItems: "center",
    gap: 8,
    textAlign: "left",
    whiteSpace: "normal",
    overflowWrap: "anywhere",
  } as const;
  return (
    <Focusable
      flow-children="vertical"
      style={{ display: "flex", flexDirection: "column", gap: 4, padding: "6px 0" }}
      onCancelButton={expanded ? cancel : undefined}
      onCancel={expanded ? cancel : undefined}
      onCancelActionDescription={expanded ? t("收起", "Collapse") : undefined}
      onKeyDown={(event) => {
        if (expanded && event.key === "Escape") cancel(event);
      }}
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <span style={{ fontSize: 14, color: "#beccda" }}>{label}</span>
      <DialogButton
        ref={trigger}
        aria-label={label}
        aria-expanded={expanded}
        onOKActionDescription={expanded ? t("收起", "Collapse") : t("展开", "Expand")}
        disabled={disabled}
        style={row}
        onClick={() => setOpen(!expanded)}
      >
        <span style={content}>
          <span style={{ flex: 1 }}>{current?.label ?? t("请选择", "Select")}</span>
          <span style={{ display: "flex", transform: expanded ? "rotate(180deg)" : undefined }}>
            <Icon name="expand" />
          </span>
        </span>
      </DialogButton>
      {expanded && (
        <div
          role="group"
          aria-label={t("可选项", "Available options")}
          style={{ display: "grid", gap: 3, marginLeft: 5, paddingLeft: 6, borderLeft: "2px solid #588399" }}
        >
          {options.map((option) => (
            <DialogButton
              key={option.value}
              aria-pressed={value === option.value}
              style={row}
              onClick={() => {
                trigger.current?.focus();
                setOpen(false);
                if (value !== option.value) onChange(option.value);
              }}
            >
              <span style={content}>
                <span style={{ flex: 1 }}>{option.label}</span>
                {value === option.value && <Icon name="check" />}
              </span>
            </DialogButton>
          ))}
        </div>
      )}
    </Focusable>
  );
}

export function Notice({ children, warning = false }: { children: ReactNode; warning?: boolean }) {
  return (
    <div
      role={warning ? "alert" : "status"}
      style={{ color: warning ? "#ffd299" : "#beccda", fontSize: 13, lineHeight: "18px", padding: "4px 0" }}
    >
      {children}
    </div>
  );
}

export function Info({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        display: "flex",
        gap: 8,
        justifyContent: "space-between",
        alignItems: "baseline",
        fontSize: 13,
        lineHeight: "19px",
        padding: "2px 0",
      }}
    >
      <span style={{ color: "#b7c7d4", flexShrink: 0, whiteSpace: "nowrap" }}>{label}</span>
      <span style={{ textAlign: "right", overflowWrap: "anywhere" }}>{value}</span>
    </div>
  );
}

function Card({
  icon,
  title,
  subtitle,
  channels,
  children,
}: {
  icon: keyof typeof glyphs;
  title: string;
  subtitle: string;
  channels?: string;
  children?: ReactNode;
}) {
  const accent = icon === "receiver" ? "#85c8ff" : "#68e6d1";
  return (
    <div
      style={{
        marginTop: 7,
        padding: "9px 11px",
        borderRadius: 6,
        background: "#142939",
        borderLeft: "3px solid " + accent,
      }}
    >
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <span style={{ color: accent, display: "flex", fontSize: 20 }}>
          <Icon name={icon} />
        </span>
        <strong style={{ flex: 1, fontSize: 15, lineHeight: "19px", overflowWrap: "anywhere" }}>
          {title}
        </strong>
        {channels && <strong style={{ fontSize: 19, color: accent, flexShrink: 0 }}>{channels}</strong>}
      </div>
      {subtitle && (
        <div style={{ color: "#bed0df", fontSize: 13, marginTop: 4, overflowWrap: "anywhere" }}>
          {subtitle}
        </div>
      )}
      {children}
    </div>
  );
}

const kinds: Record<Device["kind"], string> = {
  hdmi: "HDMI",
  headphones: t("耳机", "Headphones"),
  digital: "S/PDIF",
  speaker: t("扬声器", "Speakers"),
  other: t("音频输出", "Audio output"),
};

function format(value: string) {
  const parts = /^(\S+)\s+\d+ch\s+(\d+)Hz$/i.exec(value);
  return parts ? `${Number(parts[2]) / 1000} kHz · ${parts[1].toUpperCase()}` : value;
}

function ReceiverInfo({ audio }: { audio: Audio }) {
  const { receiver, status, out, checking } = audio;
  if (!status.pairing?.ip || !receiver || (receiver.state !== "ok" && receiver.state !== "no_signal")) {
    return null;
  }
  const { state, source, codec, rate, channels, listening, speakers } = receiver;
  if (state === "no_signal" && !listening && !speakers) return null;
  return (
    <Card
      icon="receiver"
      title={status.pairing.model || t("功放输入", "Receiver input")}
      subtitle={[source, codec, rate].filter(Boolean).join(" · ")}
      channels={state === "ok" ? channels : undefined}
    >
      {state === "no_signal" && <Notice>{errors.no_signal}</Notice>}
      {!checking && out && channels && state === "ok" && !channels.startsWith(out.mode) && (
        <Notice warning>
          {t("与电脑声道数不同，请在播放时刷新。", "Channel count differs. Refresh during playback.")}
        </Notice>
      )}
      {(listening || speakers) && (
        <div style={{ marginTop: 7, paddingTop: 4, borderTop: "1px solid #ffffff20" }}>
          {listening && <Info label={t("聆听模式", "Listening mode")} value={listening} />}
          {speakers && <Info label={t("输出布局", "Speakers")} value={speakers} />}
        </div>
      )}
    </Card>
  );
}

export function Overview({ audio, configure }: { audio: Audio; configure: () => void }) {
  const { current, out, status, pending } = audio;
  return (
    <PanelSection>
      <PanelSectionRow>
        <Toolbar audio={audio} settings={false} navigate={configure} />
        {current && (
          <Card
            icon={current.kind === "hdmi" || current.kind === "headphones" ? current.kind : "speaker"}
            title={current.label}
            subtitle={[kinds[current.kind], format(current.format), current.muted && t("已静音", "Muted")]
              .filter(Boolean)
              .join(" · ")}
            channels={out?.mode || (current.channels === 2 ? "2.0" : `${current.channels} ch`)}
          />
        )}
        {pending ? (
          <Notice>{pending === "read" ? t("读取中…", "Reading…") : t("正在更新…", "Updating…")}</Notice>
        ) : (
          status.error && <Notice warning>{errors[status.error] || errors.verify}</Notice>
        )}
        <ReceiverInfo audio={audio} />
      </PanelSectionRow>
    </PanelSection>
  );
}
