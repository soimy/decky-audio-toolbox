# Third-party notices

The frontend bundle includes parts of [@decky/api 1.1.3](https://github.com/SteamDeckHomebrew/loader-api) by the SteamDeckHomebrew Team, licensed under LGPL-2.1. The release ZIP includes its original TypeScript sources, package information and license in `third_party/decky-api/`. Decky Loader supplies the UI library and React at runtime.

To rebuild with a modified SDK, install the dependencies with `npm ci`, substitute the modified SDK in `node_modules/@decky/api` (including its compiled `dist`), then run `npm run package`. The SDK license applies to that library.
