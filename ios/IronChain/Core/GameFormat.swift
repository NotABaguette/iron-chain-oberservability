import Foundation

/// Formatting for the mobile endpoints: numbers come as `value` + `unit` (contract units) and the
/// app formats them itself; enum values map to Persian labels, unknown values are shown as text.
extension Fmt {
    /// A contract value in its unit → (number, unit label). Unknown units keep their code as label.
    static func valueParts(_ v: Double?, unit: String?) -> (number: String, unit: String) {
        switch unit ?? "" {
        case "rial_per_ton": return (millionRial(v), "میلیون ریال/تن")
        case "usd_per_ton": return (usd(v), "دلار/تن")
        case "rial": return (rial(v), "ریال")
        case "ratio": return (pctFrac(v), "")
        case "pct": return (pct(v), "")
        case "ton": return (tons(v), "تن")
        case "million_rial": return (num(v), "میلیون ریال")
        case "score": return (num(v), "امتیاز")
        case "z": return (v.map { number($0, minFrac: 1, maxFrac: 1) } ?? dash, "انحراف معیار")
        case "percentile": return (num(v), "صدک")
        case "count": return (num(v), "")
        case "": return (num(v, digits: 2), "")
        default: return (num(v, digits: 2), unit ?? "")
        }
    }

    /// "۶۵۰٫۰ میلیون ریال/تن", "۲۳٫۱٪", "صدک ۸".
    static func value(_ v: Double?, unit: String?) -> String {
        guard v != nil else { return dash }
        let p = valueParts(v, unit: unit)
        if unit == "percentile" { return "صدک " + p.number }
        return p.unit.isEmpty ? p.number : p.number + " " + p.unit
    }

    /// Axis / chart value: rial per ton is plotted in million rial, ratios as percent.
    static func plotValue(_ v: Double?, unit: String?) -> Double? {
        guard let v else { return nil }
        switch unit ?? "" {
        case "rial_per_ton": return v / 1e6
        case "ratio": return v * 100
        default: return v
        }
    }

    static func plotLabel(_ v: Double, unit: String?) -> String {
        switch unit ?? "" {
        case "rial_per_ton": return num(v, digits: 1)
        case "ratio", "pct": return number(v, minFrac: 0, maxFrac: 1) + "٪"
        case "rial": return rial(v)
        case "usd_per_ton": return usd(v)
        default: return num(v, digits: 2)
        }
    }

    static func signedInt(_ n: Int) -> String {
        n > 0 ? "+" + faDigits(n) : (n < 0 ? "−" + faDigits(-n) : faDigits(0))
    }

    // MARK: labels

    static let qualityStatusLabel = ["ok": "سالم", "warn": "هشدار", "fail": "خطا", "empty": "بدون داده", "skipped": "انجام نشد"]
    static let issueCodeLabel = [
        "stale": "به‌روز نشده", "gap": "ماه‌های خالی", "outlier": "نقطه پرت", "parser_drift": "تغییر قالب منبع",
        "refetch_diff": "اختلاف با دریافت دوباره", "rate_mismatch": "ناهمخوانی نرخ", "identity": "هویت شرکت",
        "unmapped": "نام نگاشت‌نشده", "thin": "معاملات کم", "cooldown": "توقف موقت منبع", "format": "قالب داده",
        "run_failed": "اجرای ناموفق",
    ]
    static let auditCheckLabel = [
        "reparse": "خواندن دوباره", "refetch": "دریافت دوباره", "outliers": "نقاط پرت", "unmapped": "نام‌های نگاشت‌نشده",
        "thin": "معاملات کم‌حجم", "rate": "سازگاری نرخ‌ها", "identity": "هویت شرکت‌ها", "amendments": "اصلاحیه‌ها",
        "letters": "نامه‌های کدال", "fx_refetch": "دریافت دوباره دلار", "fx_columns": "ستون‌های دلار", "fx_gap": "روزهای خالی دلار",
    ]
    static let identityLabel = ["confirmed": "تأییدشده", "mismatch": "ناهمخوان", "unknown": "نامعلوم"]
    static let familyLabel = ["cheap_vs_chain": "ارزان نسبت به زنجیره", "margin_swing": "نوسان حاشیه", "company": "شرکت‌های بورسی"]
    static let directionLabel = [
        "cheap": "ارزان", "expensive": "گران", "improving": "بهبود حاشیه", "worsening": "افت حاشیه",
        "discount": "زیر قیمت بورس", "premium": "بالای قیمت بورس", "growth": "رشد", "decline": "افت",
    ]
    static let callDirectionLabel = ["up": "بالا", "flat": "ثابت", "down": "پایین"]
    static let callStatusLabel = ["open": "باز", "won": "برد", "lost": "باخت", "void": "باطل"]
    static let horizonLabel = ["day": "روز بعد", "week": "هفته بعد"]
    static let skillLabel = ["prices": "قیمت‌ها", "ratios": "نسبت‌ها", "margins": "حاشیه‌ها", "companies": "شرکت‌ها", "fx": "دلار"]
    static let skillAreas = ["prices", "ratios", "margins", "companies", "fx"]
    static let roundLabel = ["placement": "آزمون تعیین سطح", "daily": "چالش امروز", "boss": "غول هفته"]
    static let evidenceLabel = [
        "ime_trades": "معاملات بورس کالا", "codal_letter": "نامه کدال", "fx_days": "نرخ‌های روزانه",
        "manual": "قیمت‌های ثبت‌شده", "computed": "محاسبه از اجزا",
    ]
    static let provKindLabel = ["price": "قیمت", "fx": "دلار", "codal": "کدال", "ratio": "نسبت", "margin": "حاشیه"]
    static let sourceLabel = ["ime": "بورس کالا", "codal": "کدال", "bazaar": "بازار آزاد", "global": "جهانی", "fx": "دلار", "national": "آمار ملی"]
    static let notificationKindLabel = [
        "prediction_resolved": "نتیجه پیش‌بینی", "top_opportunity": "فرصت تازه", "data_warning": "هشدار داده",
        "level_up": "سطح تازه", "badge": "نشان تازه",
    ]

    /// Free-form count keys ("diff_rows" → «ردیف‌های متفاوت»); unknown keys are shown as sent.
    static func countLabel(_ key: String) -> String {
        let k = key.lowercased().replacingOccurrences(of: "_", with: "")
        let map = ["windows": "بازه", "diffrows": "ردیف متفاوت", "rows": "ردیف", "checked": "بررسی‌شده", "flagged": "علامت‌خورده",
                   "letters": "نامه", "missing": "خالی", "days": "روز", "mismatches": "ناهمخوانی", "amendments": "اصلاحیه",
                   "names": "نام", "samples": "نمونه", "trades": "معامله", "companies": "شرکت"]
        return map[k] ?? key
    }

    /// "pred-12" style kinds and codes the app does not know are shown with Persian digits.
    static func codeText(_ map: [String: String], _ key: String?) -> String {
        guard let key, !key.isEmpty else { return dash }
        return map[key] ?? faDigits(key)
    }

    /// Jalali date of an ISO time ("2026-12-18T19:00:00Z" → «۲۷ آذر ۱۴۰۵، ۲۲:۳۰»).
    static func isoDisplay(_ s: String?, withTime: Bool = true) -> String {
        guard let d = ISOTime.parse(s) else { return s.map { faDigits($0) } ?? dash }
        return Jalali.display(d, withTime: withTime)
    }

    /// Weekday name of a Jalali day string ("1405/09/27" → «جمعه»).
    static func weekdayFa(_ day: String?) -> String? {
        guard let day else { return nil }
        let p = day.split(separator: "/").compactMap { Int($0) }
        guard p.count == 3 else { return nil }
        var comps = DateComponents()
        comps.year = p[0]; comps.month = p[1]; comps.day = p[2]; comps.hour = 12
        guard let d = Jalali.calendar.date(from: comps) else { return nil }
        let w = Jalali.calendar.component(.weekday, from: d) // 1 = Sunday
        return ["یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه"][(w - 1) % 7]
    }
}
