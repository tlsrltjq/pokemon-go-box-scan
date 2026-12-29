import Foundation

/// The recommendations that a page waits for. One boss in every weather can take a long while, and so can all of
/// today's bosses after the box was changed: the user sees that something is going on and can stop it. Python ends it
/// then, instead of holding up what is asked for next. As in the Android app (Calculations.kt).
@MainActor
final class Calculations {
    private struct One {
        /// The id that Python knows the request by.
        var id: String
        /// One of today's bosses. The page asks for the next one when it has this one (raids.js, recommendAll).
        var ofList: Bool
        var answer: (Engine.Answer) -> Void
    }

    /// How far the one is that the user waits for, once that has taken a while. Nil when there is nothing to see.
    private(set) var seen: Engine.Progress? { didSet { if seen != oldValue { changed() } } }
    /// Called when that has changed.
    var changed: () -> Void = {}

    private let engine: Engine
    private var running: [One] = []
    private var watching: Task<Void, Never>?
    private var listStopped = false

    /// What is there sooner needs no word.
    private static let soon = Duration.milliseconds(1500)
    private static let look = Duration.milliseconds(400)
    /// As when the program refuses to calculate something: the page shows why.
    private static let refused = 422
    static let oneStopped = "계산을 멈췄습니다."
    static let allStopped = "추천 계산을 멈췄습니다. 아래 ‘배틀’을 한 번 더 누르면 이어서 계산합니다."

    init(engine: Engine) { self.engine = engine }

    /// What the app answers itself, without Python: the user has stopped the list, and the page asks for the rest of
    /// it. That is over when the page asks for anything else, as it does before it begins with the list again. A
    /// picture is nothing that the page's script asks for: it may be of a boss whose party is there already.
    func refusal(_ target: String) -> Engine.Answer? {
        if Self.isOfList(target) { return listStopped ? .refused(Self.refused, Self.allStopped) : nil }
        if target.contains("/api/"), !target.contains("/api/sprite?") { listStopped = false }
        return nil
    }

    /// The page waits for this request from now on. `answer` is for the case that it is stopped.
    func begin(_ id: String, _ target: String, answer: @escaping (Engine.Answer) -> Void) {
        running.append(One(id: id, ofList: Self.isOfList(target), answer: answer))
        if watching == nil { watching = Task { await watch() } }
    }

    /// It is answered. False when the page has been told already that it was stopped.
    @discardableResult
    func end(_ id: String) -> Bool {
        guard let place = running.firstIndex(where: { $0.id == id }) else { return false }
        running.remove(at: place)
        return true
    }

    private func watch() async {
        defer { watching = nil }
        try? await Task.sleep(for: Self.soon)
        var idle = 0
        while idle < 2 {  // the list has a moment between two of its bosses
            // The one that the user has asked for comes before the list behind it, which is calculated by itself.
            if let one = running.first(where: { !$0.ofList }) ?? running.first {
                idle = 0
                let engine = engine, progress = await away { engine.progress(of: one.id) }
                if running.contains(where: { $0.id == one.id }) { seen = progress }
            } else {
                idle += 1
            }
            try? await Task.sleep(for: Self.look)
        }
        seen = nil
    }

    /// The user does not want to wait. True when it was the list, which then has bosses without a recommendation.
    func stop() -> Bool {
        let own = running.filter { !$0.ofList }
        listStopped = own.isEmpty
        for one in own.isEmpty ? running : own {
            end(one.id)
            one.answer(.refused(Self.refused, one.ofList ? Self.allStopped : Self.oneStopped))
            giveUp(one.id)
        }
        if running.isEmpty { seen = nil }
        return listStopped
    }

    /// The page does not wait for this one any more.
    func leave(_ id: String) {
        if end(id) { giveUp(id) }
    }

    /// The page is gone, and nobody waits for its answers.
    func leave() {
        for one in running { giveUp(one.id) }
        running = []
        listStopped = false
        seen = nil
    }

    private func giveUp(_ id: String) {
        let engine = engine
        Task { await away { engine.giveUp(id) } }
    }

    private static func isOfList(_ target: String) -> Bool { target.contains("/raids/current/recommend") }
}
