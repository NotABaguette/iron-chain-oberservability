import Foundation

// The content API sends every question with its answer so the app can grade offline, and the
// contract forbids showing the answer, or anything derived from it, before the player answers.
// The answer therefore stays sealed: its fields are fileprivate to this file, and the only ways
// to open it are GameEngine.submit (which records the player's answer first, for good) and
// GameEngine.reveal (for a question already answered). Views get an AnswerReveal, never the key.

/// A question's answer key, unreadable outside this file.
struct SealedAnswer: Decodable, Hashable, Sendable {
    fileprivate struct Key: Decodable, Hashable, Sendable {
        var choice: String
        var explanationFa: String?
        var chart: QuizChart?
        @OrEmpty var provenance: [ProvRef] = []
    }

    fileprivate let key: Key

    init(from decoder: Decoder) throws {
        key = try Key(from: decoder)
    }
}

/// Printing or dumping a question (logs, debug text in a view) does not show its answer either.
extension SealedAnswer: CustomStringConvertible, CustomDebugStringConvertible, CustomReflectable {
    var description: String { "SealedAnswer(sealed)" }
    var debugDescription: String { description }
    var customMirror: Mirror { Mirror(self, children: [], displayStyle: .struct) }
}

/// What the player sees once a question is answered.
struct AnswerReveal: Hashable, Sendable {
    let questionID: String
    /// nil when the time ran out.
    let choice: String?
    let correct: Bool
    let correctChoice: String
    let explanationFa: String?
    let chart: QuizChart?
    let provenance: [ProvRef]
}

extension GameEngine {
    /// Records the player's answer (a choice, or nil when the time ran out), grades it and returns
    /// the reveal. Throws when the question is not in the given round, has no answer key, was
    /// answered before, or the choice is not one of its options.
    mutating func submit(_ q: Question, round: RoundKind, roundIDs: [String], day: String, week: String,
                         choice: String?, timing: AnswerTiming, now: Date) throws -> AnswerOutcome {
        guard roundIDs.contains(q.id) else { throw GameError.notInRound }
        guard state.answers[q.id] == nil else { throw GameError.alreadyAnswered }
        guard let key = q.answer?.key else { throw GameError.notInRound }
        if let choice, !q.options.contains(where: { $0.key == choice }) { throw GameError.invalidChoice }
        let correct = choice != nil && choice == key.choice
        let (record, progress) = applyAnswer(q, round: round, roundIDs: roundIDs, day: day, week: week,
                                             choice: choice, correct: correct, timing: timing, now: now)
        return AnswerOutcome(reveal: Self.reveal(q.id, key, choice: choice, correct: correct), record: record,
                             progress: progress, bossHP: round == .boss ? state.bosses[week]?.hp : nil)
    }

    /// The reveal of a question the player has already answered; nil otherwise.
    func reveal(_ q: Question) -> AnswerReveal? {
        guard let r = state.answers[q.id], let key = q.answer?.key else { return nil }
        return Self.reveal(q.id, key, choice: r.choice, correct: r.correct)
    }

    private static func reveal(_ id: String, _ key: SealedAnswer.Key, choice: String?, correct: Bool) -> AnswerReveal {
        AnswerReveal(questionID: id, choice: choice, correct: correct, correctChoice: key.choice,
                     explanationFa: key.explanationFa, chart: key.chart, provenance: key.provenance)
    }
}
