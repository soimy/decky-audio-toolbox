import { copyFileSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import deckyPlugin from "@decky/rollup";

const config = deckyPlugin();
config.output.sourcemap = false;

// Decky CLI copies defaults/ into the ZIP root. Its builder excludes directories
// named src, so the SDK sources use the source/ path in both distributions.
if (process.env.RELEASE_TYPE) {
  config.plugins.push({
    name: "decky-extra-files",
    writeBundle() {
      const files = JSON.parse(readFileSync("scripts/extra-files.json", "utf8"));
      for (const [name, source] of Object.entries(files)) {
        const dest = join("defaults", name);
        mkdirSync(dirname(dest), { recursive: true });
        copyFileSync(source, dest);
      }
    },
  });
}

export default config;
