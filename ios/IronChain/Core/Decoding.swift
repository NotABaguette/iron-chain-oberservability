import Foundation

// Tolerant decoding for the mobile endpoints (docs/api-contract.md, "Mobile: data quality,
// provenance, opportunities, game"): unknown enum values stay plain strings, missing lists are
// empty, one malformed list element is skipped instead of failing the whole response, and ids may
// be strings or numbers. Extra fields are ignored by Decodable anyway.
//
// Note: JSONDecoder's convertFromSnakeCase does not touch the keys of a [String: X] dictionary, so
// maps keyed by ids (quiz.answered) and free-form objects keep their raw keys.

/// Any JSON value: free-form objects such as audit samples, issue details and card extras.
enum JSONValue: Decodable, Hashable, Sendable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case object([String: JSONValue])
    case array([JSONValue])
    case null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let n = try? c.decode(Double.self) { self = .number(n); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([JSONValue].self) { self = .array(a); return }
        if let o = try? c.decode([String: JSONValue].self) { self = .object(o); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "unsupported JSON value")
    }

    var number: Double? {
        switch self {
        case let .number(n): return n
        case let .string(s): return Double(s)
        default: return nil
        }
    }

    var string: String? {
        switch self {
        case let .string(s): return s
        case let .number(n): return JSONValue.plain(n)
        case let .bool(b): return b ? "true" : "false"
        default: return nil
        }
    }

    var bool: Bool? {
        if case let .bool(b) = self { return b }
        return nil
    }

    var object: [String: JSONValue]? {
        if case let .object(o) = self { return o }
        return nil
    }

    var array: [JSONValue]? {
        if case let .array(a) = self { return a }
        return nil
    }

    var isNull: Bool { self == .null }

    /// Integral numbers without decimals ("12"), others as given — ASCII, for query strings and ids.
    static func plain(_ n: Double) -> String {
        if n.isFinite && n == n.rounded() && abs(n) < 1e15 { return String(Int64(n)) }
        return String(n)
    }

    /// Short display text with Persian digits (dates as Jalali when they look like one).
    var displayText: String {
        switch self {
        case let .string(s):
            if s.count >= 7, s.count <= 19, s.first?.isNumber == true, s.contains("/") { return Fmt.jDate(s) }
            return Fmt.faDigits(s)
        case let .number(n):
            return n == n.rounded() ? Fmt.num(n) : Fmt.num(n, digits: 2)
        case let .bool(b):
            return b ? "بله" : "خیر"
        case let .array(a):
            return a.map(\.displayText).joined(separator: "، ")
        case let .object(o):
            return o.keys.sorted().map { $0 + ": " + (o[$0]?.displayText ?? "") }.joined(separator: " · ")
        case .null:
            return Fmt.dash
        }
    }
}

/// A list that is empty when the key is missing or null and skips elements that do not decode.
@propertyWrapper
struct OrEmpty<T: Decodable & Hashable & Sendable>: Decodable, Hashable, Sendable {
    var wrappedValue: [T]

    init(wrappedValue: [T] = []) { self.wrappedValue = wrappedValue }

    init(from decoder: Decoder) throws {
        var c = try decoder.unkeyedContainer()
        var out: [T] = []
        while !c.isAtEnd {
            if let v = try? c.decode(T.self) {
                out.append(v)
            } else if (try? c.decode(SkipValue.self)) == nil {
                break
            }
        }
        wrappedValue = out
    }
}

/// Consumes one value of any shape (used to step over a list element that failed to decode).
struct SkipValue: Decodable {
    init(from decoder: Decoder) throws {}
}

/// An identifier sent as a string or a number; kept as a string (the app sends ids back as strings).
@propertyWrapper
struct LooseString: Decodable, Hashable, Sendable {
    var wrappedValue: String

    init(wrappedValue: String) { self.wrappedValue = wrappedValue }

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let s = try? c.decode(String.self) {
            wrappedValue = s
        } else if let n = try? c.decode(Double.self) {
            wrappedValue = JSONValue.plain(n)
        } else {
            throw DecodingError.typeMismatch(String.self, .init(codingPath: decoder.codingPath, debugDescription: "expected a string or number id"))
        }
    }
}

extension KeyedDecodingContainer {
    func decode<T>(_ type: OrEmpty<T>.Type, forKey key: Key) throws -> OrEmpty<T> {
        try decodeIfPresent(type, forKey: key) ?? OrEmpty()
    }
}

/// ISO-8601 times from the game endpoints ("2026-12-18T19:00:00Z", with or without fractions or offset).
enum ISOTime {
    static func parse(_ s: String?) -> Date? {
        guard let s, !s.isEmpty else { return nil }
        let plain = ISO8601DateFormatter()
        plain.formatOptions = [.withInternetDateTime]
        if let d = plain.date(from: s) { return d }
        let frac = ISO8601DateFormatter()
        frac.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = frac.date(from: s) { return d }
        // A naive time without zone ("2026-12-18T19:00:00") is taken as UTC.
        if !s.hasSuffix("Z"), !s.contains("+"), s.count >= 19 {
            return plain.date(from: String(s.prefix(19)) + "Z")
        }
        return nil
    }

    static func string(_ d: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f.string(from: d)
    }
}
