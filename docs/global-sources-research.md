> Research notes of 2026-12-18 (sources, access routes, licence terms, assessment codes). Claims are marked verified / snippet / not verified; check the provider before relying on a code.
>
> Owner decision (2026-12-18): licensing is handled by the owner's company and legal team. The app enforces no licence rules; the licence notes below are background only.

# Global steel-chain price sources: access routes, licences, codes and import design

Research date: 2026-12-18. Scope: how a paying subscriber can legitimately get global benchmark prices for the iron-ore-to-steel chain (ore, concentrate, pellet, DRI/HBI, scrap, billet, slab, rebar, wire rod, sections, HRC/CRC/HDG, pipe) into an internal monitoring database, using only **provider exports (CSV/XLSX), a licensed API, or manual entry**. Scraping is excluded in every case.

**How to read the evidence**

- **[verified]**: I read the primary page or file myself (fetched, or downloaded and parsed).
- **[snippet]**: the claim comes from a search-engine snippet of the cited URL. The page itself refused automated fetching (HTTP 403 or a JS-only page), so I could not read it in full. Confirm these with the provider before relying on them.
- **[not verified]**: I found no public evidence. The claim is stated as unknown.

Every claim carries a URL inline or a source key such as `[FM-TC]`, which resolves in the **Source index** at the end.

---

## Summary table

| Provider | Legitimate access methods | Licence notes (short) | Best import route for this platform |
|---|---|---|---|
| **S&P Global Platts** | Excel Add-In; Market Data REST API (`api.platts.com`); Platts Connect web platform; datafeeds via ICE and LSEG `[SPG-DEL]` `[SPG-SDK]` `[SPG-ICE]` `[LSEG-PL]` | Internal use only, "solely within Subscriber's own information technology systems", named Authorized Users, scraping banned. Derived Data needs an addendum and possibly fees. Data must be deleted on termination. **The sanctions clause bars subscribers "located, organized, or resident in an Embargoed Country"** `[SPG-MSA]` | **Market Data API** (`history/symbol` plus `correction/modified-date`) run by one licensed service user, or **Excel Add-In export → XLSX upload**. Only after written clearance on location and sanctions, plus a Derived Data addendum. |
| **Fastmarkets (incl. Metal Bulletin / AMM)** | Physical Prices API v2 (`api.fastmarkets.com/physical/v2`); Excel Add-In; dashboard export (.csv/.xlsx/values/formulas/PDF/PNG); Market Data API (exchange prices) `[FM-API]` `[FM-XL]` `[FM-EXP]` `[FM-MDAPI]` | Internal business purposes only, Authorized Users, "a single copy" per user. **No redistribution "to any party"** without a Distribution licence. Fastmarkets owns Derived Data. AI use is prohibited. Copies, backups included, are deleted on termination `[FM-TC]` `[FM-LIC]` | **Physical Prices API with `revisionHistory=include`** under a Distribution licence, or **dashboard .xlsx / Excel Add-In (FillSetting=ValueOnly) → XLSX upload**. Every app viewer must be a licensed user. |
| **Metal Expert** | [not verified]. The site blocks automated clients, so its terms and products could not be read (https://www.metalexpert.com/en/pages/terms_conditionsen.html) | Unknown. Ask in writing. | **Manual entry** (with evidence attached) until the provider states an export or API route and its terms in writing. |
| **Argus** | Argus Direct for Spreadsheets (Excel add-in), API, FTP CSV files, Snowflake [snippet] `[ARG-DS]` `[ARG-DOC]` `[ARG-XL]` | No credential sharing; no circumventing access controls [snippet] `[ARG-TOU]` | Excel add-in or FTP CSV under licence (only if Argus series are bought, e.g. HRC FOB China, which settles LME HRC). |
| **Mysteel** | DataBuffet Excel add-in; Data Feed API over HTTP [snippet] `[MYS-DP]` `[MYS-XL]` | Terms not read; no public pricing found | DataBuffet Excel export → upload, or the Data Feed API. |
| **SteelOrbis** | Web subscription. No export or API documented `[SO-TOU]` | Bans copying and reproduction and "Obtaining excessive information from Website" `[SO-TOU]` | Manual entry, if the subscription terms allow it (confirm). |
| **Kallanish** | Price Analyser export to Excel `[KAL-PA]` | Terms not read | Price Analyser XLSX → upload. |
| **BigMint (ex-SteelMint)** | Excel download; "API plugin" `[BM-BRO]` | Terms not read | Excel download → upload (Indian billet, DRI and pellet are its strength). |
| **Free/official** (World Bank, IMF, FRED, ECB, NBS China, worldsteel press) | Stable XLSX/CSV/API files | CC BY 4.0 (World Bank), attribution (IMF, FRED/ECB) | Automated download of the official file, keeping the raw file and its hash (Section 3). |
| **Exchanges** (CME, LME, SHFE, DCE, SGX) | Licensed data products; websites are display-only | CME and LME need a licence for internal and non-display use, and CME bans harvesting `[CME-ADV]` `[LME-POL]`. SHFE delayed licence fee "temporarily exempted" `[SHFE-MD]` | Licensed EOD file from the exchange or a vendor, or manual entry of the settlement. Do not harvest the websites. |

---

## 0. Access limits during this research (none circumvented)

| Site | What happened |
|---|---|
| spglobal.com (subscriber notes, methodology PDFs, terms) | HTTP 403 to automated fetch. Platts codes below are from search snippets of those URLs, marked [snippet]. |
| metalexpert.com | Returns "Access to site services is temporarily restricted…" with a violation notice. It actively blocks automated clients, so terms, products and codes could not be read. |
| argusmedia.com | Pages render through JavaScript and came back empty. Facts are from search snippets. |
| balticexchange.com | Bot "Challenge Validation" page. |
| dce.com.cn, stats.customs.gov.cn | HTTP 503. |
| lme.com | HTTP 403. Facts from snippets of LME PDFs and pages. |
| developer.spglobal.com, marketplace.spglobal.com | Empty (JS-rendered). API details were taken from the public Apache-2.0 SDK instead `[SPG-SDK]`. |

---

## 1. Paid providers: export methods, formats and licence terms

### 1.1 S&P Global Commodity Insights, Platts brand

**Delivery channels**

- **Excel Add-In**, with a 4-week trial offered `[SPG-DEL]` [snippet] and add-in training material `[SPG-XL]`.
- **Platts Connect**, the web platform `[SPG-CONNECT]` [snippet]. I found **no documentation of a CSV export button** in Platts Connect [not verified].
- **Market Data API** [verified, from the official SDK source] `[SPG-SDK]`:
  - Base URL `https://api.platts.com` (`spgci/config.py`).
  - Token: POST username and password to `/auth/api`, which returns an `access_token`. The legacy "appkey" is deprecated.
  - Endpoints: `market-data/v3/value/current/symbol`, `…/history/symbol`, `…/current/mdc`, `…/history/mdc`. Corrections: `…/correction/symbol`, `…/correction/symbol-bate`, `…/correction/mdc` and `…/correction/modified-date`. Reference data: `market-data/reference-data/v4/search` (`spgci/market_data.py`).
  - Query parameters: `filter` (e.g. `symbol IN ("IODBZ00") AND bate IN ("c") AND assessDate >= "2026-01-01"`), `page`, and `pageSize`, which defaults to 10,000 in the SDK.
  - Response: `results[].symbol` with a `data[]` array of `bate`, `value`, `assessDate`, `modDate` and `isCorrected`.
  - Reference data fields include commodity, currency, uom, delivery_region_basis, mdc, assessment_frequency and benchmark.
  - The client reads an `x-ratelimit-remaining-day` header (`spgci/auth.py`, `spgci/api_client.py`).
  - Developer portal: `[SPG-DEV]` (JS-only; not read).
- **Third-party redistribution channels**:
  - ICE lists "S&P Global Energy Platts Market Data" for ICE Connect, API, ICE XL and bulk files, with history back to 1970 `[SPG-ICE]` [verified].
  - LSEG also carries Platts assessments `[LSEG-PL]` [snippet].
  - These still require a Platts entitlement.
- **Export file format**: the API returns JSON. The Excel Add-In writes into a workbook, which you save as XLSX or CSV. Platts symbol notices use the columns `MDC | Symbol | Bates | Dec | Freq | Curr | UOM | Description` (e.g. Freq `DW` = daily weekdays, `WA` = weekly), per the price-symbol notices `[SPG-SYM-IO]` [snippet].
- **Bates**: since July 2022, Asian steel and scrap assessments publish a **single close value** rather than high/low `[SPG-CLOSE]` [snippet].

**Licence terms.** Source: the SPGCI Master Subscription Agreement (2022), from a publicly filed copy `[SPG-MSA]` [verified]. Your contract version may differ, so get your own MSA and Services Attachment.

- **§1.A Internal use**: the licence is "to access and use internally within Subscriber's business, and solely within Subscriber's own information technology systems … only for Subscriber's own internal business and only through its Authorized Users".
- **§1.B Users and scraping**: access is limited to Authorized Users "expressly named in the applicable Services Attachment". The subscriber "will not engage in any screen scraping, use any spider or other automatic data collection method".
- **§1.C Derived Data**: Derived Data is data created "as a result of combining, processing, changing, converting or calculating the Information". Creating it needs permission in the Services Attachment or a Derived Data Addendum, which "may be subject to the payment of additional fees". Unit conversions, spreads and netbacks in this platform are Derived Data.
- **§1.D**: no use to create indices or financial products.
- **§4.C Termination**: "expunge the relevant Information, Derived Data… from all of Subscriber's electronic or other systems". The only exception is retention for compliance purposes.
- **§13.B Sanctions**: the subscriber represents that it is not "located, organized, or resident in an Embargoed Country", and "Subscriber shall neither distribute nor redistribute the Services to, nor use the Services in furtherance of its business with, any person subject to Sanctions or located, organized, or resident in an Embargoed Country, without the prior written consent of SPGCI."
- **Services Attachment §5**: an Authorized User is an employee or contractor accessing through the subscriber's own systems, with one user ID per person and no forwarding.

**Other S&P terms on scraping and robots** [snippet]:

- The trial terms prohibit "web-scraping… robotic process automation, robots, spiders" `[SPG-TRIAL]`.
- The Discovery access terms bar users to "Scrape or bulk extract data" `[SPG-DISC]`.
- The website terms ban "page-scraping technology, robots, spiders" `[SPG-WEB]`.

**What this means for this platform:**

1. **Sanctions (§13.B).** A VPS located in Iran, with Iran-resident users, conflicts with §13.B unless SPGCI consents in writing. The issue has to be raised with S&P openly. This is a go/no-go item, not a technicality.
2. **IT systems.** "Solely within Subscriber's own information technology systems": confirm that a rented VPS counts as the subscriber's own system.
3. **App users.** Every person who sees Platts numbers in the mobile app must be an Authorized User.
4. **Derived values.** Computed spreads and conversions need the Derived Data addendum.
5. **Purge.** The design needs a purge path, covering device caches, for when the licence ends.

### 1.2 Fastmarkets (Metal Bulletin, AMM, Industrial Minerals brands)

**Delivery channels** [verified]

- **Physical Prices API v2**: `https://api.fastmarkets.com/physical/v2` `[FM-API]`.
  - Authentication: a Bearer JWT from the Fastmarkets Authentication API, using a Service Name and Service Key (scope `fastmarkets.physicalprices.api`).
  - Endpoints: `Prices`, `Prices/History`, `Prices/{MonthlyAverage|WeeklyAverage|YearlyAverage}`, `Instruments` and `References`.
  - Parameters: `symbols`, `dates`, `fromDate`, `toDate`, `calendarType`, `carryForward`, `revisionHistory` (include/exclude; the default is exclude) and `fields`.
  - Price fields: `symbol`, `date`, `assessmentDate`, `revision`, `low`, `mid`, `high`, `revisionDate`, `revisionType`, `previousRevisions` and `pricingRationale`.
  - Unit and currency come from `Instruments`: `unitOfMeasureId`, `currencyId`, `frequency`, `incotermId` and `locationId`.
- **API limits and key policy** `[FM-APITECH]`:
  - Authentication: 5 requests per 10 minutes, so cache the token.
  - Per request: at most 100 symbols, 10 dates, and a 2-year range.
  - Service keys "should not be shared" across teams.
- **Excel Add-In** `[FM-XL]`:
  - Functions: `GetPriceHistory` (FillSetting `ValueOnly` / `CarryForward` / `Null`), `GetPrice`, `GetLatestPrice`, `GetInstruments` and `GetPriceHistoryNonPreliminary`.
  - Fields: Low/Mid/High, Currency, UnitOfMeasure, AssessmentDate, Correction (TRUE/FALSE), PreliminaryPrice and PricingRationale.
- **Dashboard export**: .csv, .xlsx, values-only, linked formulas, PDF and PNG. Exports are for "use in spreadsheets, reports and presentations" in line with the data licence `[FM-EXP]`.
- **Market Data API**: exchange prices, a separate product `[FM-MDAPI]`.
- **Public price list**: a downloadable XLSX of all symbols (Symbol, description, UOM, frequency, status, launch date, commodity, location, incoterm, currency, package, Bloomberg ticker) `[FM-PL]` [verified]. The metals file `Fastmarkets_metals_price_packages_261001.xlsx` has 1,677 physical-price rows; SHA-256 `a24ee17ee95af0fb1e4997291cb145b7b0bfe5c31955aff9e55e0263c57c8401`.

**Licence terms.** Source: Fastmarkets standard terms 2024 `[FM-TC]` [verified].

- **1(e) Derived Data**: Derived Data is owned by Fastmarkets.
- **3(a) Internal use**: internal business purposes, Authorized Users only. "Each Authorized User may download and print or save electronically a single copy".
- **3(b) Redistribution**: "At no point may Fastmarkets Information… or Derived Data be redistributed to any party". Internal extracts are allowed only on a non-continuous, insubstantial basis.
- **3(c) Derivative works and AI**: no derivative works. Use in AI systems, as input or as training data, needs consent. Attribution is required.
- **3(e)**: no sharing of IDs and no simultaneous access.
- **3(f) Credit line**: "Includes content supplied by Fastmarkets; Copyright © Fastmarkets, [year]".
- **5(e)**: keep usage records for 3 years.
- **7(c) Termination**: delete all copies, backups included, and sign a declaration.
- **14(j)**: English law.
- I found **no explicit sanctions clause** in these standard terms. Order forms may add one [not verified]. UK and EU sanctions law applies regardless.

**Data-licensing page** `[FM-LIC]` [verified]:

- Licence types are Distribution, Trading, Transactions and Derived data.
- Distribution is described as "Extracting and redistribution of our price data to colleagues directly or via your company system". **A central DB feeding a team app is exactly this case.**

**Website terms** `[FM-WEB]` [verified]:

- 4(f) prohibits "data‑mining, robots or similar data‑gathering or extraction methods" "(including scraping or harvesting)".
- 4(j) prohibits AI training.
- Signed specific terms prevail over the website terms.

### 1.3 Metal Expert

- I could not read the site: it returns an access-restriction notice to automated clients (https://www.metalexpert.com/). Its terms page (https://www.metalexpert.com/en/pages/terms_conditionsen.html) could not be read either.
- Secondary sources say it publishes a weekly Iranian export billet FOB assessment (https://kjtehrani.com/en/3206-2/, https://kjtehrani.com/en/3217-2/) [snippet, secondary].
- **Codes, export formats, API, user limits and redistribution terms: [not verified].**
- **Route**: manual entry with evidence (PDF report saved, file hash), until the account manager confirms in writing:
  1. whether an Excel/CSV export or API exists;
  2. whether storing numbers in an internal database and showing them in an internal app is allowed, and for how many users;
  3. how corrections are published.

### 1.4 Argus [snippet; pages are JS-only]

- **Delivery**: Argus Direct for Spreadsheets (Excel add-in; release notes list version 7.0.0.93, 23 Sep 2026) `[ARG-XL]`; API; FTP; and Snowflake `[ARG-DS]`.
- **FTP data documentation** lists these files `[ARG-DOC]`:
  - `latestDoc.csv`, `latestCodes.csv`, `latestTimestamp.csv`, `latestUnits.csv`, `latestCategory.csv`;
  - `latestQuotes.csv`, keyed by Code, Timestamp, PriceType and ContinuousForward;
  - `latestModules.csv`, `latestFFF.csv` / `previousFFF.csv`.
  - Use MDTM (file modification time) to pick up corrections. Times are in UTC.
- **Web terms**: Argus does not allow multiple users to share one name and password, and prohibits efforts to "circumvent access or security controls" `[ARG-TOU]`.
- **Relevance**: the LME "Steel HRC FOB China (Argus)" contract and the CME China portside fines contract settle on Argus `[LME-FER]` `[CME-ARGUS]`. Argus steel codes: **code not public** (not verified).

### 1.5 Mysteel [snippet]

- DataBuffet Excel add-in (subscribers only; listed in the Office add-in store) and a Data Feed API over HTTP `[MYS-DP]` `[MYS-XL]`.
- Terms and pricing: [not verified].
- Strong on Chinese domestic and port prices, and a source for China customs figures `[MYS-GACC]`.

### 1.6 SteelOrbis [verified]

- The terms forbid copying and reproduction and prohibit "Obtaining excessive information from Website". Visitors may use information "for professional and non-commercial purposes" `[SO-TOU]`.
- No export or API documented. Route: manual entry, only if the subscription permits it.

### 1.7 Kallanish [verified]

- The Price Analyser exports price series to Excel `[KAL-PA]`. No API found [not verified].

### 1.8 BigMint (formerly SteelMint) [snippet]

- The brochure lists historical data by "Excel download | API plugin" `[BM-BRO]`.
- Claims 20+ years of history and an IOSCO-audited methodology `[BM-METH]`.
- Codes: **code not public**.

---

## 2. Official assessment codes found on public pages

### 2.1 Fastmarkets: from the public price list (`[FM-PL]`, Oct-2026 file, all "Active" unless noted) [verified]

Specs are from the ferrous methodology `[FM-FERR]` and the iron ore indices methodology `[FM-IO]` [verified].

**Iron ore, concentrate, pellet and DRI/HBI**

| Symbol | Description (price list) | UOM / freq | Notes |
|---|---|---|---|
| MB-IRO-0008 | Iron ore 62% Fe fines, cfr Qingdao, $/dmt | dmt / Daily, from 2008-05-23 | MBIOI-62. Spec: Fe 62 (60–63.5), SiO2 4, Al2O3 2.3, P 0.10, S 0.02, moisture 8; min 30kt; 6:30pm SGT `[FM-IO]` |
| MB-IRO-0191 | Iron ore 61% Fe fines, cfr Qingdao, $/dmt | dmt / Daily, from 2025-06-02 | MBIOI-61: Fe 61, Si 4.3, Al 2.5, P 0.095 `[FM-IO]` |
| MB-IRO-0009 | 65% Fe Brazil-origin fines | dmt / Daily | MBIOI-65-BZ |
| MB-IRO-0015 | 58% Fe fines | dmt / Daily | MBIOI-58 |
| MB-IRO-0144 | 62% Fe low-alumina fines | dmt / Daily | |
| MB-IRO-0010 | 62.5% Australia lump premium | US¢/dmtu / Daily | |
| MB-IRO-0018…0021, 0024 | Value-in-use (VIU) differentials for Fe, SiO2, Al2O3, P | $/dmt per unit | Grade adjustment |
| MB-IRO-0013 | Iron ore 65% Fe concentrate, cfr Qingdao, $/dmt | dmt / Daily, from 2012-09-28 | MBIOI-CO |
| MB-IRO-0189 | 65% Fe concentrate premium, cfr Qingdao | dmt / Daily, from 2023-04-03 | MBIOI-COP |
| MB-IRO-0012 | Iron ore 65% Fe blast furnace pellet, cfr Qingdao, $/dmt | dmt / Weekly, from 2012-04-06 | MBIOI-PT; Friday 6:30pm SGT `[FM-IO]` |
| MB-IRO-0177 | Pellet premium over 65% Fe fines, cfr China | dmt / Weekly | MBIOI-PP |
| MB-IRO-0186 | DR-grade pellet premium indicator, $/tonne | t / Weekly, from 2022-11-30 | Wednesday 4pm UK `[FM-IO]` |
| MB-IRO-0077 | DR-grade pellet premium, quarterly contract | t / Quarterly | Fe 67.5, Si 1.5, Al 0.5; quoted over MB-IRO-0009 `[FM-IO]` |
| MB-IRO-0023 | DRI domestic, exw India, rupees/tonne | t / Weekly | INR |
| MB-FE-0005 | Hot-briquetted iron, cfr Asia, $/tonne | t / Every second week, from 2023-06-01 | 88–94% Fe, 10–30kt `[FM-FERR]` |
| MB-FE-0004 / MB-FE-0003 | HBI cfr Italy / fob New Orleans | t | |
| MB-IRO-0002 / MB-IRO-0178 | Pig iron fob Black Sea / cfr China | t | |
| MB-COA-0003 | Premium hard coking coal, fob eastern Australian ports | **wmt** / Daily | MB-COA-0005 is the cfr Jingtang equivalent |

**Billet and slab**

| Symbol | Description | UOM / freq | Notes |
|---|---|---|---|
| MB-STE-0782 | Steel billet export, fob ports Iran, $/tonne | t / Weekly, from 2018-01-10 | Wed 2–3pm London; 3sp 130–150mm, 1,000–3,000t, up to 6 weeks `[FM-FERR]`. A May-2024 proposal sought 10kt min and 4–8 weeks `[FM-IRAN]`; **outcome not verified**, since the Nov-2026 methodology still shows the old spec. |
| MB-STE-0781 | Steel slab export, fob ports Iran, $/tonne | t / Weekly, from 2018-01-10 | The methodology lists it under the code MB-STS-0019 (**code discrepancy, confirm with Fastmarkets**) |
| MB-STE-0558 | Steel billet index export, fob Black Sea, CIS | t / Twice weekly (price list) | The methodology says "Daily, 4pm London": **frequency discrepancy** |
| MB-STE-0116 | Steel billet import, cfr main port Turkey | t / Weekly | 120–150mm, 10–30kt |
| MB-STE-0122 | Steel billet import, cpt Jebel Ali, UAE | t / Weekly | |
| MB-STE-0940 | Steel billet import, cfr Saudi Arabia | t / Monthly, from 2025-09-29 | |
| MB-STE-0141 / MB-STE-0913 | Billet import cfr Manila / cfr Indonesia | t / Twice weekly | |
| MB-STE-0440 | Billet export fob main port India | t / Weekly | |
| MB-STE-0157 | Billet domestic exw Tangshan, yuan/tonne | t / Daily, CNY | VAT-inclusive domestic basis [not verified per symbol] |
| MB-STE-0016 / MB-STE-0140 / MB-STE-0566 / MB-STE-0938 | Slab fob Black Sea / cfr SE Asia / fob Brazil / cfr Turkey | t | |

**Long products, flats, pipe and scrap**

| Symbol | Description | UOM / freq |
|---|---|---|
| MB-STE-0119 | Rebar export, fob main port Turkey | t / Weekly (12–32mm, 5–40kt) |
| MB-STE-0127 / MB-STE-0126 | Rebar import cpt Jebel Ali ($) / domestic exw UAE (AED) | t / Weekly |
| MB-STE-0909 | Rebar domestic delivered Saudi Arabia (SAR) | t / Weekly |
| MB-STE-0784 | Rebar domestic exw Turkey (TRY, incl. VAT per the methodology) | t |
| MB-STE-0147 / MB-STE-0152 | Rebar fob China index / domestic Eastern China (CNY, daily) | t |
| MB-STE-0017 / MB-STE-0120 / MB-STE-0148 | Wire rod fob Black Sea / fob Turkey / fob China | t / Weekly |
| MB-STE-0920 | Sections (light & medium) import cfr Jebel Ali | t / Monthly |
| MB-STE-0144 | HRC index export, fob main port China | t / Daily |
| MB-STE-0014 / MB-STE-0125 | HRC fob Black Sea / import cfr Jebel Ali | t / Weekly |
| MB-STE-0012 / MB-STE-0124 / MB-STE-0145 | CRC fob Black Sea / cfr Jebel Ali / China | t |
| MB-STE-0009 / MB-STE-0123 / MB-STE-0780 | HDG fob China / cfr Jebel Ali / fob Turkey | t |
| MB-STE-0818…0822, 0794…0798 | Middle East linepipe and OCTG | t / Monthly |
| MB-STE-0416 / MB-STE-0417 | Scrap HMS 1&2 80:20 North Europe / US origin, cfr Turkey | t / Daily |
| MB-STE-0894 | Scrap cfr Turkey, month-to-date deal-weighted average | t |
| MB-STE-0910 | Scrap HMS 1&2 80:20 index, domestic delivered UAE (AED) | t / Weekly |
| MB-STE-0413 / MB-STE-0464 / MB-STE-0783 | Scrap cfr Nhava Sheva / Taiwan / Vietnam | t |

**Methodology notes relevant to import** `[FM-IO]` `[FM-FERR]`:

- Corrections are republished with a pricing notice. Retrospective changes are made only for errors, not for late data.
- Iron ore indices are not published on Singapore public holidays.
- Weekly pellet and concentrate indices move earlier when Friday is a holiday.
- Most steel assessments are low/high ranges, and the mid is derived.

### 2.2 Platts: codes seen on public spglobal.com notices [snippet; pages return 403 to fetch]

| Symbol | Assessment | Evidence / status |
|---|---|---|
| IODBZ00 | IODEX iron ore fines CFR China. **62% Fe until 2026-01-01; 61% Fe from 2026-01-02** (Si 4.5, Al 2.5, P 0.1). Symbol unchanged and description renamed | `[SPG-IO61]` `[SPG-IO61P]` `[SPG-SYM-IO]` |
| FIOTB00 | 61/62% Fe transitional basis spread (published to support the migration, through end-2027) | `[SPG-FIOTB]` |
| IOMGD00 | Fe grade differential per 1% Fe (60–63.5% range) | `[SPG-IO61]` [snippet] |
| IOPRM00 | 65% Fe fines CFR China | `[SPG-IOSPEC]` (older snippet; **current status not verified**) |
| IOALC00 / IOALB00 | 58% / 65% differentials to IODEX | `[SPG-IOSPEC]` (2017-era snippet; **not verified as current**) |
| IOCLP00 / IOCLS00 | Lump premium ($/dmtu) / lump outright | `[SPG-LUMP]` `[SPG-LUMPO]` |
| IOBFC04 / IOCQS04 | 65% / 63% Fe BF pellet premium CFR China | `[SPG-PEL]` |
| IOBFP00 | Atlantic BF pellet contract premium (reshaped 2025–26) | `[SPG-ATL]`, details not verified |
| IODBP00 / IODRP00 | DR pellet premium (65% basis / older 62% basis), monthly, $/dmt | `[SPG-DRP]` |
| STBLB00 (SBB code SB01233) | Billet FOB Black Sea, daily. 150x150, 12m, 5–20kt. Netback from CFR Turkey (–$35/mt freight) when there is no FOB data | `[SPG-BLB]` `[SPG-BLB2]` |
| SB01040 | Billet CFR Turkey import (150x150, 4–16 weeks, 5kt min, 3SP) | `[SPG-BLB]` |
| SB01035 (monthly avg SBMBC03) | Billet CFR Southeast Asia, daily. Dimension changed to 150x150 on 2026-05-04 (**break in series**) | `[SPG-SEA]` |
| CBLCB00 / CBLCB03 | Billet FOB China (3SP, 5kt, 150x150, FOB Jingtang), daily from 2025-02-03. CBLCA00 discontinued | `[SPG-CNB]` |
| STCBM00 | Rebar FOB Turkey (settles LME SRD) | `[SPG-RBT]` `[LME-FER]` |
| STCBZ02 / STCBZ23 | Rebar FOB China (renamed Apr-2026) | `[SPG-RBC]` |
| STHRZ02 / STHRB00 | HRC FOB China / HRC FOB Black Sea | `[SPG-2013]` (2013 notice; **current symbols not verified**) |
| TS01041 / SB01142 | HRC CFR Southeast Asia (SAE1006 / SS400) | `[SPG-CLOSE]` [snippet] |
| SB01235 / SBOAM03 | Slab CFR Southeast Asia (weekly) / monthly average | `[SPG-SLAB]` `[SPG-SLABAVG]` |
| TS01011 | HMS 1/2 80:20 CFR Turkey ($/mt; ISRI 200–206; 4:30pm London) | `[SPG-HMS]` `[SPG-HMS-KO]` |
| FEBSD00 (+03/04) | Shortsea HMS CFR Turkey (renamed 2025). FETKD00 discontinued | `[SPG-SHORT]` |
| PLVHA00 | Premium low-vol HCC FOB Australia | `[SPG-PLV]` |
| SB01146 (HRC CFR Persian Gulf), SB01155 (HRC FOB Turkey), TS01021, TS01034 | Seen only in old or third-party snippets | **Not verified; do not use without confirmation** |

**No Platts HBI/DRI symbol** was found on public pages: **code not public**. Platts correction notices appear at `https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/corrections/YYYYMMDD` (e.g. `[SPG-CORR]`).

### 2.3 Exchange contract codes

| Exchange | Contract | Code | Settles on | Evidence |
|---|---|---|---|---|
| CME/COMEX | Iron Ore 62% Fe CFR China (TSI) | TIO | Platts IODEX; contract terms amended for 2026-01-02 | `[CME-TIO]` `[CME-SER]` [snippet] |
| CME/COMEX | US Midwest HRC (CRU) / HRC (Platts) | HR / HRP (per CME codes sheet; not re-checked) | CRU / Platts | `[CME-CODES]` [snippet] |
| CME/COMEX | Busheling ferrous scrap (AMM) / Chicago No1 Busheling (Fastmarkets) | BUS / BCH | AMM / Fastmarkets | `[CME-CODES]` `[CME-BCH]` |
| LME | Steel Scrap CFR Turkey (Platts) | SC (**inferred** from SCF2026 tickers) | Platts HMS 80:20 CFR Turkey (TS01011, inferred) | `[LME-FER]` [snippet] |
| LME | Steel Rebar FOB Turkey (Platts) | SRD | Platts STCBM00 | `[LME-FER]` [snippet] |
| LME | Steel HRC FOB China (Argus) | code not verified | Argus | `[LME-FER]` [snippet] |
| SGX | SGX TSI Iron Ore CFR China | FEF | Platts (61/62% basis after 2026 not verified) | `[SGX-RB]` [snippet] |
| SHFE | Rebar / HRC futures | rb / hc | Exchange settlement | `[SHFE-DD]` |
| DCE | Iron ore futures | i | Exchange settlement | **Not verified** (site 503). Available via ICE `[ICE-DCE]` |

### 2.4 Code not public

- Metal Expert (all series).
- Argus steel and iron ore series.
- Mysteel, SteelOrbis, Kallanish and BigMint series.
- Platts HBI/DRI.

---

## 3. Free, official and exchange sources

| Source | URL | Format / API | Frequency, history | Licence | Stable file/API? | Automated download for internal use? |
|---|---|---|---|---|---|---|
| **World Bank Pink Sheet (CMO)** | `[WB-PS]`; file `[WB-XLSX]` | XLSX ("Monthly Prices" sheet). Iron ore column header "Iron ore, cfr spot ($/dmtu)", but the notes say spot is US$/dry metric ton and pre-2008 contract prices are in US¢/dmtu | Monthly, **1960M01 → 2026M11** (2026M11 = 90.6). Updated Dec 02, 2026; next update Jan 5, 2027 [verified, downloaded] | CC BY 4.0, linked from the data page `[WB-LIC]`. Dataset-level licence record `[WB-CAT]` not read [not verified] | Yes (fixed URL per year folder) | **Yes**, with attribution. Spec: 62% Fe fines CFR China from Dec-2008 (63.5% 2006–Nov 2008; Vale contract before that). It cites Bloomberg among its sources, so it is a monthly sanity check, not a daily benchmark. |
| **IMF Primary Commodity Prices (PCPS)** | `[IMF-CP]`, `[IMF-FAQ]`, Excel `[IMF-XLS]`, API `[IMF-DATA]` | Excel; SDMX API via data.imf.org | Monthly, from 1980; updated in the first full week of the month | Free reuse with attribution. Commercial reuse needs a request to the IMF `[IMF-TERMS]` [snippet] | Yes | Yes for internal use with attribution. Confirm whether the use is commercial. |
| **FRED** (IMF and Fed mirrors) | PIORECRUSDM `[FRED-IO]`; DEXCHUS `[FRED-CNY]`; WPU1012 scrap PPI `[FRED-PPI]` | CSV / JSON API (free key) | Monthly (iron ore), daily (FX), monthly (PPI) | DEXCHUS: "Public Domain: Citation Requested" `[FRED-CNY]`. PIORECRUSDM: IMF terms apply | Yes | Yes. Nov-2026 iron ore = 93.42 $/mt; DEXCHUS 2026-12-11 = 6.6808 [verified] |
| **ECB euro reference rates** | `[ECB-CNY]`, `[ECB-TRY]` | XML/CSV daily | Daily, ~16:00 CET | ECB reuse policy [not verified in detail] | Yes | Yes. Gives CNY and TRY crosses via EUR. |
| **NBS China ten-day means-of-production prices** | `[NBS]` | HTML press release (table) | Ten-day (dekad), CNY/t. Rebar Φ20 HRB400E, wire rod, plate, hot-rolled sheet, pipe, angle | Government publication [licence not verified] | Stable URL pattern, but no machine API | Manual or semi-manual entry. Prefer a copy-paste import with the source URL attached over parsing HTML. |
| **SHFE** (rebar rb, HRC hc) | `[SHFE-DD]`, `[SHFE-SET]`, `[SHFE-MD]` | Website daily and historical data pages; settlement download | Daily | "According to the market policy of SHFE, the delay market license fee is temporarily exempted" (fee listed at USD 10,000/yr) `[SHFE-MD]`. No explicit programmatic-download terms found | Download pages exist | **Unclear.** Ask SHFE or use a licensed vendor. Manual entry of the daily settlement is the safe route. |
| **DCE** (iron ore i) | `[DCE]` (503), vendors `[ICE-DCE]` | Not verified | Daily | Not verified | Not verified | Via a licensed vendor only, or manual entry. |
| **SGX** (FEF) | Rulebook `[SGX-RB]`; ICE `[ICE-SGX]` | Website shows ~60 days of history the next day after 2pm SGT `[NZX-MD]` [snippet] | Daily | SGX market data licensing [not verified] | Not verified | Licensed vendor or manual entry. HKEX also posts a daily TSI iron ore futures report `[HKEX-IO]`. |
| **CME** (TIO, HRC, BUS/BCH) | `[CME-TIO]`, `[CME-ILA]`, `[CME-ADV]` | DataMine (paid); settlements web page (display) | Daily | The CME Data Terms restrict bulk copying and harvesting, and point firms to Data Sales `[CME-ADV]`. EOD settlement use needs an Information License Agreement `[CME-ILA]` | Paid only | **No** for website harvesting. Yes with an ILA or DataMine. |
| **LME** (SC, SRD, HRC) | `[LME-POL]`, `[LME-DS]` | Licensed data services | Daily | The July-2026 market data policy treats internal use as licensable. Website display is next-day delayed `[LME-POL]` [snippet] | Paid only | **No** without a licence. These contracts also embed Platts/Argus IP. |
| **worldsteel** | `[WS-DATA]`, `[WS-SUB]` | Monthly press release (free); Steel Data Viewer; Excel file by paid subscription | Monthly crude steel output (71 countries) | Attribution "Source: World Steel Association" `[WS-ABOUT]` | Press release URL changes monthly | Manual entry from the press release, or buy the subscription file. |
| **China customs (GACC)** iron ore imports | `[GACC]` (503) | Not verified | Monthly | Not verified | Not verified | Manual entry. Secondary reports: Nov-2026 imports ~109.8 Mt `[SO-GACC]` `[MYS-GACC]` (secondary). |
| **Baltic Exchange** (C3 Tubarão–Qingdao, C5 W Australia–Qingdao) | `[BAL-POL]`, `[BAL-ROUTES]` | Licensed | Daily | Full, Restricted and Settlement licences. "All Baltic Data is copyright of the Baltic Exchange" `[BAL-POL]` [snippet]. C3 route status had conflicting snippets `[BAL-C44]` | Paid only | No without a licence. |
| **UN Comtrade** | `[COMTRADE]` | API with a free key (~500 calls/day per secondary docs) | Monthly/annual trade | Terms not verified | Yes | Probably yes for internal analysis [not verified]. Useful for HS 7207 (semis) and 2601 (ore) flows. |

---

## 4. Prioritized variables (24)

Units: as published, before normalization. "Basis" is the delivery term and location. P1 = the top-10 core set.

| # | Code (snake_case) | Chain product | Preferred assessment(s) | Free / fallback | Unit | Basis | Freq |
|---|---|---|---|---|---|---|---|
| 1 (P1) | `iron_ore_fines_cfr_china_benchmark` | Iron ore fines (price anchor for ore and concentrate) | Platts **IODBZ00** (61% from 2026-01-02); Fastmarkets **MB-IRO-0191** (61%) and **MB-IRO-0008** (62%, continuity) | WB Pink Sheet iron ore (monthly, 62%); IMF/FRED PIORECRUSDM; CME TIO / SGX FEF settlement (licensed) | USD/dmt | CFR Qingdao / China | Daily |
| 2 (P1) | `iron_ore_conc_65_cfr_china` | Concentrate | FM **MB-IRO-0013** (outright) + **MB-IRO-0189** (premium); Platts IOPRM00 (status to confirm) | None free | USD/dmt | CFR Qingdao | Daily |
| 3 (P1) | `pellet_bf_65_cfr_china` | Pellet (BF grade, export parity) | FM **MB-IRO-0012** + **MB-IRO-0177** (premium); Platts **IOBFC04** (premium) | None | USD/dmt | CFR Qingdao | Weekly (Fri) |
| 4 (P1) | `pellet_dr_premium` | DR-grade pellet (DRI feed) | FM **MB-IRO-0186** (weekly indicator), **MB-IRO-0077** (quarterly contract); Platts **IODBP00** (monthly) | None | USD/t (FM) / USD/dmt (Platts) | Premium over 65% fines | Weekly / Monthly / Quarterly |
| 5 (P1) | `scrap_hms8020_cfr_turkey` | Scrap (EAF cost driver, billet margin) | Platts **TS01011**; FM **MB-STE-0416** / **MB-STE-0417** | LME SC settlement (licensed); FRED WPU1012 (US PPI index, different basis) | USD/t | CFR Turkey | Daily |
| 6 (P1) | `billet_fob_iran` | Billet (direct export benchmark) | FM **MB-STE-0782**; Metal Expert weekly (code not public) | Manual entry from a broker or IME export deals | USD/t | FOB Iranian ports | Weekly (Wed) |
| 7 (P1) | `billet_fob_black_sea` | Billet (main competitor) | Platts **STBLB00**; FM **MB-STE-0558** | None | USD/t | FOB Black Sea | Daily / twice weekly |
| 8 (P1) | `billet_import_gcc` | Billet (regional destination) | FM **MB-STE-0122** (cpt Jebel Ali), **MB-STE-0940** (cfr Saudi) | None | USD/t | CPT Jebel Ali / CFR Saudi | Weekly / Monthly |
| 9 (P1) | `billet_cfr_se_asia` | Billet (Asian destination) | Platts **SB01035**; FM **MB-STE-0141** (Manila), **MB-STE-0913** (Indonesia) | None | USD/t | CFR SE Asia | Daily / twice weekly |
| 10 (P1) | `rebar_fob_turkey` | Rebar (export competitor) | Platts **STCBM00**; FM **MB-STE-0119** | LME SRD (licensed) | USD/t | FOB Turkey | Daily / Weekly |
| 11 | `hrc_fob_china` | HRC (flat-product world anchor) | FM **MB-STE-0144**; Argus (LME HRC); Platts (symbol to confirm) | SHFE hc settlement (manual) | USD/t | FOB China | Daily |
| 12 | `hbi_cfr_asia` | DRI/HBI | FM **MB-FE-0005** (+ MB-FE-0004 Italy) | FM MB-IRO-0023 India DRI (INR) as proxy | USD/t | CFR SE Asia | Every 2nd week |
| 13 | `slab_fob_iran` | Slab | FM **MB-STE-0781** (code discrepancy with MB-STS-0019 to resolve) | Manual | USD/t | FOB Iran | Weekly |
| 14 | `slab_export_benchmarks` | Slab | FM **MB-STE-0016** (fob Black Sea), **MB-STE-0140** (cfr SE Asia); Platts **SB01235** | None | USD/t | FOB/CFR | Weekly |
| 15 | `billet_cfr_turkey` | Billet | Platts **SB01040**; FM **MB-STE-0116** | None | USD/t | CFR Turkey | Weekly |
| 16 | `billet_fob_china` | Billet | Platts **CBLCB00**; FM MB-STE-0157 (Tangshan domestic, CNY) | SHFE rb as directional proxy | USD/t (CNY/t domestic) | FOB Jingtang / exw Tangshan | Daily |
| 17 | `rebar_uae_saudi` | Rebar (regional) | FM **MB-STE-0127** (cpt Jebel Ali), **MB-STE-0126** (UAE AED), **MB-STE-0909** (Saudi SAR) | None | USD/t, AED/t, SAR/t | CPT / exw / delivered | Weekly |
| 18 | `flat_import_uae` | HRC / CRC / galvanized | FM **MB-STE-0125** HRC, **MB-STE-0124** CRC, **MB-STE-0123** HDG (cfr Jebel Ali) | None | USD/t | CFR Jebel Ali | Weekly |
| 19 | `long_other_benchmarks` | Wire rod / sections / pipe | FM **MB-STE-0017**, **MB-STE-0120** (wire rod), **MB-STE-0920** (sections, monthly), **MB-STE-0818…0822** (ME linepipe, monthly) | NBS China ten-day (wire rod, angle, pipe; CNY) | USD/t | Various | Weekly / Monthly |
| 20 | `scrap_uae_domestic` | Scrap (regional) | FM **MB-STE-0910** | None | AED/t | Delivered UAE | Weekly |
| 21 | `iron_ore_grade_adjusters` | Ore/concentrate grade normalization | Platts **IOMGD00**, **FIOTB00**; FM VIU **MB-IRO-0018…0021/0024** | None | USD/dmt per 1% Fe etc. | CFR China | Daily |
| 22 | `china_futures_settlements` | Market direction (ore, rebar, HRC) | DCE i, SHFE rb, SHFE hc, via licensed vendor | Manual daily settlement | CNY/t | Exchange | Daily |
| 23 | `coking_coal_phcc_fob_aus` | BF cost driver (context; less relevant to the DRI-EAF route) | Platts **PLVHA00**; FM **MB-COA-0003** | None | USD/**wmt** | FOB Australia | Daily |
| 24 | `fx_and_macro` | Conversion and context | Fed H.10 via FRED **DEXCHUS** (USD/CNY), ECB (EUR/TRY, EUR/CNY), USD/AED peg (configured constant) | worldsteel monthly crude steel; GACC iron ore imports; Baltic C3/C5 (licensed) | Rate / Mt | n/a | Daily / Monthly |

---

## 5. Import design hints

**1. Two-layer storage: raw, then normalized.**

- **Raw layer (immutable)**:
  - Store every uploaded or downloaded file unchanged: XLSX/CSV export, API JSON page, or a PDF/screenshot as manual-entry evidence.
  - Record its SHA-256, byte size, source (provider, product, endpoint or URL, request parameters), retrieval time (UTC), user, licence_id and parser version.
  - Reject an exact re-upload by hash (idempotent).
- **Observation layer**:
  - Natural key `(provider, symbol, bate, assess_date, calc_type, revision_seq)`. `calc_type` is `assessment | monthly_avg | weekly_avg`.
  - Each row carries `value`, `currency`, `uom`, `basis`, `spec_version_id`, `source_file_sha256` + `sheet/row` (or `api_request_id` + `modDate`/`revisionDate`), `import_batch_id` and `licence_id`.
  - An `import_batch` record holds counts of inserted, unchanged, revised and rejected rows, and is reviewable.

**2. Bates and ranges.**

- Store every bate as its own row: Platts `c`/`h`/`l`; Fastmarkets `low`/`mid`/`high`.
- The canonical display value is `c` for Platts and `mid` for Fastmarkets. Never average across providers into one "price". Each provider's series stays separate, and any blend is an explicit derived series.
- Platts Asian steel and scrap have been close-only since 2022 `[SPG-CLOSE]`.

**3. Revisions and corrections (bitemporal).**

- Never overwrite. A changed value for the same natural key becomes a new revision row with `valid_from` (assess_date) and `recorded_at` (import time), and the previous row is kept.
- Platts: poll `correction/modified-date` with a `modDate >= last_run` filter and keep `isCorrected` `[SPG-SDK]`.
- Fastmarkets: call `Prices/History` with `revisionHistory=include` and keep `revision`, `revisionType` and `previousRevisions` `[FM-API]`. In Excel exports, keep the `Correction` and `PreliminaryPrice` fields `[FM-XL]`.
- Flag any revision older than N days for analyst review. Show "corrected" badges in the app.

**4. Spec versions and breaks in series.**

- Keep a `spec_version` table per symbol: effective_from, Fe/Si/Al/P/moisture, size, lot, laycan, timing, and a source-notice URL.
- Known breaks:
  - IODBZ00: 62%→61% on 2026-01-02 `[SPG-IO61]`.
  - SB01035: dimension change on 2026-05-04 `[SPG-SEA]`.
  - Fastmarkets fot Qingdao: 62%→61% rename `[FM-PL]`.
  - CBLCA00→CBLCB00 China billet reshape `[SPG-CNB]`.
- Charts must show a break marker. Spreads across a break must use the transitional spread (FIOTB00) or a VIU adjustment, never raw values.

**5. Unit normalization.** Keep the original value and unit. Store normalized values as derived columns, with the conversion recorded.

- Moisture: a wet tonne contains (1 − m) dry tonnes, so `qty_dmt = qty_wmt × (1 − m)` and `price_per_wmt = price_per_dmt × (1 − m)`. Use the assessment's spec moisture (e.g. 8% for the 62% index `[FM-IO]`), not a guess. Coking coal is per wmt `[FM-PL]`.
- Per-dmtu to per-dmt: `USD/dmt = (US¢/dmtu × Fe%) / 100`. Example: 20 ¢/dmtu at 62.5% Fe = USD 12.50/dmt. Applies to lump premiums such as MB-IRO-0010 and IOCLP00.
- Fe grade adjustment: `price_at_grade = index + (grade − index_Fe) × per_1%_differential` (IOMGD00 or VIU), recorded as a derived series.
- Mass conversions: long ton = 1.016047 t; short ton = 0.90718474 t; USD/cwt × 22.0462 = USD/t.
- FX: store the FX series used (source, rate and date) per converted value. Use the rate for the assessment date, not the import date.
- VAT: mark domestic CNY, TRY, AED and SAR series with a `vat_included` flag where the methodology says so (e.g. Turkey domestic rebar in TRY includes VAT `[FM-FERR]`). Verify each symbol.

**6. Frequency, calendars and holidays.**

- Store native frequency only. Never forward-fill in storage. Import Excel with `FillSetting=ValueOnly` `[FM-XL]` and the API with `carryForward` off.
- Provider monthly and weekly averages are separate symbols (e.g. SBMBC03, SBOAM03) or `Prices/MonthlyAverage`. Store them as `calc_type`, not recomputed.
- Keep a holiday calendar per provider and region (Fastmarkets iron ore: no publication on Singapore holidays `[FM-IO]`). A missing value on a holiday is "no publication", not "missing data". Alert only when a scheduled publication day is missing.
- Weekly series carry their publication weekday (e.g. MB-STE-0782 on Wednesday, MB-IRO-0012 on Friday) and timezone. Store `assess_date` in the provider's own date convention, plus a UTC publication timestamp.

**7. Manual entry (Metal Expert, NBS, exchange settlements, worldsteel).**

- Manual entries go through the same import pipeline as a one-row "batch".
- Mandatory evidence: an uploaded PDF or screenshot, or a source URL plus a saved copy, with its hash.
- Record who entered and who approved (four-eyes for P1 series).
- Suggested CSV template for bulk manual import: `provider,symbol,bate,assess_date,value,currency,uom,basis,calc_type,evidence_sha256,evidence_ref,entered_by,note`.

**8. Licence-aware access control and purge.**

- A `licence` table records provider, contract ID, named users, permitted use (display/derived/distribution), storage location approval, start and end dates.
- Every series links to a licence. The API checks that the requesting app user is on the licence before returning provider data.
- Free sources carry their attribution string (e.g. "Includes content supplied by Fastmarkets; Copyright © Fastmarkets, 2026" `[FM-TC]`; "Source: World Steel Association" `[WS-ABOUT]`).
- Purge-by-licence: delete raw files, observations, derived series and backups when a licence ends `[FM-TC]` 7(c) `[SPG-MSA]` 4.C. The mobile app must not persist provider prices beyond a short cache TTL, must have no export or share button for licensed series, and must clear its cache on logout or licence revocation.
- This matches the stated principle that the user's trades stay on the device: licensed market data should flow server → app for display only, and app-side trade records should not embed copies of licensed price history.

**9. API pull hygiene (licensed APIs only).**

- Use a single service account per provider (where the licence allows) and back off on the rate limits.
  - Platts: watch `x-ratelimit-remaining-day` `[SPG-SDK]`.
  - Fastmarkets: 5 authentication calls per 10 minutes; at most 100 symbols, 10 dates and a 2-year range per call `[FM-APITECH]`.
- Pull a small overlap window (e.g. the last 10 business days) on each run, so late corrections are caught. Idempotent upsert by natural key plus revision.
- Save each JSON response page as a raw file with its hash, so every number traces back to a stored response.

---

## 6. Licence red flags (summary)

1. **Sanctions and location.** The Platts MSA §13.B covers subscribers "located, organized, or resident in an Embargoed Country" and use "in furtherance of its business with" such persons, without SPGCI's written consent `[SPG-MSA]`. An Iran-hosted VPS with Iran-resident users is squarely in scope. I found no explicit sanctions clause in Fastmarkets' standard terms `[FM-TC]`, but UK/EU/US sanctions law applies independently, and order forms may add clauses [not verified]. I did not research which sanctions regimes apply or whether any exemption covers informational materials. **Get legal advice, and disclose the hosting and user location truthfully to each provider before contracting.**
2. **Named users only.** Every person who sees licensed numbers in the app must be a licensed or Authorized User. No shared logins or service keys `[SPG-MSA]` `[FM-TC]` `[FM-APITECH]` `[ARG-TOU]`.
3. **A central DB plus app is redistribution.** Fastmarkets allows "a single copy" per user and bans redistribution "to any party". A shared internal DB needs its **Distribution licence** `[FM-TC]` `[FM-LIC]`.
4. **Derived data.** Platts requires a Derived Data addendum, possibly with fees, and bans creating indices. Fastmarkets owns Derived Data `[SPG-MSA]` `[FM-TC]`. Spreads, netbacks, unit conversions and blended "fair prices" are all derived.
5. **IT-system clause.** Platts licences use "solely within Subscriber's own information technology systems" `[SPG-MSA]`. Confirm that a third-party VPS qualifies.
6. **Delete on termination, including backups and device caches** `[SPG-MSA]` `[FM-TC]`.
7. **No AI use** of Fastmarkets data (as input or training) without consent `[FM-TC]` `[FM-WEB]`. Relevant if the platform adds LLM summaries over prices.
8. **Exchange data.** CME, LME, SGX and Baltic need licences for internal and non-display use, and website harvesting is prohibited `[CME-ADV]` `[LME-POL]` `[BAL-POL]`. CME TIO, SGX FEF and LME SC/SRD settle on Platts IP.
9. **Metal Expert.** Terms unknown, and the site actively blocks automated clients. Get its terms in writing before storing its numbers.
10. **Scraping is banned everywhere it was checked**: Platts, Fastmarkets, SteelOrbis, CME, Argus. This matches the platform rule of exports, licensed API or manual entry only.

**Open questions to put to each provider in writing:**

- Can data be hosted on a VPS in the subscriber's country? (sanctions and location)
- How many named users does the licence cover, and does in-app display count as distribution?
- Are derived series allowed?
- What are the cache and retention rules on mobile devices?
- What is the correction feed?
- What export formats are supported?

---

## Source index

**S&P Global / Platts**

- `[SPG-SDK]` Official Python SDK (Apache-2.0), read from source: https://github.com/spgi-ci/spgci-python (`spgci/config.py`, `spgci/market_data.py`, `spgci/auth.py`, `spgci/api_client.py`)
- `[SPG-MSA]` SPGCI Master Subscription Agreement 2022 (public filing copy): https://www.cnmc.es/sites/default/files/5351006.pdf
- `[SPG-DEL]` https://energy.spglobal.com/data-delivery
- `[SPG-XL]` https://www.spglobal.com/energy/en/products-solutions/delivery/platts-excel-add-in-training
- `[SPG-CONNECT]` https://www.spglobal.com/energy/en/products-solutions/delivery/platts-connect
- `[SPG-DEV]` https://developer.spglobal.com/commodityinsights/api/getting-started
- `[SPG-ICE]` https://developer.ice.com/fixed-income-data-services/catalog/sp-global-energy-platts-market-data
- `[LSEG-PL]` https://community.developers.lseg.com/discussion/34241/which-api-do-i-use-to-get-the-daily-platts-assessment
- `[SPG-TRIAL]` https://www.spglobal.com/energy/en/products-solutions/delivery/platts-trial-subscription-terms-and-conditions
- `[SPG-DISC]` https://www.spglobal.com/energy/en/discovery-access-terms
- `[SPG-WEB]` https://www.spglobal.com/platts/en/about-platts/website-terms-of-use
- `[SPG-CLOSE]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/070122-platts-begins-publishing-single-close-value-for-asian-steel-and-scrap-assessments
- `[SPG-SYM-IO]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/price-symbols/010226-description-updated-for-iron-ore-symbols
- `[SPG-IO61]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/010226-platts-updates-iodex-quality-specifications-to-reflect-61-fe-effective-jan-2-2026
- `[SPG-IO61P]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/070125-platts-to-update-iodex-quality-specifications-to-reflect-61-fe-effective-jan-2-2026
- `[SPG-FIOTB]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/101425-platts-to-publish-6162-fe-transitional-basis-spread-to-support-iodex-migration
- `[SPG-IOSPEC]` https://www.spglobal.com/content/dam/spglobal/ci/en/documents/platts/en/our-methodology/methodology-specifications/metals/iron-ore-specifications.pdf
- `[SPG-LUMP]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/101425-platts-clarifies-iron-ore-lump-premium-assessment-approach-leading-up-to-jan-2-2026
- `[SPG-LUMPO]` https://www.spglobal.com/platts/en/our-methodology/price-symbols/112819-new-iron-ore-lump-cfr-china-outright-price-symbols
- `[SPG-PEL]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/111725-platts-clarifies-iron-ore-assessment-approach-for-cfr-china-pellet-premiums-fines-floating-price-brand-differentials
- `[SPG-ATL]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/111425-platts-to-reshape-atlantic-iron-ore-blast-furnace-pellet-premium-assessments
- `[SPG-DRP]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/070315-platts-launches-dr-iron-ore-pellet-premium
- `[SPG-BLB]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/111126-platts-to-update-billet-fob-black-sea-cfr-turkey-import-methodology-amp-specifications
- `[SPG-BLB2]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/110626-platts-clarifies-billet-fob-black-sea-export-assessment-criteria-amid-trade-flows-disruption
- `[SPG-SEA]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/050426-platts-updates-dimension-specification-of-steel-billet-cfr-southeast-asia-assessment
- `[SPG-CNB]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/020325-platts-reshapes-china-steel-billet-assessment-coverage-for-seaborne-market-feb-3
- `[SPG-RBT]` https://www.spglobal.com/commodity-insights/en/pricing-benchmarks/assessments/metals/turkish-rebar-export-price-explained
- `[SPG-RBC]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/040126-platts-renames-steel-rebar-fob-china-assessment
- `[SPG-2013]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/061013-duplicative-steel-price-series-to-merge-for-simplicity-easier-access
- `[SPG-SLAB]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/092525-platts-updates-location-specification-increases-frequency-of-steel-slab-cfr-southeast-asia-assessment
- `[SPG-SLABAVG]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/041526-platts-backfills-monthly-averages-for-slab-cfr-southeast-asia-from-oct-2025-to-march-2026
- `[SPG-HMS]` https://www.spglobal.com/commodity-insights/en/pricing-benchmarks/assessments/metals/turkish-scrap-platts-tsi-hms-1-2-8020-price-explained
- `[SPG-HMS-KO]` https://www.spglobal.com/energy/ko/pricing-benchmarks/assessments/metals/turkish-scrap-platts-tsi-hms-1-2-8020-price-explained
- `[SPG-SHORT]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/030325-platts-renames-turkish-import-shortsea-ferrous-scrap-assessment-amends-specifications
- `[SPG-PLV]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/subscriber-notes/090125-platts-launches-inter-month-spread-assessments-for-plv-fob-australia-coking-coal
- `[SPG-CORR]` https://www.spglobal.com/energy/en/pricing-benchmarks/our-methodology/corrections/20260825

**Fastmarkets**

- `[FM-TC]` Standard terms 2024: https://fastmarkets.com/?p=42115
- `[FM-WEB]` https://www.fastmarkets.com/terms-of-use/
- `[FM-LIC]` https://www.fastmarkets.com/data-licensing/
- `[FM-EXP]` https://help.fastmarkets.com/using_the_dashboard/exporting
- `[FM-API]` https://help.fastmarkets.com/en_US/fastmarkets-physical-prices-api
- `[FM-APITECH]` https://help.fastmarkets.com/en_US/api-technical-information
- `[FM-MDAPI]` https://help.fastmarkets.com/en_US/fastmarkets-market-data-api
- `[FM-XL]` https://help.fastmarkets.com/en_US/excel_add_in_user_guide
- `[FM-PL]` https://help.fastmarkets.com/en_US/download-price-lists. File: https://static.helpjuice.com/helpjuice_production/uploads/upload/image/28179/6781890/Fastmarkets_metals_price_packages_261001.xlsx
- `[FM-FERR]` Ferrous methodology, Nov 2026: https://www.fastmarkets.com/uploads/2026/11/fm-mb-ferrous-metals-methodology-specifications-1.pdf
- `[FM-IO]` Iron ore indices methodology, Oct 2026: https://www.fastmarkets.com/uploads/2026/10/fm-mb-iron-ore-indices-1.pdf
- `[FM-IRAN]` https://fastmarkets.com/insights/proposal-to-amend-iranian-billet-slab-price-assessments

**Other price reporting agencies**

- `[ARG-DS]` https://www.argusmedia.com/en/solutions/how-we-deliver/argus-data-services
- `[ARG-XL]` https://www.argusmedia.com/en/methodology/argus-direct-for-spreadsheets-updates
- `[ARG-DOC]` https://www.argusmedia.com/en/methodology/data-documentation
- `[ARG-TOU]` https://www.argusmedia.com/en/policies/terms-of-use
- `[MYS-DP]` https://www.mysteel.net/products-services/data-products/
- `[MYS-XL]` https://www.mysteel.net/news/5053318-now-available-databuffet-excel-add-in
- `[MYS-GACC]` https://www.mysteel.net/news/5100844-gacc-chinas-iron-ore-imports-hit-record-high-in-sept
- `[SO-TOU]` https://www.steelorbis.com/support/terms-of-use.htm
- `[SO-GACC]` https://www.steelorbis.com/steel-news/latest-news/chinas-iron-ore-imports-rise-by-28-percent-in-january-november-2026-1496261.htm
- `[KAL-PA]` https://api.kallanish.com/en/faq/price-analyser
- `[BM-BRO]` https://www.bigmint.co/public/bm/pdf/BigMint_Brochure.pdf
- `[BM-METH]` https://bigmint.co/methodology

**Official statistics**

- `[WB-PS]` https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/world-bank-commodities-price-data-the-pink-sheet
- `[WB-XLSX]` https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx (downloaded 2026-12-18; SHA-256 `d7a0549513bec7dc4e3d86973f9ff723082cfd045b2c4a3283b6a4088ecc4e14`)
- `[WB-LIC]` https://datacatalog.worldbank.org/public-licenses#cc-by
- `[WB-CAT]` https://datacatalog.worldbank.org/search/dataset/0037798
- `[IMF-CP]` https://www.imf.org/en/Research/commodity-prices
- `[IMF-FAQ]` https://www.imf.org/external/np/res/commod/faq/index.htm
- `[IMF-XLS]` https://www.imf.org/~/media/Files/Research/CommodityPrices/Monthly/ExternalData.ashx
- `[IMF-DATA]` https://data.imf.org/en/datasets/IMF.RES:PCPS
- `[IMF-TERMS]` https://www.imf.org/en/about/copyright-and-terms
- `[FRED-IO]` https://fred.stlouisfed.org/series/PIORECRUSDM
- `[FRED-CNY]` https://fred.stlouisfed.org/series/DEXCHUS
- `[FRED-PPI]` https://fred.stlouisfed.org/series/WPU1012
- `[ECB-CNY]` https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/eurofxref-graph-cny.nl.html
- `[ECB-TRY]` https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/eurofxref-graph-try.fi.html
- `[NBS]` https://www.stats.gov.cn/english/PressRelease/202612/t20261214_1966063.html
- `[WS-DATA]` https://worldsteel.org/data
- `[WS-SUB]` https://worldsteel.org/media/publications/monthly-subscription-1/
- `[WS-ABOUT]` https://worldsteel.org/data/about-our-data/
- `[GACC]` http://stats.customs.gov.cn/indexEn
- `[COMTRADE]` https://comtrade.un.org/licenseagreement.html

**Exchanges and freight**

- `[SHFE-DD]` https://www.shfe.com.cn/eng/reports/StatisticalData/DailyData/
- `[SHFE-SET]` https://www.shfe.com.cn/eng/services/Settlement/downloadDownload_Settlement/
- `[SHFE-MD]` https://www.shfe.com.cn/eng/services/vendorMarketData/SHFEMarketDataProductsandPricing/
- `[DCE]` http://www.dce.com.cn/DCEENMO/
- `[ICE-DCE]` https://developer.ice.com/fixed-income-data-services/catalog/dalian-commodity-exchange-dce
- `[ICE-SGX]` https://developer.ice.com/fixed-income-data-services/catalog/singapore-exchange-sgx
- `[SGX-RB]` https://rulebook.sgx.com/node/2585
- `[NZX-MD]` https://nzx.com/markets/nzx-dairy-derivatives/marketdata
- `[HKEX-IO]` https://www.hkex.com.hk/eng/stat/dmstat/dayrpt/ironf261123.htm
- `[CME-TIO]` https://www.cmegroup.com/markets/metals/ferrous/iron-ore-62pct-fe-cfr-china-tsi-swap-futures/overview
- `[CME-SER]` https://www.cmegroup.com/content/dam/cmegroup/notices/ser/2025/11/ser-9620rr.pdf
- `[CME-CODES]` https://www.cmegroup.com/education/files/ferrous-metals-trading-codes.pdf
- `[CME-BCH]` https://www.cmegroup.com/markets/metals/ferrous/chicago-no1-busheling-ferrous-scrap-fastmarkets/overview
- `[CME-ARGUS]` https://www.cmegroup.com/markets/metals/ferrous/iron-ore-china-portside-fines-cnh-fot-qingdao-argus/overview
- `[CME-ADV]` https://www.cmegroup.com/notices/clearing/2023/12/Chadv23-364.html
- `[CME-ILA]` https://www.cmegroup.com/market-data/files/information-license-agreement-ila-guide.pdf
- `[LME-FER]` https://www.lme.com/-/media/files/metals/ferrous/ferrous-monthly-updates/lme-ferrous-monthly-report--01-2026.pdf and https://www.lme.com/metals/ferrous/additional-pricing-information
- `[LME-POL]` https://www.lme.com/-/media/files/data/market-data-licencing/lme-market-data-policy-july-2026.pdf
- `[LME-DS]` https://datalicensing.lme.com/Data-Services
- `[BAL-POL]` https://balticexchange.com/en/site-services/data-policy.html
- `[BAL-ROUTES]` https://balticexchange.com/en/data-services/market-information0/dry-services.html
- `[BAL-C44]` https://www.balticexchange.com/en/data-services/Circulars/market-announcements-/category-a/2024/circular--44-24-consultation--bci-route-descriptions.html

**Secondary (Metal Expert Iran billet)**

- https://kjtehrani.com/en/3206-2/
- https://kjtehrani.com/en/3217-2/
