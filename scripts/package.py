"""Build a reproducible, allow-listed ZIP for Decky's developer installer."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
package = json.loads((root / "package.json").read_text())
directory = package["name"]
release = root / "release"
release.mkdir(exist_ok=True)
archive = release / f"{directory}-{package['version']}.zip"

files = {
    name: root / name
    for name in (
        "plugin.json",
        "package.json",
        "dist/index.js",
        "main.py",
        "py_modules/hdmi_audio.py",
        "py_modules/hdmi_preferences.py",
        "py_modules/hdmi_eq.py",
        "py_modules/hdmi_store.py",
        "py_modules/hdmi_catalog.py",
        "assets/AutoEq-LICENSE.txt",
        "py_modules/hdmi_receiver.py",
        "README.md",
        "README.zh-CN.md",
        "THIRD_PARTY.md",
    )
}
sdk = root / "node_modules" / "@decky" / "api"
for name in ("LICENSE", "package.json", "src/index.ts", "src/types.ts", "src/types.d.ts"):
    files["third_party/decky-api/" + name] = sdk / name

with ZipFile(archive, "w") as z:
    for name, path in sorted(files.items()):
        entry = ZipInfo(f"{directory}/{name}", date_time=(2020, 1, 1, 0, 0, 0))
        entry.external_attr = 0o100644 << 16
        entry.create_system = 3
        z.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)

with ZipFile(archive) as z:
    assert z.testzip() is None
    assert [f for f in z.namelist() if f.endswith("/plugin.json")] == [f"{directory}/plugin.json"]

digest = hashlib.sha256(archive.read_bytes()).hexdigest()
archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n")
print(digest, archive.name)
