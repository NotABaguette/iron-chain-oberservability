> Copied into the repository on 2026-12-18 from the design research for the game-first iPhone app.
> Owner decisions made since then: there is no multi-user league (everything a player does stays on the phone), and a personal trade/deal journal kept only on the phone was added. Rules about leagues apply only to the personal records screen.

# Design rulebook: Persian market-learning game (SwiftUI, iOS 26 look, minimum iOS 18)

Compiled 18 Dec 2026 from the live pages in **Sources**. The Apple HIG pages are the Dec 2026 versions and include the June and Sept 2026 updates.
Visual style: the owner's **Alloy** design system (claude.ai artifact "Alloy", slug 68bb7e3b-0fc8-4c8a-93cf-f5b3c777d43d, tokens in `project/tokens.json`), adopted 2026-12-21; see "Alloy in this app" below. These rules govern platform fit, behaviour, accessibility, RTL and ethics; Alloy governs colour, type, surfaces and shape.
Tags: `[n]` = source number. `‡` = a number or inference we derived (the source does not state it). **CONFLICT** = the sources disagree. **UNCLEAR** = no firm guidance; decide, then test.

## Top 25 rules for this app
1. Build with the system TabView, NavigationStack, toolbars, sheets and buttons. They turn into Liquid Glass on iOS 26 and fall back on iOS 18. Never hand-build a glass tab bar. [13,40]
2. Use Liquid Glass only on the floating control layer (tab bar, toolbars, a pinned bottom CTA). Quiz answers, cards, list rows and charts stay in the content layer. [1,38]
3. Put every `glassEffect`, `.glass`/`.glassProminent` and `tabBarMinimizeBehavior` call behind `if #available(iOS 26, *)` with a material fallback. Don't rely on `UIDesignRequiresCompatibility` (ignored from the iOS 27 SDK). [41,44]
4. Tint one primary action per screen and never more than 2 prominent buttons per view. Everything else stays monochrome. [2,4,8,38]
5. Use exactly 5 tabs, each with a filled SF Symbol and a single-word Persian label. Never hide or disable a tab, and never add a 6th. [3]
6. Map every text style to Vazirmatn with `Font.custom(_:size:relativeTo:)`. Verify from xSmall to AX5 (body 17→53 pt). At accessibility sizes, layouts stack vertically. [11,42]
7. Use tracking/kerning 0 on all Persian text, because spacing breaks cursive joins. Emphasise with weight, size or colour only. [85,91]
8. Format every user-facing number with the Persian locale: digits ۰–۹, `٫` decimal, `٬` group, `٪`. Use Latin digits only for codes the user copies elsewhere. [85,87]
9. Never glue numbers, signs and units by hand. Wrap mixed-direction fragments (codes, Latin names, user text) in FSI/LRI…PDI isolates. [86,87]
10. Mirror: layout, navigation, progress bars, sliders, story segments, next/back. Do not mirror: digits, clocks, the countdown ring, checkmarks, media glyphs, logos. [30,88]
11. Pick ONE time direction for all price charts and sparklines and never mix them. Recommendation: oldest→newest left→right. **CONFLICT**: test this with Persian users. [17,88,89]
12. Every chart gets a one-line takeaway headline, an accessibility summary or Audio Graph, and the key number without any need to scrub. [17,18]
13. Never show up/down by colour alone: use sign, arrow and colour. Chart lines need ≥ 3:1 contrast against the background. [2,17,74]
14. Hit targets ≥ 44×44 pt everywhere. Quiz answers and the primary CTA are ≥ 56–60 pt tall, full width, in the lower half of the screen. [8,28,53‡,68]
15. Let users turn off or extend the 15-s timer (a "relaxed" mode, on automatically under VoiceOver). Pause it whenever the app leaves the foreground. [28,37,71]
16. Haptics: success = correct, error = wrong, warning = time-out, selection = option or stake change. None on frequent taps. Off switch in Settings. [16]
17. Under Reduce Motion: no confetti, zoom or parallax; use cross-fades. Otherwise confetti lasts ≤ 1.5 s‡, skips on tap, never blocks input, and never flashes more than 3×/s. [15,28,72,75]
18. No deck-of-cards onboarding. The first launch is a real 60-s brief plus one question. Teach with one tip at a time, at first encounter. [22,47,48]
19. Ask for notification permission in context (after the first finished day, or when the user picks a reminder time), or use provisional authorization. The pre-screen has one button, «ادامه». [27,43,58]
20. Send ≤ 1 notification per day, Active or Passive level only (never Time Sensitive), with no guilt or shame copy. Auto-pause after repeated ignores. [25,26,58,60]
21. One brief or one quiz keeps the streak. Freezes are earned (hold up to 2) and a repair is free. A broken streak keeps "best streak" and praises the past run. [77,78,79]
22. Chips have no money value and are never sold. XP comes only from learning actions. Never reward turning on notifications. [45,83]
23. The league is a small weekly group that shows the user's neighbours, has a private mode, and shows no public bottom ranks. [31,84]
24. Every number carries a Jalali "as of" time and one-tap provenance. Stale or estimated data is marked with icon + text, not colour. [2,20,46]
25. No alert at launch or for routine actions. Confirm only irreversible destructive actions, with specific labels («حذف حساب» / «انصراف»). Prefer undo or edit-until-lock. [21,50]

## Guided-detail screens — owner decision 2026-12-21 (replaces the first calm-screen limits)

Two rounds of feedback set the range. Round 1 was too dense ("as someone with ADHD, it's harder to focus"). Round 2, one number per screen, was too simple: "I want to be updated on the market and be able to have small details and be able to make a decision, but in a gamified version and ADHD friendly". So the facts are visible, but grouped, in a fixed order, and leading to one decision. These rules override any rule above that conflicts.

1. **Every main screen answers one question** («بازار چه شد؟»، «شمش الان بخرم؟») and ends in one primary action.
2. **Fixed order on every data screen:** headline number with its change → small chart → 3–4 evidence rows → decision. The same kind of fact is always in the same place, so nothing has to be searched for.
3. **An evidence row** has an icon, a label, a value and a verdict in one word (ارزان، گران، داغ، سرد، به نفع خرید، علیه خرید). The verdict makes the number readable at a glance; it is computed by a stated rule and never by colour alone.
4. **Budget:** about 60 visible words and 3–4 blocks above the fold; at most 4 rows in a block; one large number. If a screen needs more, a sheet holds it.
5. **Today keeps you updated without a tap:** streak and level in one line; a market block with 4 rows (price, change, mini chart); today's decision card; and the quest path as a compact 4-step bar with one «ادامه» button.
6. **The game is deciding.** The player weighs the evidence and picks «بخر / صبر کن / بفروش», a confidence of 1–3 chips, and the evidence they relied on. The market resolves it the next week. A review shows what happened and which kind of evidence serves them best. The app shows the balance of evidence; it never tells the player what to do.
7. **Quiz.** Question ≤ 14 words, with a small chart or two facts as context, and 3 big answers. Feedback is right or wrong, the reason in one line, and the numbers behind it. The timer is off by default («حالت سرعت»).
8. **Lists** show the top 3 as cards with score, one line, a mini chart and two facts, then «بیشتر».
9. **Type and space.** Alloy's scale mapped to iOS (below); 16–24 pt between blocks; the accent marks only the primary action or the current step, plus the up/down colours.
10. **Motion and reward.** Nothing moves, blinks or auto-plays (Alloy). The chest or level-up is a still screen with at most a gentle fade. Short sessions with a clear end screen.
11. **Sources stay one tap away.** Every data block carries "time · source" in caption size and opens the source sheet.
12. **Figures.** Proportional Persian digits for single numbers; tabular only in columns that need alignment.

### What the decision clues are worth (checked 2026-12-22)

Test: for every week from 1400/01 to 1405/09 with cash-paid benchmark trades, the clue as known at the week's end against the next week's average price. Up or down means more than 2 %.

| Clue | Billet: next week up (usual 30 %) | Rebar: next week up (usual 27 %) | Use |
|---|---|---|---|
| Trend up / down (7 and 30 days, ±1 %) | 42 % / 23 % | 36 % / 18 % | counts |
| Demand ÷ offered ≥ 1.5 / < 1 | 34 % / 17 % | 37 % / 23 % | counts; for billet mainly as a warning |
| Cheap / expensive in the chain (±2 % of the 24-month median) | 27 % / 35 % | 50 % / 23 % | rebar only, and marked «نمونه کم» (36 cheap weeks, all since 1402/10, so it cannot be checked in both halves yet) |
| 5 % below / above the Fakhouz Codal rate | 18 % / 36 % | 18 % / 30 % | does not predict: show as information, never count |

- Sum of all four clues, rebar: ≥ +2 → up 41 %, ≤ −2 → up 15 %. For billet the sum separates poorly, so the balance must be per product, over the clues that count for it.
- "Flat" is the most common result (billet 56 %, rebar 61 %), so «صبر کن» is a real choice, not a fallback.
- The clue row shows its own record («بعد از این نشانه: ۴۲٪ بالا رفت؛ معمول ۳۰٪») with the number of weeks, instead of only a verdict. The server computes these from history and publishes a clue as counting only if it beats the usual rate in both halves of the history; the thresholds above were chosen on the same data, so the edge is weak evidence, not a promise.

### Alloy in this app (Persian, RTL, iOS)
- **Themes:** Paper (light) and Graphite (dark), following the system setting. Tokens: `surface-0` page, `surface-1` cards and sheets, `surface-2` insets; `line` card edges (decorative), `line-strong` control borders and chart axes; `ink`, `ink-muted`; `accent` (calm teal) once per screen; `on-accent`, `accent-soft`; `rise` ▲+, `fall` ▼−, `warn` (stale data); `ai`/`ai-soft` only for text a model wrote (none today); `focus` only for focus rings.
- **Surfaces:** flat cards, 1 px `line` edge, `radius-lg` 16, padding 16 on phone; no gradients or decorative colour; `shadow-raised` only for the one floating element (the system tab bar keeps its own platform material). At most 3 colours besides neutrals on a screen; never colour alone.
- **Fonts:** Inter and JetBrains Mono have no Persian glyphs, so Persian text uses Vazirmatn (Inter for Latin words); figures use Vazirmatn with tabular Persian digits (rule 8); JetBrains Mono only for Latin codes (Codal tracing number, provider codes, file names).
- **Type scale (iOS sizes for Persian legibility, all relative to Dynamic Type):** display 32/40 semibold (one per screen), title 22/28 semibold, heading 17/24 semibold, body 17/26, label 15/20 medium, caption 13/18 (`ink-muted`), figure 17/24, figure-lg 28/32. Proposed addition for the story cards and quest screens only: figure-xl 44/52.
- **Layout:** the headline sits top-right (Alloy's top-left, mirrored). Top to bottom: headline number → what changed → why → details. Every data card carries "time · source" in `caption`.
- **Spacing:** 4 pt base (4, 8, 12, 16, 24, 32). Buttons `radius-md` 10, pills `radius-pill`. Tap targets ≥ 44 pt (stricter than Alloy's 40 px).

## 1. Liquid Glass & materials
- Glass is a functional layer floating above content. Never put it on cards, list rows or chart backgrounds; use standard materials or fills there. [1]
- Exception: sliders and toggles take on glass while touched; the system does this automatically. [1,40]
- Avoid glass on glass. Badges, chips or counters on a glass bar use fills, transparency or vibrancy instead. [38]
- Default to the Regular variant. Use Clear only over media (a full-bleed story image), with bold, bright glyphs, and add a 35% dark dim layer if the media is bright. [1,38]
- Never mix Regular and Clear in one group. [38]
- Colour on glass only marks the primary action or a status. Colour the control's background (prominent style), not its glyph, and never several controls. [2,38]
- Put neighbouring custom glass shapes in one `GlassEffectContainer` (glass can't sample glass). Use `glassEffectID` for morphs and `.interactive()` for custom glass controls. [40]
- Remove custom bar backgrounds, borders and dimming behind toolbars and the tab bar. Let the automatic scroll edge effect separate them. [4,10,39,40]
- Use the automatic scroll edge effect style, one per view, and only where content scrolls under floating controls. It is not decoration. [10,39]
- At rest (top of a screen, first launch), content must not sit under glass controls; reposition or scale it. [38]
- Put brand colour in the content layer, where it scrolls under the glass and tints it; keep it off bar items. [13]
- Use concentric shapes: inner radius = outer radius − padding. Buttons near the iPhone edge are capsules with extra margin. [39,40]
- Modal sheets pair glass with a dimming layer. Parallel, non-modal UI uses glass alone. [39]
- System glass adapts by itself to Reduce Transparency (frostier), Increase Contrast (black/white plus border) and Reduce Motion (no elasticity). Your iOS 18 material fallbacks must read `accessibilityReduceTransparency` and `colorSchemeContrast` and adapt by hand. [28,38]
- Test with the user's alternative Liquid Glass look (set in Settings); glass appearance changes with it. [1]
- Supply light and dark variants for every colour, even on single-appearance screens; glass adapts using them. [2]

## 2. Tab bar (5 tabs, floating)
- The tab bar navigates; it never performs actions (no "Start quiz" tab). Actions go in toolbars or content. [3]
- Use ≤ 5 tabs. When tabs don't fit, iOS turns the trailing one into "More", which hides content. [3]
- Each tab has a filled SF Symbol plus a single-word label. Keep tab labels distinct in colour from colourful content, or make the bar monochrome. [3]
- The tab bar stays visible on all top-level and pushed screens. Hide it only under full-screen modals (story, quiz, celebration). [3,7]
- Never disable or hide an empty tab (e.g., League before week 1). Show an empty state that explains when it fills. [3,51]
- Badge a tab only for critical new info (e.g., "prediction result ready"), never for counts of deals or XP. [3,25]
- In RTL the first tab sits at the right edge. A search tab, if used, sits at the trailing end, which is the left. [3,30]
- Minimise-on-scroll (`.onScrollDown`, iOS 26 only) is fine on long lists like Deals. **UNCLEAR**: the HIG describes it for bars with an accessory, while WWDC shows it without one. [3,40,44]
- Use the bottom accessory only for something that persists across all tabs, never for a screen-specific action like "today's quiz". [39,44]
- **UNCLEAR**: whether a search-role tab counts toward the 5. Put deal search in the Deals toolbar (`searchable`) instead of adding a tab. [5,40]

## 3. Navigation & toolbars
- The deal detail is a push navigation, never a sheet; sheets don't replace page-to-page flows. [59]
- Use the standard Back chevron (it points right in RTL) and Close (`xmark`) symbols. Never write the words «بازگشت» or «بستن». [4,30]
- Keep titles ≤ 15 characters and never use the app name as a title. Top-level tabs use a large title that collapses on scroll. [4]
- Use ≤ 3 toolbar groups. Put one `.prominent` action on the trailing side (left in RTL), and never group a symbol button with a text button. [4,39]
- Prefer symbols in bars. Use a text label when no symbol is unambiguous (e.g., «ویرایش»). Put secondary actions in a More menu. [4,39]
- Use ≤ 2 levels of progressive disclosure: list → detail. Provenance is a sheet over the detail and never opens a second sheet. [6,49]
- Restore the last tab, scroll position and any in-progress brief or quiz on relaunch. [23]

## 4. Sheets & full-screen modals
- The provenance sheet uses `.medium` + `.large` detents, a visible grabber, swipe-down dismissal and a visible Close (`xmark`) button. [6,59]
- At the medium detent, show the answer first (source, Jalali timestamp, method, confidence) and put the details below the fold. [6,65]
- iOS 26 insets partial sheets with glass; delete any custom `presentationBackground`. [40]
- Show one sheet at a time; close the first before presenting another. Navigation inside a sheet is fine. [6,7,59]
- Info-only sheets get a Close button only. Editing sheets get Cancel (leading) + Done (trailing). Never show Cancel, Done and Back together. [6]
- The story brief, quiz and celebrations are full-screen modals with an obvious top close button and swipe-down. [7,37]
- Autosave mid-quiz state so closing loses nothing. If work would be lost, confirm with an action sheet that offers «ادامه بعداً». [6,7,21]
- Let sheets and menus morph out of the button that opened them (zoom transition). [39,40]

## 5. Layout & touch targets
- Respect the safe areas and extend full-bleed backgrounds under the bars. [9]
- Use system layout margins (≈16 pt on most iPhones, 20 pt on wide models‡). Keep paragraphs at ≈50–75 characters per line (`readableContentGuide`). [9,64]
- Hit targets ≥ 44×44 pt, absolute minimum 28×28 pt; the WCAG AA floor is 24×24. [8,28,70]
- **CONFLICT**: NN/g asks for ≥ 1 × 1 cm, about 60 pt on current iPhones‡; Apple's 44 pt is ≈ 7 mm‡. Use ≥ 56–60 pt for timed answers and the main CTA. [8,53]
- Leave ≈12 pt of space around bezeled controls and ≈24 pt around unbezeled ones. [28]
- Make the whole row or label tappable, not just the icon. Visible size matters, because invisible padding still slows users. [54]
- Put the primary action near the user's last touch, usually at the bottom (49% of users hold the phone one-handed). [54,68]
- Corners and edges give touch no advantage, so keep frequent actions out of the top corners. [54]
- The last list row must scroll clear of the floating tab bar or a pinned CTA. A focused element is never fully covered. [9,73]
- Order content by importance from top to bottom and from leading to trailing (right to left in Persian). [9]
- Let the next item peek on horizontal carousels, and never nest scroll views that scroll in the same direction. [10]

## 6. Type & Dynamic Type
- Map Vazirmatn to Apple's Large (default) metrics (size/leading in pt). Large Title 34/41, Title1 28/34, Title2 22/28, Title3 20/25, Headline 17/22 (semibold), Body 17/22, Callout 16/21, Subhead 15/20, Footnote 13/18, Caption1 12/16, Caption2 11/13. [11]
- Body text is 17 pt by default, and no text goes below 11 pt. Use Regular, Medium, SemiBold or Bold; avoid Thin and Light. [11]
- Always pass `relativeTo:`; `Font.custom(_:size:)` alone scales like body. Scale padding and custom icons with `@ScaledMetric`. [42]
- Test at AX5 (body 53/62 pt). Switch HStacks to VStacks when `dynamicTypeSize.isAccessibilitySize`, and keep the same hierarchy order. [11]
- Avoid truncation at large sizes: allow multi-line labels, and open a detail view rather than cut text. [11]
- Never cap body or explanation text. Capping only decorative hero numerals is acceptable ("prioritise important content"). [11]
- SwiftUI won't synthesise bold or italic for custom fonts. Under Bold Text (`legibilityWeight == .bold`), step each style up one Vazirmatn weight. Don't use italics. [11,28,42]
- Text of 3 or more lines never gets tight leading, and line spacing is never negative. [11]
- Use the main Vazirmatn for multi-line text. Use the reduced-height "UI" variant only in single-line controls, after checking that dots and descenders don't clip. [85,90]
- Consider the "Non-Latin" variant so Latin codes and units fall back to SF. **UNCLEAR**: verify the fallback in SwiftUI. [90‡]
- Next to all-caps Latin codes (e.g., ST37), set the Persian text ≈ 2 pt larger so the two balance. [30]
- Timers and price columns need equal-width digits (`.monospacedDigit()`). **UNCLEAR**: verify that Vazirmatn's Persian digits are tabular, or the countdown jitters. [‡]
- Use one family (Vazirmatn). The HIG suggests a brand font for headings and the system font (SF Arabic) for small text; that is an option for captions. [11,13]

## 7. Colour & dark mode
- Use semantic system colours (label, secondaryLabel, systemBackground, grouped backgrounds), and never hard-code system colour values. [2]
- Each custom colour needs light, dark and Increase Contrast variants of both. [2]
- Body text contrast ≥ 4.5:1; aim for 7:1 on small custom-coloured text. [12,28,69]
- **CONFLICT**: Apple's inspector allows 3:1 from 18 pt or for any bold text. WCAG "large" means ≥ 24 px regular or ≈ 19 px bold (≈ pt‡). Use the WCAG thresholds. [28,69]
- UI boundaries, focus/selection indicators and chart lines need ≥ 3:1 against adjacent colours. [74]
- Never use colour alone for correct/wrong, up/down or data quality: add an icon, shape or text, and honour Differentiate Without Color. [2,28]
- One colour has one meaning app-wide. Decide whether "price up" green and "correct" green really mean the same thing; if not, separate the hues. [2]
- Market colour conventions differ by culture. Confirm green = up / red = down with target users, and keep the sign and arrow regardless. [2]
- No in-app light/dark toggle. Follow the system, which can switch while the app runs. [12]
- In Dark Mode, darken photos with white backgrounds. Test dark + Increase Contrast + Reduce Transparency together. [12]
- Use the accent colour only for primary actions, status and the selected-tab icon. [13]

## 8. Charts & sparklines
- Price over time is a line chart (add point marks where data was sampled). Comparisons are bars starting at 0. Avoid pie, donut, stacked and radar charts for reading values. [17,62,63]
- **CONFLICT**: the profile's skill radar encodes by area and angle, which NN/g rates poorly. Pair it with a labelled horizontal bar list or replace it. [63]
- Above every chart, put a takeaway headline (e.g., «میلگرد این هفته ۲٫۱٪ گران‌تر شد»), plus a subtitle with the unit and period. [17,18,65]
- Price line charts use a dynamic y-range (don't force zero); bar charts start at zero. [17]
- Use familiar tick steps (۵۰۰، ۱۰۰۰…), 3–5 gridlines‡, and light grid and labels so the data dominates. Keep axis labels short, put units in the title, and use the full plot width. [17]
- The whole plot area is the scrub target. Show the value and Jalali date above the finger, and never hide the key value behind interaction. [17]
- Keep Swift Charts' per-mark accessibility labels and add a chart title and summary for Audio Graphs. Hide tick labels from VoiceOver. Use real values, not "sharply". Write «۲۷ آذر», not "9/27". [17,29]
- Signal data changes with more than animation (text or an announcement), so VoiceOver and Reduce Motion users notice them. [17]
- The same series keeps the same mark type, colours and window on Home, Deals and the quiz reveal. The expanded chart reuses the small chart's style. [18]
- Sparklines are word-sized (≈ 64–96 × 20–28 pt‡): no axes, grid or frame, a dot on the last point, and the latest value plus change as text beside them. [76]
- Every sparkline in a list uses the same time window, with one accessibility label, e.g., «۷ روز: از X به Y، +Z٪». [17,18]
- Data lines need ≥ 3:1 against the background. Separate series by dash or shape, not only hue. [17,74]
- The quiz reveal annotates the one point the explanation talks about, rather than the whole dataset. [18,63]
- Axes use Persian digits with compact units (هزار، میلیون); callouts show the exact value. [87‡]
- **UNCLEAR**: how Swift Charts mirrors under RTL. If you keep time left→right inside the RTL UI, set the chart's layout direction explicitly and check the axis sides. [88,89]
- Put the y-axis on the side of the newest data so its labels don't stick out past the chart's leading edge. [17]
- No chart animation under Reduce Motion; otherwise ≤ 300 ms. [15,56]

## 9. Motion, haptics & celebrations
- Every motion has a purpose and never carries information alone; pair it with text or haptics. [15]
- Durations: tap feedback ≈ 100 ms; screen changes 200–300 ms; pop-ups ≈ 300 ms in and 200–250 ms out; > 400 ms only for big moves; ease-out on entry. [56]
- Don't add custom motion to frequent actions (story advance, list taps). The more often something happens, the shorter and subtler its motion. [15,56]
- Every animation can be interrupted; the next tap never waits for an animation to finish. [15]
- Under Reduce Motion, replace slides and zooms with fades, tighten springs, and drop parallax, blur animations and confetti. [28]
- Celebrations (level-up, badge, streak milestone): ≤ 1 full-screen celebration per session‡, ≈ 1–1.5 s of motion‡, tap to skip. Then a static card with an explicit «ادامه» button, never a timed auto-dismiss. [15,28]
- Never more than 3 flashes per second, and no full-screen red or white flash on a wrong answer. [75]
- Offer an in-app «کاهش جلوه‌ها» (reduce effects) switch on top of the system setting. [32,72]
- Haptic map: correct → `.success`; wrong → `.error`; time-out → `.warning`; answer/chip/stake change → `.selection`; level-up → one `.success`; story advance → none. [16]
- Match haptic sharpness to the animation, and keep haptics in sync with sound. [16]
- No long or repeating haptics: no tick every second of the countdown, at most one cue at 5 s‡. [16]
- Settings has haptics and sound switches; the app works fully without both. [16,28]
- Use animated SF Symbols (e.g., a bounce on XP gain) sparingly. The XP count-up takes ≤ 0.5 s‡ and is skipped under Reduce Motion. [14,15]

## 10. Feedback, loading, empty & error states
- Highlight a tap within 0.1 s. Show "working" after 1 s. After 10 s, show an estimate and a Cancel. [55]
- Under 1 s, show no indicator. For 1–10 s, use a skeleton for full screens and a spinner for single modules. Over 10 s, or for non-page tasks, use a determinate bar. [55,57]
- Show cached data at once with «به‌روزرسانی: ۱۰ دقیقه پیش» and refresh in the background. Refresh automatically; pull-to-refresh is an extra. [19,24]
- Offline, keep the content and show a small inline label or banner, never an alert. [21,52]
- Slow buttons show an in-button spinner and a changed label («در حال ثبت…»). [8]
- Quiz progress is determinate («۲ از ۵»). Never swap a spinner for a bar mid-task. [19,46]
- Empty state = why it's empty + what this area does + one action button. Never show "no items" while loading. [34,51]
- Error messages sit next to the cause, in plain Persian. They state the problem and the fix, with no blame, no codes and no jokes on repeat errors. Keep the user's input. [34,52]
- Match the channel to severity: inline or toast for minor issues, a banner for service problems, a modal alert only for a blocking critical problem. [21,52]
- Confirm a significant completion (prediction sent, chips staked) inline with a haptic, not with an alert. [16,20]
- On the data-quality page, put the status next to each source (fresh/delayed/estimated): icon + label + time + what it means for the user. [2,20,46]
- When something can't be done (e.g., predictions are locked), say why and when it reopens. [20]
- Alerts: title ≤ 2 lines, specific verb buttons, Cancel on the leading side. Use the destructive style only for destruction the user didn't intend, and "OK" only in informational alerts. [21]

## 11. Onboarding, permissions & notifications
- The launch screen is the first screen's background: no text, no logo. [23]
- No deck-of-cards tutorial. If an intro is unavoidable: ≤ 3 cards‡, one idea each, a visible «رد شدن» (skip), never shown again, and findable in Settings. [22,47]
- Teach by doing. Session 1 is a real brief and one easy question; we suggest the first quiz runs untimed‡. [22,32,47]
- Show tips one at a time at first encounter (TipKit), never chains of coach marks. [22,48]
- Postpone setup (goals, reminder time) until after the first value, using sensible defaults. [22,47]
- Never request a rating during onboarding or mid-task. Ask after a milestone at a natural break, ≥ 1–2 weeks apart, with the system prompt. [35]
- Ask for notification permission when its value is visible: after the first finished day, or when the user sets a reminder time. Never at first launch. [27,43,58]
- The pre-permission screen says what notifications will contain and has one button, «ادامه», that opens the system alert. No "Allow" look-alike and no second action. [27]
- Alternative: provisional authorization (quiet delivery and a Keep/Turn Off choice), upgrading later. [43]
- Write the usage string as one active, specific sentence. [27]
- No feature, XP or reward may depend on turning notifications on. [45]
- Send the daily reminder at a user-chosen time. "Streak at risk" fires only if today's goal is undone, and never on the same day as the reminder‡. [25,58]
- Use the Active (or Passive) interruption level, never Time Sensitive, for reminders or promotions. [26]
- Lead the copy with value, keep it concise, leave out the app name, and set a hidden-preview placeholder («یادآور روزانه»). [25]
- **CONFLICT**: the HIG discourages notifications telling people to do tasks in the app, but reminders are the habit trigger. Phrase them as information (today's price move or question), not orders. [25,79]
- No guilt, shame or sad-mascot copy. After 3 ignored days‡, pause and say so inside the app, never with a passive-aggressive push. [25,60,79]
- Never badge the app icon with streak, XP or prices; badges count unread notifications only. **CONFLICT**: Duolingo reports +6% DAU from a red badge. Follow Apple. [25,79]
- Provide in-app notification settings (times, types, pause) and check authorization status before scheduling. [26,43,58]

## 12. Accessibility
- Give every custom control and meaningful image a Persian label. Hide decorative art (confetti, mascots) from VoiceOver. [29]
- The XP bar is one element («سطح ۴، ۳۲۰ از ۵۰۰ امتیاز»); the streak reads «۱۲ روز پیاپی». [29]
- Give each screen a unique title and mark section headings. Group card image + caption, and announce reveals, level-ups and layout changes. [29]
- Expose the story tap zones as «بعدی»/«قبلی» buttons, and turn auto-advance off under VoiceOver. [28,29]
- Every gesture has a button alternative (swipe-to-dismiss → Close). Prefer explicit dismissal over timers. [28]
- Timed quiz: offer off or ≥ 10× extension (WCAG 2.2.1). **UNCLEAR**: whether a game timer counts as "essential". [28,71]
- Anything that moves automatically for more than 5 s (story auto-advance, tickers) needs pause/stop. [75]
- Read and test each setting: Dynamic Type to AX5, Bold Text, Increase Contrast, Reduce Transparency, Reduce Motion, Differentiate Without Color, Dim Flashing Lights, Prefer Cross-Fade. [11,28]
- Make Voice Control work by matching visible text to accessibility labels. Assistive Access mode runs brief → quiz with one task per screen. [28]
- Audit with Accessibility Inspector, and fill in App Store Accessibility Nutrition Labels honestly. [28]

## 13. RTL & Persian
- Ship `fa` as the development/only localization so iOS lays the app out RTL natively. Use leading/trailing everywhere, never left/right. [9,30]
- Mirror: screen order, the back chevron, next/previous, progress bars (fill right→left), sliders (minimum at right), the XP bar, story segments (first at right), the chip slider and carousels. [30,88]
- Story taps: the left (trailing) ≈ ⅔ advances and the right ≈ ⅓ goes back; swipe left→right to advance‡. [30‡]
- Don't mirror: the digits of a number, phone numbers, clock icons, the circular countdown ring (stays clockwise), the refresh icon, the checkmark, play/pause/ff/rewind and media scrubbers, logos, photos, or vertical up/down arrows. [30,88]
- SF Symbols with forward/backward names auto-flip. Mark custom directional images with `.flipsForRightToLeftLayoutDirection(true)`. [14,30]
- Reverse the order of items or images only when the order means something (chronology, ranking), except charts (§8). [30]
- Align each paragraph by its own language (Persian right, an English quote left). Lists keep one alignment. [30]
- Use Persian digits U+06F0–06F9, never Arabic-Indic U+0660–0669. Let `fa` formatters insert ٫ U+066B, ٬ U+066C, ٪ U+066A and the LRM-prefixed sign. [85,87]
- Keep Latin digits only for strings users copy into other systems (grades like ST37, order IDs, URLs, emails), always LTR-isolated. [85,86‡]
- Text fields accept Persian, Arabic-Indic and Latin digits, normalised before parsing. Normalise Arabic ي/ك to Persian ی/ک in data and search. [85‡]
- Never reverse numerals, except sequences that show progress or counting direction (e.g., a level path from ۱ to ۱۰ runs right→left). [30]
- Isolate embedded opposite-direction runs with FSI/LRI…PDI (U+2068/U+2066…U+2069). Prefer isolates to embeddings, and use LRM/RLM only to fix a single boundary. [86]
- Breakage happens at run edges with %, +, −, /, parentheses and ranges («۱۰–۲۰»). Build strings with formatters and string-catalog placeholders, then test them. [86,87]
- Use Persian unit words after the number (تومان، کیلوگرم، تن) and one price unit app-wide, stated in titles. [17,46]
- Dates: `Calendar(identifier: .persian)` + the `fa` locale, set explicitly (don't trust the device calendar), e.g., «۲۷ آذر ۱۴۰۵». [87]
- The Iranian week starts Saturday and the weekend is Friday. Use this for weekly predictions, leagues and calendar grids. [87]
- Streak and mission days are calendar dates in the device's local time zone, not server time. [79]
- No letter-spacing and no kashida/tatweel stretching for emphasis. [85,91]
- Arabic-script ascenders and descenders reach further than Latin, so use no fixed-height text boxes and no clipping. Give mixed Latin/Persian lines extra height. [11,85]
- Use the ZWNJ (U+200C, نیم‌فاصله) in compounds and affixes (می‌شود، قیمت‌ها), never a space. Keep it through string processing and search. [85]
- Copy uses Persian punctuation: ، ؛ ؟ « ». [85‡]

## 14. Gamification & habit
**Do**
- Start from the learner. Every mechanic serves "read the market better". XP comes from finished briefs, correct answers, reading explanations and calibrated predictions. [61,83]
- Feed competence: skill bars, an accuracy trend, mastery badges. Positive informational feedback raises intrinsic motivation. [81,82]
- One 60-s brief or one quiz keeps the streak; lower bars kept 40% more users on 7-day streaks. [78,79]
- Freezes are earned by activity, never bought, and you can hold up to 2. Show the count calmly on Home. [77,78]
- Offer a free repair within 24 h‡ by doing an extra session, or a weekly-goal mode (e.g., 5 of 7 days‡). [78,79]
- A broken streak keeps "best streak", celebrates the run and invites a restart («۴۲ روز عالی بود؛ از امروز دوباره؟»). One missed day doesn't harm habit forming. [78,79,80]
- Mark milestones at 3, 7, 14, 30, 50, 100 and 365 days‡, with animation only at milestones. The first week matters most: show a 7-day row. [77,79]
- Show 3 missions a day, each ≤ 2 min‡, all finishable today, each with a visible progress bar. [46,67]
- Weekly prediction: explain scoring before staking, reveal the result with an explanation and a chart, and reward the reasoning, not only being right. [46,81‡]
- Run a weekly recurring league in small groups (≤ 30‡) that shows ±3 neighbours, with a private mode. [31,84]
- Rare, unexpected delight is fine. Core rewards stay predictable and earned. [81]
- If you use Game Center, use its terms (Achievements, Leaderboards) and keep the access point off quiz screens. [31]

**Don't**
- No guilt, shame, sad mascots, "your streak will die" copy, or confirmshaming on decline (e.g., «نه، نمی‌خواهم بهتر شوم»). [60,79]
- No nagging: never repeat a request the user already declined (notifications, ratings, joining the league). [35,60]
- No false urgency: no live countdown to midnight on Home. Show "today's goal: not done" calmly‡. [60,79]
- Don't sell chips, freezes or repairs; no loot boxes; chips are never convertible to money (gambling rules). [45,83]
- No grinding: no XP for repetitive low-value taps, and cap daily XP from repeated quizzes‡. [83]
- No playing-by-appointment: the weekly prediction has a whole-week window with the lock time shown in advance. [83]
- No endless quiz feed. End each day with a clear «برای امروز کافی است» state. [60,83‡]
- No public bottom ranks, shaming demotions or absolute global leaderboards. [84]
- No XP for turning on notifications, sharing or rating. [35,45]
- No volume-only badges ("1000 taps"); badges mark skill or habit milestones. [82‡]

## 15. Attention-span design
- Each screen has one primary action. Home's top card is the "next best action" (continue the brief, or today's quiz). [8,67]
- A daily session runs ≈ 3 min: a 60-s brief, 5 × 15-s questions and reveals‡. Game Center sizes challenges at 1–5 min. [31]
- One idea per story card, ≤ 2 short sentences‡, key number first (inverted pyramid). [64,65]
- ≤ 10 story segments, since more than 10 dots are hard to count; aim for 5–7‡. [33]
- 3–4 answer options‡, 3 prediction choices, and 3 stake presets‡ rather than free entry (Hick's law). [36,67]
- Always show position: the segment bar, «۲ از ۵» and XP to the next level. [19,46]
- Recognition over recall: the question and the reveal show the same chart and number. [46]
- Explanations start with a one-line answer, with «بیشتر بدانید» for depth. [49]
- Cut decoration that carries no meaning, and keep moving elements to one at a time. [15,66]
- Show partly finished missions (Zeigarnik effect) as encouragement, never as pressure. [78,79]

## 16. Where sources disagree or are unclear
- Size and contrast: touch is Apple 44 pt vs NN/g 1 cm (≈ 60 pt‡) vs WCAG 24 px; large text is Apple ≥ 18 pt or any bold vs WCAG ≈ 24 px or 19 px bold → 44 floor, 56–60 for timed targets, WCAG contrast. [8,28,53,69,70]
- RTL: Material says don't mirror charts or media glyphs; Persian readers often expect right→left charts (Wikimedia); Apple is silent on both → choose one, test it, stay consistent. [30,88,89]
- Time pressure and reminders: the HIG says minimise time-boxed UI and discourages "do X" notifications; the WCAG "essential" exception is unclear for games → adjustable timer, informational reminders. [25,28,71]
- Engagement data vs the rules: a red icon badge (+6% DAU) and late-streak loss aversion work, but the HIG forbids the badge, and one missed day doesn't harm habit forming → no badge, forgiveness first. [25,77,79,80]
- Mixed or thin evidence: leaderboards (small relative boards look safer); brand font for body text (fine if Dynamic Type and Bold Text work). [11,13,84]
- Not documented anywhere: minimise-on-scroll without an accessory, whether a search tab counts toward 5, Swift Charts' RTL mirroring, Vazirmatn's tabular digits → test on device. [3,5,44]

## Review checklist (yes = pass)
1. Is glass only on floating controls, with none on cards, rows or charts?
2. Is there no glass on glass (badges or chips on bars)?
3. Is at most one tinted primary action visible?
4. Exactly 5 tabs, filled icons, one-word labels, first tab on the right?
5. Is the tab bar visible on every non-modal screen?
6. Does the back chevron point right, and does Close use the xmark symbol (no text "Back/Close")?
7. Are titles ≤ 15 characters, and never the app name?
8. Are all numbers in Persian digits (except copyable codes like ST37), with ٫ ٬ ٪ and signs placed correctly?
9. Do mixed Persian/Latin strings render in order (no jumped %, +, or parentheses)?
10. No letter-spacing, unbroken joins, and a ZWNJ in «می‌شود»-type words?
11. No clipped dots or descenders, with comfortable multi-line leading?
12. Are all dates Jalali with Persian month names?
13. Do the XP, progress and story segments fill right→left, with the countdown ring clockwise?
14. Are the clock, checkmark and media glyphs un-mirrored?
15. Does each chart have a takeaway headline plus its unit and period?
16. Does every chart and sparkline use the same time direction?
17. Is up/down shown by sign + arrow + colour?
18. Are chart lines and control borders clearly ≥ 3:1 against the background?
19. Do sparklines lack axes and frames, and show their last value as text?
20. Does every number have an "as of" time and a way to open its provenance?
21. Are all targets ≥ 44 pt with ≥ 12 pt gaps, and quiz answers ≥ 56 pt tall in the lower half?
22. Is the last row and every focused element clear of the floating tab bar?
23. Is there one primary action per screen, within thumb reach?
24. At AX5: no truncation, no overlap, stacked layout?
25. At the default size, is body ≈ 17 pt with nothing below 11 pt?
26. Is text contrast ≥ 4.5:1 (3:1 only at ≥ 24 pt regular or ≥ 19 pt bold)?
27. In Dark Mode: no glowing white images, and all text legible?
28. Under Increase Contrast or Reduce Transparency, is glass frosted, are borders shown, and is everything legible?
29. Under Reduce Motion, does a celebration appear as a static card without confetti?
30. Is a relaxed quiz option reachable, with the timer shown as a number and progress («۲ از ۵») visible?
31. Does a wrong answer show an icon + text + explanation + chart, with no red full-screen flash?
32. Does each empty state say why it's empty, what the area is for, and offer one action?
33. Are errors inline, plain, specific, blame-free, code-free and fix-oriented?
34. Loading: skeleton or cached data with a timestamp, and no alert when offline?
35. Sheet: grabber, Close button, the key fact at the medium detent, no stacked sheet?
36. No launch alert, and a launch screen without text or logo?
37. Is the notification copy free of guilt, value-first and without the app name, at ≤ 1 per day?
38. Does the permission pre-screen have a single «ادامه» button and no fake "Allow"?
39. Does the streak UI show freezes and the best streak, and does a broken-streak message praise past effort?
40. Does the league show neighbours, hide bottom ranks and offer a private option?
41. Is there no "buy chips", no "buy freeze" and no money wording anywhere?
42. No app-specific dark-mode toggle, with switches for haptics, sound and effects in Settings?

## Sources
1. HIG Materials. https://developer.apple.com/design/human-interface-guidelines/materials
2. HIG Color. https://developer.apple.com/design/human-interface-guidelines/color
3. HIG Tab bars. https://developer.apple.com/design/human-interface-guidelines/tab-bars
4. HIG Toolbars (incl. navigation bars). https://developer.apple.com/design/human-interface-guidelines/toolbars
5. HIG Search fields. https://developer.apple.com/design/human-interface-guidelines/search-fields
6. HIG Sheets. https://developer.apple.com/design/human-interface-guidelines/sheets
7. HIG Modality. https://developer.apple.com/design/human-interface-guidelines/modality
8. HIG Buttons. https://developer.apple.com/design/human-interface-guidelines/buttons
9. HIG Layout. https://developer.apple.com/design/human-interface-guidelines/layout
10. HIG Scroll views. https://developer.apple.com/design/human-interface-guidelines/scroll-views
11. HIG Typography (Dynamic Type tables). https://developer.apple.com/design/human-interface-guidelines/typography
12. HIG Dark Mode. https://developer.apple.com/design/human-interface-guidelines/dark-mode
13. HIG Branding. https://developer.apple.com/design/human-interface-guidelines/branding
14. HIG SF Symbols. https://developer.apple.com/design/human-interface-guidelines/sf-symbols
15. HIG Motion. https://developer.apple.com/design/human-interface-guidelines/motion
16. HIG Playing haptics. https://developer.apple.com/design/human-interface-guidelines/playing-haptics
17. HIG Charts. https://developer.apple.com/design/human-interface-guidelines/charts
18. HIG Charting data. https://developer.apple.com/design/human-interface-guidelines/charting-data
19. HIG Progress indicators. https://developer.apple.com/design/human-interface-guidelines/progress-indicators
20. HIG Feedback. https://developer.apple.com/design/human-interface-guidelines/feedback
21. HIG Alerts. https://developer.apple.com/design/human-interface-guidelines/alerts
22. HIG Onboarding. https://developer.apple.com/design/human-interface-guidelines/onboarding
23. HIG Launching. https://developer.apple.com/design/human-interface-guidelines/launching
24. HIG Loading. https://developer.apple.com/design/human-interface-guidelines/loading
25. HIG Notifications. https://developer.apple.com/design/human-interface-guidelines/notifications
26. HIG Managing notifications. https://developer.apple.com/design/human-interface-guidelines/managing-notifications
27. HIG Privacy (requesting permission). https://developer.apple.com/design/human-interface-guidelines/privacy
28. HIG Accessibility. https://developer.apple.com/design/human-interface-guidelines/accessibility
29. HIG VoiceOver. https://developer.apple.com/design/human-interface-guidelines/voiceover
30. HIG Right to left. https://developer.apple.com/design/human-interface-guidelines/right-to-left
31. HIG Game Center. https://developer.apple.com/design/human-interface-guidelines/game-center
32. HIG Designing for games. https://developer.apple.com/design/human-interface-guidelines/designing-for-games
33. HIG Page controls. https://developer.apple.com/design/human-interface-guidelines/page-controls
34. HIG Writing. https://developer.apple.com/design/human-interface-guidelines/writing
35. HIG Ratings and reviews. https://developer.apple.com/design/human-interface-guidelines/ratings-and-reviews
36. HIG Segmented controls. https://developer.apple.com/design/human-interface-guidelines/segmented-controls
37. HIG Going full screen. https://developer.apple.com/design/human-interface-guidelines/going-full-screen
38. WWDC25 "Meet Liquid Glass". https://developer.apple.com/videos/play/wwdc2025/219/
39. WWDC25 "Get to know the new design system". https://developer.apple.com/videos/play/wwdc2025/356/
40. WWDC25 "Build a SwiftUI app with the new design". https://developer.apple.com/videos/play/wwdc2025/323/
41. Apple docs, UIDesignRequiresCompatibility. https://developer.apple.com/documentation/bundleresources/information-property-list/uidesignrequirescompatibility
42. Apple docs, Applying custom fonts to text. https://developer.apple.com/documentation/swiftui/applying-custom-fonts-to-text
43. Apple docs, Asking permission to use notifications. https://developer.apple.com/documentation/usernotifications/asking-permission-to-use-notifications
44. Apple docs, availability (glass, minimise and accessory are iOS 26+; SensoryFeedback is iOS 17+). https://developer.apple.com/documentation/swiftui/view/glasseffect(_:in:) · https://developer.apple.com/documentation/swiftui/view/tabbarminimizebehavior(_:) · https://developer.apple.com/documentation/swiftui/view/tabviewbottomaccessory(content:) · https://developer.apple.com/documentation/swiftui/sensoryfeedback
45. App Store Review Guidelines (3.1.1 loot boxes, 4.5.4, 5.1.1(v), 5.1.2(i), 5.3). https://developer.apple.com/app-store/review/guidelines/
46. NN/g, 10 usability heuristics. https://www.nngroup.com/articles/ten-usability-heuristics/
47. NN/g, Mobile app onboarding. https://www.nngroup.com/articles/mobile-app-onboarding/
48. NN/g, Mobile instructional overlays. https://www.nngroup.com/articles/mobile-instructional-overlay/
49. NN/g, Progressive disclosure. https://www.nngroup.com/articles/progressive-disclosure/
50. NN/g, Confirmation dialogs. https://www.nngroup.com/articles/confirmation-dialog/
51. NN/g, Empty states. https://www.nngroup.com/articles/empty-state-interface-design/
52. NN/g, Error-message guidelines. https://www.nngroup.com/articles/error-message-guidelines/
53. NN/g, Touch target size. https://www.nngroup.com/articles/touch-target-size/
54. NN/g, Fitts's law. https://www.nngroup.com/articles/fitts-law/
55. NN/g, Response times: 3 limits. https://www.nngroup.com/articles/response-times-3-important-limits/
56. NN/g, Animation duration. https://www.nngroup.com/articles/animation-duration/
57. NN/g, Skeleton screens. https://www.nngroup.com/articles/skeleton-screens/
58. NN/g, Push notifications. https://www.nngroup.com/articles/push-notification/
59. NN/g, Bottom sheets. https://www.nngroup.com/articles/bottom-sheet/
60. NN/g, Deceptive patterns. https://www.nngroup.com/articles/deceptive-patterns/
61. NN/g, Gamification in the UX (video). https://www.nngroup.com/videos/gamification-user-experience/
62. NN/g, Choosing chart types. https://www.nngroup.com/articles/choosing-chart-types/
63. NN/g, Preattentive attributes in dashboards. https://www.nngroup.com/articles/dashboards-preattentive/
64. NN/g, Chunking. https://www.nngroup.com/articles/chunking/
65. NN/g, Inverted pyramid. https://www.nngroup.com/articles/inverted-pyramid/
66. NN/g, Minimize cognitive load. https://www.nngroup.com/articles/minimize-cognitive-load/
67. Laws of UX, Hick's law. https://lawsofux.com/hicks-law/
68. Hoober (2013), How do users really hold mobile devices. https://www.uxmatters.com/mt/archives/2013/02/how-do-users-really-hold-mobile-devices.php
69. WCAG 2.2 (1.4.3 contrast, large-text definition). https://www.w3.org/TR/WCAG22/
70. WCAG 2.2 Understanding 2.5.8 Target Size (Minimum). https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html
71. WCAG 2.2 Understanding 2.2.1 Timing Adjustable. https://www.w3.org/WAI/WCAG22/Understanding/timing-adjustable.html
72. WCAG 2.2 Understanding 2.3.3 Animation from Interactions. https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html
73. WCAG 2.2 Understanding 2.4.11 Focus Not Obscured. https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html
74. WCAG 2.2 Understanding 1.4.11 Non-text Contrast. https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html
75. WCAG 2.2 Understanding 2.2.2 Pause, Stop, Hide (and 2.3.1). https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html
76. Tufte, Sparkline theory and practice. https://www.edwardtufte.com/notebook/sparkline-theory-and-practice-edward-tufte/
77. Duolingo blog, The habit-building research behind your streak (2022). https://blog.duolingo.com/how-duolingo-streak-builds-habit/
78. Mobbin, Streaks are about losing: 859 streak designs (2026). https://mobbin.com/blog/streaks-are-about-losing-a-study-of-859-streak-designs
79. Smashing Magazine, Designing a streak system (Feb 2026). https://smashingmagazine.com/2026/02/designing-streak-system-ux-psychology/
80. Lally et al. (2010), habit formation (UCL summary; DOI 10.1002/ejsp.674). https://www.ucl.ac.uk/news/2009/aug/how-long-does-it-take-form-habit
81. Deci, Koestner & Ryan (1999), meta-analysis of rewards and intrinsic motivation. https://pubmed.ncbi.nlm.nih.gov/10589297/
82. Sailer et al. (2017), How gamification motivates. https://opus.bibliothek.uni-augsburg.de/opus4/frontdoor/index/index/docId/109059
83. Zagal, Björk & Lewis (2013), Dark patterns in the design of games. https://research.chalmers.se/en/publication/177148
84. Relative vs absolute leaderboards study (HKU; read at abstract level only). https://hub.hku.hk/bitstream/10722/368255/1/content.pdf
85. W3C, Arabic & Persian Layout Requirements (Oct 2025 draft). https://www.w3.org/TR/alreq/
86. W3C, Unicode controls vs markup for bidi. https://www.w3.org/International/questions/qa-bidi-unicode-controls
87. Unicode CLDR, `fa` number symbols, Persian calendar, week data. https://github.com/unicode-org/cldr-json/blob/main/cldr-json/cldr-numbers-full/main/fa/numbers.json
88. Material Design v1, Bidirectionality. https://m1.material.io/usability/bidirectionality.html
89. Wikimedia task T396690, RTL chart direction. https://phabricator.wikimedia.org/T396690
90. Vazirmatn package variants (UI, Non-Latin, Farsi-Digits). https://rastikerdar.github.io/vazirmatn/fa/docs/Vazirmatn-Files-fa
91. W3C CSS Text 3 §7.2.1, Cursive scripts and letter-spacing. https://www.w3.org/TR/css-text-3/#cursive-tracking
