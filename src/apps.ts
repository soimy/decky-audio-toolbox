import { callable } from "@decky/api";
import { Router } from "@decky/ui";

const syncApp = callable<[string, string], boolean>("sync_app");
const listeners = new Set<() => void>();

export function observeApps(refresh: () => void) {
  listeners.add(refresh);
  return () => {
    listeners.delete(refresh);
  };
}

// Runs for the plugin lifetime, including when the quick access menu is closed.
// Send no titles to disk. The backend resolves supported Flatpak shortcuts.
export function watchApps() {
  let running = false;
  let disposed = false;
  const sample = async () => {
    if (running || disposed) return;
    running = true;
    try {
      const app = Router?.MainRunningApp;
      const changed = await syncApp(String(app?.appid ?? ""), app?.display_name ?? "");
      if (changed === true && !disposed) listeners.forEach((fn) => fn());
    } catch {
      // During a Steam UI reload, the next tick can safely retry.
    } finally {
      running = false;
    }
  };
  void sample();
  const interval = window.setInterval(sample, 1250);
  return () => {
    disposed = true;
    window.clearInterval(interval);
    listeners.clear();
  };
}
