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

**Demo mode**: on the first screen tap «امتحان با داده نمونه». It shows one snapshot of real backend
responses (`IronChain/Resources/DemoData/demo.json` for the pages, `game.json` for the game), captured
by `ios/tools/capture-backend.py` (see *Captured data* below) with the server clock frozen at
2026-12-07 09:00 UTC (1405/09/16). The demo clock starts there, and demo progress is kept in memory
only (a sample player is loaded each time; nothing is written to disk).

## Game and trade journal: everything stays on the phone

The backend serves the game's *content* only: `GET /api/game/content?day=&since=` (brief cards, the
question pool with sealed answers, the week's boss, the call targets, notices) and
`GET /api/game/outcomes?from=` (the final values calls are graded against). There is no league and no
game endpoint that takes the player's data. Everything the player does is computed and kept on the
phone (`IronChain/Core`, no SwiftUI):

- `GameEngine` (rules of `docs/api-contract.md`): picks today's 3 questions from the pool (level cap,
  weakest skill, missed concepts back after 2 days), placement round, XP and speed bonus, Elo per
  skill, streak with freezes, the weekly boss, calls with chips and stakes (resolved from the
  outcomes), missions, badges. `SealedAnswer` keeps the right option unreadable (also when printed)
  until the answer is submitted. `QuizTimer` pauses in the background; *extended* and *off* modes
  give no speed bonus, and VoiceOver turns the standard timer off.
- `GameStore`: one JSON file, `Application Support/IronChain/player.json`, written atomically with
  complete file protection (unreadable while the phone is locked). A newer-version file opens
  read-only; an unreadable one is moved aside, never deleted. `ContentCache` keeps each day's content
  as fetched (so today's picks never change), 45 days.
- `TradeJournal`: your own deals (buy/sell, product, tons, price per ton in IRR or USD, Jalali date,
  optional counterparty, place and note), with a monthly summary. Each deal is compared with the
  market on the phone: the app downloads fixed, whole series (`/api/series/prices` for every product
  from IME, Codal and global, `/api/fx`) and computes the gap itself, converted with the free dollar
  (buy: (market − price) / market, sell: (price − market) / market). No request carries a deal field
  (tested in `JournalTests.testRequestsCarryNoDealDetails`).
- `Backup`: «داده‌های من» exports a versioned JSON file (game + journal) through the share sheet,
  imports one with a merge (newer wins by id; a dry-run summary first) and erases everything behind a
  confirmation. **An iPhone backup (iCloud Backup or a Finder backup) already includes the app's data**,
  so a restored phone keeps its progress and deals; the export is for moving to another phone or
  keeping a copy.
- `NotificationPlanner`: local notifications only, at most one a day, informational wording, never an
  app-icon badge, quiet hours respected. A call result beats a server notice (`top_opportunity`,
  `data_warning`, each shown once by id), which beats the daily reminder; "streak at risk" only on a
  day with nothing else; reminders stop 3 days after the app was last opened.

The game and journal screens come after their mockups are approved; the core and its tests are here.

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
                              game content models, rules engine, sealed answers, player store, controllers,
                              trade journal, backup and notification planning (no SwiftUI)
  IronChain/UI                theme/fonts, list loader, filter sheet, charts
  IronChain/Views             pages
  IronChain/Resources         fonts, assets, DemoData/demo.json, DemoData/game.json
  IronChainTests              decoding tests (real backend responses in Fixtures/backend), demo data, Persian/Jalali formatting,
                              game rules, store, journal, backup, notification plan, a demo day end to end
  tools/capture-backend.py    captures demo.json, game.json and the fixtures from the backend (on a copy of data/)
  tools/gen-demo-data.mjs     older synthetic demo.json from mock.ts (offline fallback; not the shipped demo)
  tools/enrich-demo-data.py   reshapes a synthetic demo.json (do not run it on the captured snapshot)
```

### Captured data

The fixtures in `IronChainTests/Fixtures/backend` are real responses of the FastAPI app. The read
endpoints were captured with the backend's own test world (`tests/test_api_auth.py::app_db`); the game
content and outcomes, `opportunities`, `quality`, `provenance_*`, `error_404_provenance` and
`error_422_*` are captured by

```sh
python3 ios/tools/capture-backend.py --data data --work /tmp/capture --demo-json
```

which copies the data folder to `--work` (the tracked `data/` is never written), starts the backend
there with the clock frozen (`--now`, default 2026-12-07T09:00:00Z), logs in as a throw-away viewer,
captures `--days` days of content and writes `DemoData/game.json` (responses keyed by endpoint, plus
`_now`, `_provenance` and `_player`, a sample player whose calls resolve against the captured
outcomes), the fixtures and, with `--demo-json`, `DemoData/demo.json` (`me` and `admin_*` are kept
from the existing file). The server is stopped by its PID when the capture ends. Two fixtures are
derived rather than captured: `game_content_tolerant` and `quality_no_audit` (values the app does not
know yet, to test tolerant decoding); `provenance_manual` stays hand-made while the data has no manual
price.

Unit tests also run with a plain `swift test` outside Xcode: `TestFiles` looks for the fixtures and the
demo files next to the sources when they are not in the test bundle.
