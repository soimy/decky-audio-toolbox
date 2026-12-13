# Audio Toolbox for Decky

[简体中文](README.zh-CN.md) · [Download plugin ZIP](https://github.com/soimy/decky-audio-toolbox/releases/latest)

Choose your audio output from Steam's quick access menu. Save a different HDMI layout for each game, apply AutoEQ to your headphones or check the signal reaching an Onkyo receiver.

![Audio Toolbox showing the HDMI and headphone panels with sample data](docs/audio-toolbox.png)

*Two views of the panel with sample data. The headphone view includes the optional Virtual Surround Sound plugin.*

## Install or upgrade

Audio Toolbox is distributed through [GitHub Releases](https://github.com/soimy/decky-audio-toolbox/releases). It is not listed in the default Decky store.

1. Download the **decky-audio-toolbox-…zip** asset from Releases. The GitHub source archive lacks the compiled frontend.
2. Enable Developer Mode in Decky settings. In Developer, choose **Install Plugin from ZIP File**.
3. Open **Quick Access → Decky → Audio Toolbox**. Configure the plugin right there. If 0.1 used an external AV helper configuration, connect the receiver once in the panel after upgrading.

**Upgrading from HDMI Audio** · Disable the old plugin in Decky before installing Audio Toolbox. On first launch, Audio Toolbox copies app preferences, receiver and ARC state, and saved AutoEQ profiles from the previous settings directory if the new one has no settings. Check your settings before removing the old plugin.

## Main panel and settings

- Refresh the readings or open settings with the icons at the top. Settings contains app preferences, receiver setup, plugin version, author and repository link. Use the back arrow or B to return.
- The information area shows the default output, sample rate, channels and mute status. See **Settings → App preferences** for the current app and saved layout. The receiver card shows reported input, listening mode and speaker layout and stays hidden when disconnected.
- Expand **Output device** in the panel and select an output to change the system default. Circle or B collapses the list and focuses its button. Apps pinned to another device may stay there. When the HDMI port supports multiple PCM profiles, move left or right between the **Channel layout** buttons and confirm to switch.
- Headphone controls follow the selected device. The **Toolbox** at the bottom lists available HDMI and receiver recovery actions.

## Per-app audio

Enable a standard HDMI PCM profile in system settings. Launch an app, check its name in **Settings → App preferences** and enable **Remember per app**, then choose a channel layout in the main panel. To save an already active mode, select **Save current layout** in settings. For example, choose **2.0** for VacuumTube so the AVR can upmix stereo, **5.1** for six-channel material and **7.1** for games with eight-channel output.

- Memory is enabled by default. Only successful manual choices are saved. Steam apps use their AppID. Common Youtube and VacuumTube shortcuts share a key while the VacuumTube Flatpak is running.
- The plugin observes the Steam main app about every 1.25 seconds even with the panel closed. Two observations confirm departure. Playback pauses and track changes do not switch profiles.
- The next launch applies the saved mode on a compatible default HDMI output. Leaving restores the previous layout or switches directly to the next saved mode. A different default, hotplug or external layout change cancels restoration. Forget the current app or pause memory to keep the current output.
- Switching applies system-wide, briefly interrupting sound. Some games only detect speaker layouts at launch. Profiles on the active port must use standard HDMI PCM names, optionally with `-extraN`. With multiple available HDMI outputs, select one in **Output device**.
- Switching follows existing streams by serial, preserves mute and matching channel volumes and initializes additional channels to the quietest old level. Failure triggers one rollback attempt. A suspended output can be primed with 250 ms of digital silence.

## Headphones and virtual surround

The selected output must be identifiable as headphones. If Virtual Surround Sound is loaded, its switch appears alongside AutoEQ. Start playback and select an app if several are playing. Virtual Surround Sound saves the setting by app name. Apps pinned to an output must first switch to the system default.

The integration uses Decky Loader's cross-plugin calls and Virtual Surround Sound 0.0.5 methods. When the passthrough node is missing, it uses the plugin's routing method to move the selected app's streams to the surround output or current headphones and checks the result. Manage HRIR presets in Virtual Surround Sound.

## Online AutoEQ

Select the headphones under **Output device**, switch on AutoEQ and open **Match & search online**. First use requires choosing a preset before filtering starts. Keep the search blank for device suggestions or type a model. Check the measurement source and rig, lower volume, then confirm. The first-generation Logitech PRO X Wireless uses a USB ID match. Generic DACs may not report a headphone connection. If the headphone model is unknown, search by name.

**This replaces filter slot 0** of the selected PipeWire output. Existing filters there are not backed up. Avoid controlling that slot with another tool. External EQ state cannot be inferred before the first selection. HDMI, S/PDIF, virtual sinks and microphones are excluded.

HTTPS requests use the system trust store. The picker checks the [upstream AutoEq index](https://github.com/jaakkopasanen/AutoEq/blob/master/results/INDEX.md) on open and manual refresh. Search uses an in-memory index for up to five minutes. Queries, device names and app preferences stay local. Only the selected ParametricEQ file is downloaded after confirmation. The last successfully activated profile per device remains available offline, including when disabled. Select it again to fetch a newer revision. Replacing or forgetting a preset removes any unreferenced curve. Saved settings are reapplied to a matching device after reconnection or reload, typically within five seconds.

## Receiver and recovery

In **Settings → Receiver setup**, choose **Find receivers** to send one Onkyo eISCP discovery broadcast on the LAN (UDP 60128). A single match fills a blank address field. Otherwise choose a result or enter a private LAN IPv4 address manually. Searching leaves the saved connection intact. Choose **Verify & save** to pair. Save a blank address to remove it. The PC format, receiver input, listening mode and speaker layout are separate readings. They cannot establish which speakers are audible.

If the NRI identity query times out, the plugin sends an ECN query only to the address you entered. It checks the model and MAC address and confirms that audio status works over TCP. The panel labels this connection **Read-only** and rechecks the identity on each refresh. If ECN times out or refuses the connection, it retries via NRI. A model or MAC mismatch always stops the query. Once a TX-RZ50 responds to NRI again, choose **Settings → Receiver setup → Verify & save** to enable ARC recovery.

**Reopen HDMI** briefly uses an alternate local profile then switches back. **Recover AV audio** is available only on a paired TX-RZ50. Confirm the TV is using the PC input and external sound system. The plugin relies on your confirmation for the TV side and needs no TV credentials. It checks receiver identity, power, mute, TV/ARC input, ARC status, PC routing and active PCM. Only a persistent missing return signal permits a brief ARC off/on cycle.

Recovery is manual, limited to once per two minutes and twice per ten minutes. After an interrupted reset, choose **Re-enable ARC** for the same receiver. Avoid running other recovery tools concurrently. The plugin never changes receiver power, volume, input or listening mode.

## Runtime dependencies

| Feature | Requirements |
| --- | --- |
| Panel and preferences | Linux Gaming Mode, Decky Loader 3.x and Steam main-app information. Uses Decky's Python runtime without a root flag |
| HDMI | PipeWire, WirePlumber, JSON-capable `pactl` and standard HDMI PCM profiles. Optional `pacat` for idle handshakes |
| Headphone EQ | `pw-dump`, `pw-cli`, a physical stereo ALSA or Bluetooth sink supporting `audioconvert.filter-graph.N` and PipeWire's built-in `param_eq` |
| Online search / loading | HTTPS access to `raw.githubusercontent.com`. No API token required |
| Receiver | Optional Onkyo eISCP network control on LAN TCP 60128. Discovery and fallback identity checks also require UDP 60128. ARC reset requires a TX-RZ50 verified via NRI |

No EasyEffects, external scripts, system configuration files or extra Python packages are required. Settings, receiver identity and selected curves reside in the plugin's Decky settings directory. Before uninstalling, disable EQ and restore the desired system layout.

## Development

Use Node.js 22+, npm and Python 3.10+. Run `npm ci` followed by `npm run package`. This type-checks, builds, tests and creates a ZIP and SHA-256 file in `release/`. Automated tests use fake devices and network responses. The backend has been exercised on real HDMI/eARC and USB audio hardware in Bazzite desktop mode. The Decky panel and Steam app changes were simulated. Live Gaming Mode controller navigation is still unverified.

The Decky CLI uses `pnpm-lock.yaml` for its container build. After a dependency change, update `package-lock.json` and run `pnpm import` to keep the lockfiles in sync.

## License

Audio Toolbox is released under the [MIT License](LICENSE). Bundled third-party components retain their [respective licenses](THIRD_PARTY.md).
