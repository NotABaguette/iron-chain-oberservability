import Foundation

/// Persian number and Jalali date formatting, ported from frontend/src/fa.ts so the app shows
/// the same numbers as the web dashboard:
///  - per-ton rial values are shown in «میلیون ریال», one decimal below 1,000 million, none above;
///  - USD per ton: one decimal below 1,000, none above;
///  - exchange rates in whole rial; ratios as percentages with one decimal; tonnages whole tons.
/// Digits are Persian (۰-۹), the thousands separator is «٬» and the decimal separator «٫»,
/// exactly what Intl.NumberFormat('fa-IR') produces in the web app.
enum Fmt {
    static let dash = "—"
    static let monthsFa = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                           "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
    private static let persianDigits: [Character] = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"]

    /// Replaces ASCII digits with Persian digits.
    static func faDigits(_ s: String) -> String {
        String(s.map { ch -> Character in
            if let v = ch.wholeNumberValue, ch.isASCII { return persianDigits[v] }
            return ch
        })
    }

    static func faDigits(_ n: Int) -> String { faDigits(String(n)) }

    /// Persian and Arabic-Indic digits back to ASCII (what the user typed → the API's shape).
    static func latinDigits(_ s: String) -> String {
        String(s.map { ch -> Character in
            if !ch.isASCII, let v = ch.wholeNumberValue, (0...9).contains(v) { return Character(String(v)) }
            return ch
        })
    }

    /// Formats with grouping, between minFrac and maxFrac decimals, in Persian digits.
    static func number(_ v: Double, minFrac: Int, maxFrac: Int) -> String {
        let f = NumberFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.numberStyle = .decimal
        f.usesGroupingSeparator = true
        f.groupingSeparator = ","
        f.decimalSeparator = "."
        f.minimumFractionDigits = minFrac
        f.maximumFractionDigits = maxFrac
        f.roundingMode = .halfUp
        let body = f.string(from: NSNumber(value: abs(v))) ?? String(abs(v))
        let isZero = (f.number(from: body)?.doubleValue ?? 0) == 0
        let mapped = faDigits(body).replacingOccurrences(of: ",", with: "٬").replacingOccurrences(of: ".", with: "٫")
        return (v < 0 && !isZero) ? "−" + mapped : mapped
    }

    static func num(_ v: Double?, digits: Int = 0) -> String {
        guard let v, v.isFinite else { return dash }
        switch digits {
        case 0: return number(v, minFrac: 0, maxFrac: 0)
        case 1: return number(v, minFrac: 0, maxFrac: 1)
        default: return number(v, minFrac: 0, maxFrac: 2)
        }
    }

    /// Rial (per ton or total) -> million rial, without unit.
    static func millionRial(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        let m = v / 1e6
        return abs(m) >= 1000 ? number(m, minFrac: 0, maxFrac: 0) : number(m, minFrac: 1, maxFrac: 1)
    }

    static func usd(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        return abs(v) >= 1000 ? number(v, minFrac: 0, maxFrac: 0) : number(v, minFrac: 0, maxFrac: 1)
    }

    /// A per-ton money value in the chosen unit, number only.
    static func money(_ v: Double?, unit: String) -> String {
        unit == "usd" ? usd(v) : millionRial(v)
    }

    static func moneyUnit(_ unit: String, perTon: Bool = true) -> String {
        let base = unit == "usd" ? "دلار" : "میلیون ریال"
        return perTon ? base + "/تن" : base
    }

    static func moneyWithUnit(_ v: Double?, unit: String, perTon: Bool = true) -> String {
        guard v != nil else { return dash }
        return money(v, unit: unit) + " " + moneyUnit(unit, perTon: perTon)
    }

    /// Value in chart units: rial values are plotted in million rial.
    static func toPlot(_ v: Double?, unit: String) -> Double? {
        guard let v else { return nil }
        return unit == "usd" ? v : v / 1e6
    }

    static func rial(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        return number(v, minFrac: 0, maxFrac: 0)
    }

    /// Fraction (0.231) -> "۲۳٫۱٪".
    static func pctFrac(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        return number(v * 100, minFrac: 1, maxFrac: 1) + "٪"
    }

    /// Percent value (3.1) -> "۳٫۱٪"; signed adds "+" for positive values.
    static func pct(_ v: Double?, signed: Bool = false) -> String {
        guard let v, v.isFinite else { return dash }
        let s = number(abs(v), minFrac: 1, maxFrac: 1) + "٪"
        if v < 0 { return "−" + s }
        if signed && v > 0 { return "+" + s }
        return s
    }

    static func tons(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        return number(v, minFrac: 0, maxFrac: 0)
    }

    static func ratioNum(_ v: Double?) -> String {
        guard let v, v.isFinite else { return dash }
        return number(v, minFrac: 2, maxFrac: 2)
    }

    /// "1405/08" -> "آبان ۱۴۰۵"; "1405/08/30" -> "۳۰ آبان ۱۴۰۵". Other strings get Persian digits.
    static func jDate(_ s: String?) -> String {
        guard let s, !s.isEmpty else { return dash }
        let datePart = s.split(separator: " ").first.map(String.init) ?? s
        let parts = datePart.split(separator: "/").map(String.init)
        guard parts.count >= 2, let m = Int(parts[1]), (1...12).contains(m), Int(parts[0]) != nil else {
            return faDigits(s)
        }
        let name = monthsFa[m - 1]
        var out = name + " " + faDigits(parts[0])
        if parts.count >= 3, let d = Int(parts[2]) { out = faDigits(d) + " " + out }
        if datePart != s { out += " " + faDigits(String(s.dropFirst(datePart.count + 1))) }
        return out
    }

    /// Compact axis label: "1405/08" -> "۱۴۰۵/۰۸".
    static func jShort(_ s: String) -> String { faDigits(s) }

    static let unitLabel = ["rial": "ریال", "usd": "دلار آزاد"]
    static let grainLabel = ["month": "ماهانه", "day": "روزانه"]
    static let methodLabel = ["norm": "نُرم × تعرفه", "actual": "واقعی کدال"]
    static let refCodes = ["codal_domestic", "codal_export", "codal_blend", "ime_billet"]
    static let refLabel = [
        "codal_domestic": "شمش فخوز — داخلی (کدال)",
        "codal_export": "شمش فخوز — صادراتی (کدال)",
        "codal_blend": "شمش فخوز — میانگین وزنی",
        "ime_billet": "شمش — میانگین بورس کالا",
    ]
    static let measureLabel = ["production": "تولید", "import": "واردات", "export": "صادرات", "consumption": "مصرف ظاهری"]
    static let marketLabel = ["domestic": "داخلی", "export": "صادراتی", "other": "سایر"]
    static let carrierLabel = ["gas": "گاز", "elec": "برق", "water": "آب", "other": "سایر"]
    static let carrierUnit = ["gas": "مترمکعب", "elec": "کیلووات‌ساعت"]
    static let codalCarrierUnit = ["gas": "مترمکعب", "elec": "مگاوات‌ساعت", "water": "مترمکعب"]
    static let currencyLabel = ["IRR": "ریال", "USD": "دلار"]
    static let basisLabel = ["ex_vat": "بدون ارزش افزوده", "inc_vat": "با ارزش افزوده"]
    static let ruleSourceLabel = ["ime": "بورس کالا", "codal": "کدال", "bazaar": "بازار آزاد"]
    static let parseStatusLabel = [
        "pending": "در صف خواندن", "parsed": "خوانده شد", "needs_review": "نیاز به بازبینی",
        "failed": "خطا", "deferred": "به تعویق (قالب قدیمی)",
    ]
    static let statusLabel = [
        "ok": "به‌روز", "stale": "عقب‌افتاده", "empty": "بدون داده", "failed": "ناموفق",
        "running": "در حال اجرا", "draft": "پیش‌نویس", "approved": "تأییدشده",
    ]
    static let roleLabel = ["editor": "ویرایشگر", "viewer": "بیننده"]

    static func label(_ map: [String: String], _ key: String?) -> String {
        guard let key else { return dash }
        return map[key] ?? key
    }
}

/// Jalali (Persian calendar) helpers for device dates: the API already sends Jalali strings,
/// so the app only converts its own timestamps (cache age, "today").
enum Jalali {
    static let tehran = TimeZone(identifier: "Asia/Tehran") ?? .current

    static var calendar: Calendar {
        var c = Calendar(identifier: .persian)
        c.locale = Locale(identifier: "fa_IR")
        c.timeZone = tehran
        return c
    }

    /// Date -> "1405/09/25" (ASCII digits, the API's shape).
    static func dateString(_ date: Date, timeZone: TimeZone = tehran) -> String {
        var c = calendar
        c.timeZone = timeZone
        let p = c.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d/%02d/%02d", p.year ?? 0, p.month ?? 0, p.day ?? 0)
    }

    /// Date -> "1405/09".
    static func ymString(_ date: Date, timeZone: TimeZone = tehran) -> String {
        String(dateString(date, timeZone: timeZone).prefix(7))
    }

    /// Date -> "۲۵ آذر ۱۴۰۵، ۱۴:۰۵".
    static func display(_ date: Date, withTime: Bool = true, timeZone: TimeZone = tehran) -> String {
        var s = Fmt.jDate(dateString(date, timeZone: timeZone))
        if withTime {
            var g = Calendar(identifier: .gregorian)
            g.timeZone = timeZone
            let p = g.dateComponents([.hour, .minute], from: date)
            s += "، " + Fmt.faDigits(String(format: "%02d:%02d", p.hour ?? 0, p.minute ?? 0))
        }
        return s
    }

    /// "۵ دقیقه پیش" style relative time in Persian.
    static func relative(_ date: Date, now: Date = Date()) -> String {
        let secs = max(0, Int(now.timeIntervalSince(date)))
        if secs < 60 { return "همین حالا" }
        let mins = secs / 60
        if mins < 60 { return Fmt.faDigits(mins) + " دقیقه پیش" }
        let hours = mins / 60
        if hours < 24 { return Fmt.faDigits(hours) + " ساعت پیش" }
        return Fmt.faDigits(hours / 24) + " روز پیش"
    }
}

/// Helpers for Jalali "YYYY/MM" strings as delivered by the API (port of frontend/src/lib/ym.ts).
enum YM {
    static func parse(_ ym: String) -> (Int, Int) {
        let p = ym.split(separator: "/").compactMap { Int($0) }
        return (p.first ?? 0, p.count > 1 ? p[1] : 1)
    }

    static func format(_ y: Int, _ m: Int) -> String { String(format: "%04d/%02d", y, m) }

    static func index(_ ym: String) -> Int {
        let (y, m) = parse(ym)
        return y * 12 + (m - 1)
    }

    static func add(_ ym: String, _ n: Int) -> String {
        let i = index(ym) + n
        let y = Int((Double(i) / 12).rounded(.down))
        return format(y, i - y * 12 + 1)
    }

    /// Inclusive list of months from a to b.
    static func range(_ a: String, _ b: String) -> [String] {
        let n = index(b) - index(a)
        guard n >= 0 else { return [] }
        return (0...n).map { add(a, $0) }
    }

    static func of(_ dateOrYm: String) -> String { String(dateOrYm.prefix(7)) }

    static func inRange(_ x: String, from: String?, to: String?) -> Bool {
        let k = of(x)
        if let from, k < from { return false }
        if let to, k > to { return false }
        return true
    }
}
