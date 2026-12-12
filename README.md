# HDMI Audio for Decky

[简体中文](README.zh-CN.md) · [Download the plugin](https://github.com/soimy/decky-hdmi-audio/releases/latest)

Switch an active HDMI output between **stereo, 5.1 and 7.1 PCM** in the Steam quick access menu. A stereo app can otherwise arrive at the receiver as eight-channel PCM with only the front pair carrying audio. Sending 2.0 lets the receiver handle stereo upmixing. You choose the mode manually.

## Install

1. On a Linux system with Decky Loader, PipeWire's PulseAudio server and JSON-capable `pactl`, download the **decky-hdmi-audio-…zip** release asset. The GitHub source archive is not an installable plugin.
2. In Decky settings enable Developer Mode, open Developer, then use **Install Plugin from ZIP File** and select the downloaded file.
3. Open **Quick Access → Decky → HDMI Audio**. Select an available profile. Audio can briefly drop while HDMI resynchronizes. Some games enumerate speakers only at launch.

The change applies to the system output and can persist across restarts. Select the original mode again before uninstalling if you want to revert it. The plugin has no application rules, boot-time profile changes or root flag.

| Use case | Suggested profile |
| --- | --- |
| Stereo video, music or receiver-side upmixing | Stereo 2.0 |
| Discrete six-channel PCM | Surround 5.1 |
| Games with eight-channel PCM | Surround 7.1 |

The PC panel shows the active sink format, not the source track. A receiver's output layout alone cannot prove that every speaker is playing. Dolby Surround and other listening modes remain under receiver control.

## Routing and recovery

- Select a connected HDMI port with a standard `output:hdmi-stereo`, `hdmi-surround` or `hdmi-surround71` profile in system settings first. Numbered `-extraN` ports are supported. Only layouts advertised on that port are offered. Pro Audio, encoded passthrough, custom UCM names and simultaneous profiles are outside the supported set.
- With a different default, **Use HDMI output** requires confirmation. If there are multiple HDMI candidates and none is the default, choose the intended one in system settings first.
- A change waits for the replacement sink, restores the default, matches mute and volumes by channel name and follows existing PipeWire streams by serial. Added channels start at the quietest previous level. A failed switch attempts one rollback. The plugin rejects stale button presses and overlapping changes.
- An idle, suspended sink can leave the receiver showing the previous layout. When available, `pacat` sends 250 ms of digital silence to the selected sink after a change. Without it, start playback and refresh.
- **Reopen HDMI** briefly visits another available mode and returns to the current one after confirmation. This reopens the local audio path. It cannot repair a TV or AVR fault. During a switch, avoid unplugging HDMI or changing audio settings in another panel.

## Optional Onkyo status

For compatible receivers, create `receiver.json` inside Decky's settings directory for this plugin (normally `~/homebrew/settings/decky-hdmi-audio/`). Replace the placeholder with the receiver's private LAN IPv4 address.

```json
{ "receiver_ip": "<LAN IPv4 address>" }
```

With no plugin-specific file, an existing local `/etc/av-chain-control.json` is recognized for installations that already use an AV resume helper. Supported fields include `receiver_host`, `receiver_fallback_ip`, optional `receiver_model` and `receiver_mac` for identity matching. An existing `state_dir/restore.lock` coordinates changes with that helper. The plugin does not install or edit this file. Put `{"enabled":false}` in the plugin-specific file to disable queries.

The panel queries eISCP on TCP 60128 when opened or refreshed and after changes. It requests audio information (IFA) and, if configured, receiver identity (NRI). No discovery, power, volume, input, ARC or listening-mode commands are sent. An unreachable receiver does not block local switching. Check the displayed input after resynchronization. If another source is selected on the receiver, the report belongs to that source.

## Development

Use Node.js 22+, npm and Python 3.10+. No third-party Python packages are required.

```sh
npm ci
npm run package
```

The package task type-checks, builds, runs Python and simulated Decky panel tests, then writes the plugin ZIP and SHA-256 file to `release/`. Tests use fake audio and receiver responses and do not change host audio. For a read-only local check of a PipeWire setup, run:

```sh
PYTHONPATH=py_modules python3 -c 'from hdmi_audio import Pulse, discover; print(discover(Pulse()).status())'
```

The first release was tested on Bazzite with a real HDMI/eARC chain from the desktop session, at idle and with a silent playback stream. The panel tests use a simulated Decky host. Installation and controller navigation in a live Gamescope session still need validation.

[Third-party notices](THIRD_PARTY.md)
