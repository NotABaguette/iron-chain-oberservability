# پایش فولاد — iPhone app (IronChain)

A native SwiftUI app for the Iron Ore Chain Monitor backend (`backend/`). Persian, right-to-left,
Jalali dates and Persian digits, the same pages and numbers as the web dashboard.

- iOS 18+, SwiftUI + Swift Charts, no third-party packages.
- Project: [XcodeGen](https://github.com/yonaskolb/XcodeGen) spec in `project.yml` (the `.xcodeproj` is generated, not committed).
- Font: Vazirmatn (SIL OFL 1.1, from the `vazirmatn` npm package the web app uses; licence in `IronChain/Resources/Fonts/Vazirmatn-OFL.txt`).

## Screens

| Tab | Web page | Notes |
|---|---|---|
| زنجیره | Overview | KPIs (reference billet, free and NIMA dollar, last complete month), out-of-band warnings, every product (tap → price trend) and every chain link |
| قیمت‌ها | Prices | multi-product chart (drag to read values, log axis), monthly/daily, searchable month table |
| نسبت‌ها | Ratios | ratio to reference billet with official band, price-ratio matrix, any pair |
| حاشیه سود | Margins | spread / energy / margin per link, margin %, calibration, caveats |
| بیشتر | Fx, Codal, Balance, Admin, Settings | Admin (مدیریت داده) is shown only to the **editor** role and is read-only |

Global controls (unit, source, range presets / from–to, reference billet, energy method) live in the
filter sheet (top-right button), exactly like the web Controls. Every page has pull-to-refresh,
loading / empty / error states, a "fetched … ago" line, source freshness, and an **offline cache**
(the last good response per page is shown with an offline badge when the server can't be reached).
Dark mode and Dynamic Type are supported.

**Demo mode**: on the first screen tap «امتحان با داده نمونه». It uses the web app's mock data
(`frontend/src/api/mock.ts`), exported to `IronChain/Resources/DemoData/demo.json` by
`node ios/tools/gen-demo-data.mjs` (re-run it after changing mock.ts).

## Design (v2)

- Built with Xcode 26 / the iOS 26 SDK; runs on iOS 18+. On iOS 26 the tab bar, toolbars, segmented
  pills and floating buttons use Liquid Glass (`glassEffect`, `.glass` / `.glassProminent` buttons,
  `tabBarMinimizeBehavior(.onScrollDown)`); content stays on opaque cards, as the HIG asks. iOS 18
  falls back to system materials.
- Design system in `IronChain/UI/DesignSystem.swift`: one cobalt accent, semantic up/down/warn colours
  with dark and Increase Contrast variants, Vazirmatn in seven weights with Persian digits, 4-pt spacing,
  continuous corner radii, MeshGradient brand backdrop.
- Charts: drag to scrub (lollipop rule, value bubble, selection haptics), gradient area fills,
  3M/6M/1Y/3Y/All range pills, at most ~4 axis labels. Time runs left to right, like Persian market sites.
- Overview: hero with the reference billet price, sparkline and FX; swipeable snapping chain cards
  (ore → … → rebar) that zoom into a product detail; long-press for a context menu.
- Ratios and Codal: swipe between sub-sections. Codal letters: swipe actions (open / copy).
- Dynamic Type up to accessibility sizes (grids collapse to one column), VoiceOver labels on cards and
  chart marks, Reduce Motion respected.
- CI screenshots: every page in light and dark plus Dynamic Type xxxLarge samples
  (`IronChain-screenshots.zip` has `light/`, `dark/`, `large/`).

## Install on your iPhone without a developer account

Every push to the `ios-app` branch builds the app on GitHub Actions (`.github/workflows/ios-ipa.yml`),
runs the unit tests and publishes a **pre-release** named `ios-YYYYMMDD-<sha>` with two unsigned IPAs:

- `IronChain.ipa` — for a server reachable over **HTTPS** (recommended).
- `IronChain-allow-http.ipa` — the same app that also allows plain **HTTP** (e.g. `http://100.x.y.z:8000` over Tailscale or a LAN IP).

Unsigned IPAs must be signed with your own Apple ID when you install them. Pick one way:

1. **Sideloadly** (Mac): install Sideloadly, plug in the iPhone, drag the IPA in, enter your Apple ID, Start.
2. **AltStore** (Mac + AltServer): install AltStore on the phone, then open the IPA with AltStore (or *My Apps → +*).

Then on the iPhone: *Settings → General → VPN & Device Management →* trust your Apple ID, and turn on
*Settings → Privacy & Security → Developer Mode* if iOS asks. With a free Apple ID the app must be
re-signed every **7 days** (AltStore can refresh it automatically over Wi-Fi).

### Or build from Xcode on your Mac (free personal team)

```sh
brew install xcodegen
cd ios && xcodegen generate && open IronChain.xcodeproj
```

In Xcode: select the *IronChain* target → *Signing & Capabilities* → tick *Automatically manage signing*,
choose your *Personal Team* (your Apple ID), and change the bundle identifier to something unique
(e.g. `com.<yourname>.ironchain`). Pick your iPhone as the run destination and press ▶︎.
Tests: *Product → Test* (⌘U) on an iPhone simulator.

## Point the app at your server

On first launch enter the address you open the web dashboard with (no `/api`), e.g.
`https://orechain.example.com`. The app checks it (`GET /api/me` must answer like this backend),
then shows the login screen. Login is the backend's session cookie (`orechain_session`), stored
only in the iPhone Keychain. Change server or switch to demo later in *بیشتر → تنظیمات*.

The phone must be able to reach the backend:

- **Best: HTTPS.** Run the backend behind a reverse proxy with a real certificate (Caddy / nginx +
  Let's Encrypt), or on Tailscale use `tailscale serve --bg http://127.0.0.1:8000` on the server,
  which gives `https://<machine>.<tailnet>.ts.net` with a valid certificate. Use `IronChain.ipa`.
- **Plain HTTP on a LAN or Tailscale IP** (`http://192.168.1.20:8000`, `http://100.64.0.5:8000`):
  iOS App Transport Security blocks this in the normal build. Install `IronChain-allow-http.ipa`,
  or build from Xcode with the build setting `IRONCHAIN_ALLOW_HTTP = YES` (target *IronChain* →
  *Build Settings*), which adds `NSAllowsArbitraryLoads` to Info.plist at build time. Traffic is then
  unencrypted, so only use it inside your own network / tailnet.
- `.local` names (Bonjour) and unqualified host names are allowed over HTTP in every build
  (`NSAllowsLocalNetworking`).
- Bind the backend to an address the phone can reach (`python -m orechain serve --host 0.0.0.0`);
  `ORECHAIN_DEV_NO_AUTH` only works on loopback, so a real login is needed.

Optional: a run of the workflow started by hand (*Actions → ios-ipa → Run workflow*) can prefill the
server address on first launch (`default_server` input → build setting `IRONCHAIN_DEFAULT_SERVER`).

## Layout

```
ios/
  project.yml                 XcodeGen spec (app + unit tests)
  IronChain/App               app entry, session state, global controls
  IronChain/Core              models (= frontend/src/api/types.ts), API client, cache, Keychain, demo data, formatting;
                              game models, demo game, game logic and notification planning (no SwiftUI)
  IronChain/UI                theme/fonts, list loader, filter sheet, charts
  IronChain/Views             pages
  IronChain/Resources         fonts, assets, DemoData/demo.json, DemoData/game.json
  IronChainTests              decoding tests (real backend responses in Fixtures/backend), demo data, Persian/Jalali formatting,
                              game decoding, demo game play and game logic
  tools/gen-demo-data.mjs     regenerates demo.json from mock.ts
  tools/make-game-demo.py     writes DemoData/game.json and the game fixtures from demo.json
```

The fixtures in `IronChainTests/Fixtures/backend` are real responses of the FastAPI app, captured with
the backend's own test world (`tests/test_api_auth.py::app_db`) for every read endpoint. The fixtures of
the mobile endpoints (`game_*`, `opportunities`, `quality*`, `provenance_*`, `error_409`,
`error_404_provenance`, `error_422_validation`) are hand-made to `docs/api-contract.md` by
`python3 ios/tools/make-game-demo.py`, which also writes the demo game (`DemoData/game.json`: the API
responses keyed by endpoint, plus `_answers`, `_provenance` and `_placement`). Both can be replaced by
responses captured from the backend in the same format.
