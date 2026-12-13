# HDMI Audio for Decky

[简体中文](README.zh-CN.md) · [Download plugin ZIP](https://github.com/soimy/decky-hdmi-audio/releases/latest)

Switch HDMI PCM layouts from Steam's quick access menu, remember them per app, find an AutoEq profile for each headset and check what your receiver is actually getting.

## Install or upgrade

1. Download the **decky-hdmi-audio-…zip** asset from Releases. The GitHub source archive lacks the compiled frontend.
2. Enable Developer Mode in Decky settings. In Developer, choose **Install Plugin from ZIP File**.
3. Open **Quick Access → Decky → HDMI Audio**. Configure the plugin right there. If 0.1 used an external AV helper configuration, connect the receiver once in the panel after upgrading.

## Per-app audio

Enable a standard HDMI PCM profile in system settings. Launch an app, check its name in the panel and press a mode. Pressing an already active mode also saves it. For example, choose **2.0** for VacuumTube so the AVR can upmix stereo, **5.1** for six-channel material and **7.1** for games with eight-channel output.

- Memory is enabled by default. Only successful manual choices are saved. Steam apps use their AppID. Common Youtube and VacuumTube shortcuts share a key while the VacuumTube Flatpak is running.
- The plugin observes the Steam main app about every 1.25 seconds even with the panel closed. Two observations confirm departure. Playback pauses and track changes do not switch profiles.
- The next launch applies the saved mode on a compatible default HDMI output. Leaving restores the previous layout or switches directly to the next saved mode. A different default, hotplug or external layout change cancels restoration. Forget the current app or pause memory to keep the current output.
- Switching applies system-wide, briefly interrupting sound. Some games only detect speaker layouts at launch. Profiles on the active port must use standard HDMI PCM names, optionally with `-extraN`. With multiple ambiguous HDMI candidates, select one in system settings first.
- Switching follows existing streams by serial, preserves mute and matching channel volumes and initializes additional channels to the quietest old level. Failure triggers one rollback attempt. A suspended output can be primed with 250 ms of digital silence.

## Online AutoEQ

Select a physical stereo output and open **Match & search online**. Keep the search blank for device suggestions or type a model. Check the measurement source and rig, lower volume, then confirm. The first-generation Logitech PRO X Wireless uses a USB ID match. For a generic DAC or analog jack, identify the headphones yourself.

**This replaces filter slot 0** of the selected PipeWire output. Existing filters there are not backed up. Avoid controlling that slot with another tool. External EQ state cannot be inferred before the first selection. HDMI, S/PDIF, virtual sinks and microphones are excluded.

The picker checks the [upstream AutoEq index](https://github.com/jaakkopasanen/AutoEq/blob/master/results/INDEX.md) on open and manual refresh. Search uses an in-memory index for up to five minutes. Queries, device names and app preferences stay local. Only the selected ParametricEQ file is downloaded after confirmation. The last successfully activated profile per device remains available offline, including when disabled. Select it again to fetch a newer revision. Replacing or forgetting a preset removes any unreferenced curve. Saved settings are reapplied to a matching device after reconnection or reload, typically within five seconds.

## Receiver and recovery

In **Receiver setup**, enter the receiver's private LAN IPv4 address and choose **Verify & save**. Save a blank address to remove it. The PC format, receiver input, listening mode and speaker layout are separate readings. They cannot establish which speakers are audible.

If the NRI identity query times out, the plugin sends an ECN query only to the address you entered. It checks the model and MAC address and confirms that audio status works over TCP. The panel labels this connection **Read-only** and rechecks the identity on each refresh. Once a TX-RZ50 responds to NRI again, choose **Edit connection → Verify & save** to enable ARC recovery.

**Reopen HDMI** briefly uses an alternate local profile then switches back. **Recover AV audio** is available only on a paired TX-RZ50. Confirm the TV is using the PC input and external sound system. The plugin relies on your confirmation for the TV side and needs no TV credentials. It checks receiver identity, power, mute, TV/ARC input, ARC status, PC routing and active PCM. Only a persistent missing return signal permits a brief ARC off/on cycle.

Recovery is manual, limited to once per two minutes and twice per ten minutes. After an interrupted reset, choose **Re-enable ARC** for the same receiver. Avoid running other recovery tools concurrently. The plugin never changes receiver power, volume, input or listening mode.

## Runtime dependencies

| Feature | Requirements |
| --- | --- |
| Panel and preferences | Linux Gaming Mode, Decky Loader 3.x and Steam main-app information. Uses Decky's Python runtime without a root flag |
| HDMI | PipeWire, WirePlumber, JSON-capable `pactl` and standard HDMI PCM profiles. Optional `pacat` for idle handshakes |
| Headphone EQ | `pw-dump`, `pw-cli`, a physical stereo ALSA or Bluetooth sink supporting `audioconvert.filter-graph.N` and PipeWire's built-in `param_eq` |
| Online search / loading | HTTPS access to `raw.githubusercontent.com`. No API token required |
| Receiver | Optional Onkyo eISCP network control on LAN TCP 60128. The fallback identity check also requires UDP 60128. ARC reset requires a TX-RZ50 verified via NRI |

No EasyEffects, external scripts, system configuration files or extra Python packages are required. Settings, receiver identity and selected curves reside in the plugin's Decky settings directory. Before uninstalling, disable EQ and restore the desired system layout.

## Development

Use Node.js 22+, npm and Python 3.10+. Run `npm ci` followed by `npm run package`. This type-checks, builds, tests and creates a ZIP and SHA-256 file in `release/`. Automated tests use fake devices and network responses. The backend has been exercised on real HDMI/eARC and USB audio hardware in Bazzite desktop mode. The Decky panel and Steam app changes were simulated. Live Gaming Mode controller navigation is still unverified.

[Third-party notices](THIRD_PARTY.md)
