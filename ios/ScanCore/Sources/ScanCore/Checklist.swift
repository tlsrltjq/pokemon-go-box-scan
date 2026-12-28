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
    /// Pictures from its time are still to be read, so what is missing here may be on them. Not in the file.
    var unread = false

    private enum CodingKeys: String, CodingKey { case number, species, nickname, cp, start, read, wanted }

    var complete: Bool { read == wanted }
    var missing: [Screen] { Screen.allCases.filter { wanted.contains($0) && !read.contains($0) } }

    /// Every Pokémon of the scan so far, in the order it was shown. `unread` are the numbers of the pictures whose text
    /// is still to be read.
    static func all(_ frames: [ScreenReading], _ appraisals: [Appraisal], unread: [Int] = []) -> [Checklist] {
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
        return groups.enumerated().map { index, group in
            let after = index > 0 ? groups[index - 1].last!.frame : 0
            let before = index + 1 < groups.count ? groups[index + 1][0].frame : Int.max
            return Checklist(group, number: index + 1, iv: ivs[index],
                             unread: unread.contains { after < $0 && $0 < before })
        }
    }

    /// The Pokémon that the newest screen seems to show after the ones in `all`. It gets its place there when one more
    /// screen says so, because a single one may be misread.
    static func newcomer(_ frames: [ScreenReading], number: Int) -> Checklist? {
        let screens = Grouping.undecided(frames)
        return screens.isEmpty ? nil : Checklist(screens, number: number, iv: false, unread: true)
    }

    private init(_ group: [ScreenReading], number: Int, iv: Bool, unread: Bool) {
        func fastest(_ moves: [ScreenReading.Move]) -> String? {
            vote(moves.filter { $0.role == .fast }.map(\.name))?.value
        }
        func hasCharged(_ moves: [ScreenReading.Move], _ fast: String?) -> Bool {
            moves.contains { $0.name != fast && ($0.role == .charged || $0.role == .unknown) }
        }
        // A name read without its power fills an empty place, as on the computer (analysis.fill_from_names).
        let moves = group.flatMap(\.moves), names = group.flatMap(\.moveNames)
        let fast = fastest(moves) ?? fastest(names)
        let charged = hasCharged(moves, fastest(moves)) || hasCharged(names, fast)
        self.number = number
        self.unread = unread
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
///
/// When the reading gets behind, older pictures are read after newer ones. They can put another Pokémon in between,
/// which gives the later ones new numbers, or show that one began earlier. So a Pokémon is known here by a second at
/// which it was seen.
struct Signals {
    enum Sound: String, CaseIterable { case tick, chime, missed }

    private var heard: [(start: Double, screen: Checklist.Screen)] = []
    private var announced: [Double] = []
    private var warned: [Checklist] = []

    /// The sound, and the previous Pokémon while it still lacks a screen.
    mutating func next(_ progress: ScanProgress) -> (sound: Sound?, missed: Checklist?) {
        let current = progress.current
        let missed = missedPrevious(progress)
        // Whatever was heard since the Pokémon on the screen began was about it.
        let known = Set(heard.filter { $0.start >= current.start }.map { $0.screen })
        let fresh = current.read.subtracting(known)
        for screen in fresh { heard.append((start: current.start, screen: screen)) }
        if let missed, !warned.contains(where: { $0.start >= missed.start && $0.start < current.start }) {
            warned.append(missed)
            return (.missed, missed)
        }
        if current.complete, !announced.contains(where: { $0 >= current.start }) {
            announced.append(current.start)
            return (.chime, missed)
        }
        return (fresh.isEmpty ? nil : .tick, missed)
    }

    /// Only once the new one's CP is read (a stray screen is not a new Pokémon) and all pictures of the one before it
    /// are, and not when the user went back to one already warned about.
    private func missedPrevious(_ progress: ScanProgress) -> Checklist? {
        guard let previous = progress.previous, !previous.complete, !previous.unread, let cp = progress.current.cp
        else { return nil }
        let name = progress.current.species ?? progress.current.nickname
        return warned.contains { $0.cp == cp && ($0.species ?? $0.nickname) == name } ? nil : previous
    }
}
