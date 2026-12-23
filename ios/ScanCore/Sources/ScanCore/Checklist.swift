import Foundation

/// Which screens of one Pokémon have been read (boxscan/scan/live.py _checklist).
struct Checklist: Codable, Hashable {
    enum Screen: String, Codable, CaseIterable, Hashable { case detail, moves, appraisal, maxMoves = "max_moves" }

    var number: Int
    var species: String?
    var nickname: String?
    var cp: Int?
    var start: Double
    var read: Set<Screen>
    var wanted: Set<Screen>

    var complete: Bool { read == wanted }
    var missing: [Screen] { Screen.allCases.filter { wanted.contains($0) && !read.contains($0) } }

    /// Every Pokémon of the scan so far, in the order it was shown.
    static func all(_ frames: [ScreenReading], _ appraisals: [Appraisal]) -> [Checklist] {
        // A stretch without a max HP or a species is no Pokémon of its own: a transition, the box list.
        let groups = Grouping.groups(frames).filter { group in
            group.contains { $0.maxHP != nil } || group.contains { $0.species != nil }
        }
        var ivs = [Bool](repeating: false, count: groups.count)
        for appraisal in appraisals {
            var best: (index: Int, seconds: Double)?
            for (index, group) in groups.enumerated() {
                let overlap = min(group.last!.seconds + 1, appraisal.end) - max(group[0].seconds, appraisal.start)
                if overlap > (best?.seconds ?? 0) { best = (index, overlap) }
            }
            if let best, appraisal.iv != nil { ivs[best.index] = true }
        }
        return groups.enumerated().map { Checklist($1, number: $0 + 1, iv: ivs[$0]) }
    }

    private init(_ group: [ScreenReading], number: Int, iv: Bool) {
        let moves = group.flatMap(\.moves)
        let fast = vote(moves.filter { $0.role == .fast }.map(\.name))?.value
        let charged = moves.contains { $0.name != fast && ($0.role == .charged || $0.role == .unknown) }
        self.number = number
        species = vote(group.compactMap(\.species))?.value
        nickname = vote(group.compactMap(\.nickname))?.value
        cp = Grouping.cp(group)
        start = group[0].seconds
        read = []
        wanted = [.detail, .appraisal]
        if cp != nil, group.contains(where: { $0.maxHP != nil }) { read.insert(.detail) }
        if iv { read.insert(.appraisal) }
        // Not scrolled down to the moves: looked at for its CP and IV only, which is complete without them.
        guard fast != nil || charged else { return }
        wanted.insert(.moves)
        if fast != nil, charged { read.insert(.moves) }
        let maxMoves = group.contains { !$0.maxMoves.isEmpty }
        if maxMoves || group.contains(where: { $0.maxState != nil }) {
            wanted.insert(.maxMoves)
            if maxMoves { read.insert(.maxMoves) }
        }
    }
}

/// The Pokémon on screen now and the one just before it.
struct ScanProgress: Equatable {
    var current: Checklist
    var previous: Checklist?

    init?(_ all: [Checklist]) {
        guard let last = all.last else { return nil }
        current = last
        previous = all.dropLast().last
    }
}

/// Which sound an update deserves, one at a time and the most important first (web/scan.js showProgress): a low tone
/// when the user moved on before the previous Pokémon was complete, a chime when one is complete, a tick when one more
/// screen was read.
struct Signals {
    enum Sound: String, CaseIterable { case tick, chime, missed }

    private var heard: [String: Set<Checklist.Screen>] = [:]
    private var announced: Set<String> = []
    private var warned: [Checklist] = []

    /// The sound, and the previous Pokémon while it still lacks a screen.
    mutating func next(_ progress: ScanProgress) -> (sound: Sound?, missed: Checklist?) {
        let current = progress.current, key = Self.key(current)
        let missed = missedPrevious(progress)
        let fresh = current.read.subtracting(heard[key] ?? [])
        heard[key, default: []].formUnion(fresh)
        if let missed, !warned.contains(where: { Self.key($0) == Self.key(missed) }) {
            warned.append(missed)
            return (.missed, missed)
        }
        if current.complete, announced.insert(key).inserted { return (.chime, missed) }
        return (fresh.isEmpty ? nil : .tick, missed)
    }

    /// Only once the new one's CP is read (a stray screen is not a new Pokémon), and not when the user went back to
    /// one already warned about.
    private func missedPrevious(_ progress: ScanProgress) -> Checklist? {
        guard let previous = progress.previous, !previous.complete, let cp = progress.current.cp else { return nil }
        let name = progress.current.species ?? progress.current.nickname
        return warned.contains { $0.cp == cp && ($0.species ?? $0.nickname) == name } ? nil : previous
    }

    private static func key(_ pokemon: Checklist) -> String { "\(pokemon.number):\(pokemon.start)" }
}
