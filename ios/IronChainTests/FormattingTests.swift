import XCTest
@testable import IronChain

/// Persian digits, the web app's number rules (frontend/src/fa.ts) and Jalali dates.
final class FormattingTests: XCTestCase {
    func testPersianDigits() {
        XCTAssertEqual(Fmt.faDigits("1405/08"), "۱۴۰۵/۰۸")
        XCTAssertEqual(Fmt.faDigits(2026), "۲۰۲۶")
        XCTAssertEqual(Fmt.jShort("1405/08/30"), "۱۴۰۵/۰۸/۳۰")
    }

    func testJalaliStrings() {
        XCTAssertEqual(Fmt.jDate("1405/08"), "آبان ۱۴۰۵")
        XCTAssertEqual(Fmt.jDate("1405/08/30"), "۳۰ آبان ۱۴۰۵")
        XCTAssertEqual(Fmt.jDate("1404/01/05"), "۵ فروردین ۱۴۰۴")
        XCTAssertEqual(Fmt.jDate("1403/12"), "اسفند ۱۴۰۳")
        XCTAssertEqual(Fmt.jDate(nil), "—")
        XCTAssertEqual(Fmt.jDate("1405/09/10 14:22"), "۱۰ آذر ۱۴۰۵ ۱۴:۲۲")
    }

    func testNumbers() {
        XCTAssertEqual(Fmt.num(1234567), "۱٬۲۳۴٬۵۶۷")
        XCTAssertEqual(Fmt.num(12.34, digits: 1), "۱۲٫۳")
        XCTAssertEqual(Fmt.num(nil), "—")
        XCTAssertEqual(Fmt.num(Double.nan), "—")
        XCTAssertEqual(Fmt.millionRial(520_000_000), "۵۲۰٫۰")
        XCTAssertEqual(Fmt.millionRial(1_520_000_000), "۱٬۵۲۰")
        XCTAssertEqual(Fmt.usd(485.24), "۴۸۵٫۲")
        XCTAssertEqual(Fmt.usd(1485.24), "۱٬۴۸۵")
        XCTAssertEqual(Fmt.rial(2_940_000), "۲٬۹۴۰٬۰۰۰")
        XCTAssertEqual(Fmt.pctFrac(0.231), "۲۳٫۱٪")
        XCTAssertEqual(Fmt.pct(3.1), "۳٫۱٪")
        XCTAssertEqual(Fmt.pct(3.1, signed: true), "+۳٫۱٪")
        XCTAssertEqual(Fmt.pct(-2.25), "−۲٫۳٪")
        XCTAssertEqual(Fmt.ratioNum(1.5), "۱٫۵۰")
        XCTAssertEqual(Fmt.moneyWithUnit(520_000_000, unit: "rial"), "۵۲۰٫۰ میلیون ریال/تن")
        XCTAssertEqual(Fmt.moneyWithUnit(480, unit: "usd"), "۴۸۰ دلار/تن")
        XCTAssertEqual(Fmt.toPlot(5_000_000, unit: "rial"), 5)
    }

    func testYearMonthHelpers() {
        XCTAssertEqual(YM.add("1405/01", -1), "1404/12")
        XCTAssertEqual(YM.add("1404/12", 1), "1405/01")
        XCTAssertEqual(YM.add("1405/08", -35), "1402/09")
        XCTAssertEqual(YM.range("1404/11", "1405/02"), ["1404/11", "1404/12", "1405/01", "1405/02"])
        XCTAssertTrue(YM.inRange("1405/03/15", from: "1405/03", to: "1405/03"))
        XCTAssertFalse(YM.inRange("1405/04/01", from: nil, to: "1405/03"))
    }

    func testGregorianToJalali() throws {
        var g = Calendar(identifier: .gregorian)
        g.timeZone = Jalali.tehran
        let nowruz2024 = try XCTUnwrap(g.date(from: DateComponents(year: 2024, month: 3, day: 20, hour: 12)))
        XCTAssertEqual(Jalali.dateString(nowruz2024), "1403/01/01")
        let dec16 = try XCTUnwrap(g.date(from: DateComponents(year: 2026, month: 12, day: 16, hour: 12)))
        XCTAssertEqual(Jalali.dateString(dec16), "1405/09/25")
        XCTAssertEqual(Jalali.ymString(dec16), "1405/09")
        XCTAssertTrue(Jalali.display(dec16).hasPrefix("۲۵ آذر ۱۴۰۵"))
    }

    func testDefaultRangeLikeWeb() throws {
        let data = Data(#"{"products":[],"links":[],"companies":[],"sources":[],"freshness":[],"months":{"min":"1400/09","max":"1405/09"}}"#.utf8)
        let meta = try API.decode(Meta.self, from: data)
        let p = GlobalParams()
        XCTAssertEqual(p.effectiveFrom(meta), "1402/10")
        XCTAssertEqual(p.effectiveTo(meta), "1405/09")
        XCTAssertEqual(p.activePreset(meta), 36)
        p.applyPreset(0, meta: meta)
        XCTAssertEqual(p.effectiveFrom(meta), "1400/09")
        p.applyPreset(12, meta: meta)
        XCTAssertEqual(p.effectiveFrom(meta), "1404/10")
        XCTAssertEqual(p.activePreset(meta), 12)
    }

    func testRedesignHelpers() {
        let parts = Fmt.dateTimeParts("1405/09/15 02:00:00")
        XCTAssertTrue(parts.date.contains("آذر"))
        XCTAssertEqual(parts.time, "۰۲:۰۰")
        XCTAssertNil(Fmt.dateTimeParts("1405/09/15").time)
        XCTAssertEqual(Fmt.axis("1404/05/12"), "۰۵/۱۲")
        let x = (0..<36).map { YM.add("1402/10", $0) }
        let ticks = axisTicks(x)
        XCTAssertEqual(ticks.first, x.first)
        XCTAssertEqual(ticks.last, x.last)
        XCTAssertLessThanOrEqual(ticks.count, 5)
        XCTAssertEqual(lastChange([100, nil, 110]) ?? 0, 10, accuracy: 0.0001)
        XCTAssertEqual(normalize("۱۴۰۴"), "1404")
    }
}
