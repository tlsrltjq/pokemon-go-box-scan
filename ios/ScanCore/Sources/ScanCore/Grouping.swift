import Foundation

/// The value read most often; the one read first wins a tie, as Python's Counter.most_common does.
func vote<Value: Hashable>(_ values: [Value]) -> (value: Value, votes: Int)? {
    var counts: [Value: Int] = [:]
    var order: [Value] = []
    for value in values {
        if counts[value] == nil { order.append(value) }
        counts[value, default: 0] += 1
    }
    var best: (value: Value, votes: Int)?
    for value in order where counts[value]! > (best?.votes ?? 0) { best = (value, counts[value]!) }
    return best
}

/// Saved screens in time order, split into one group per Pokémon (boxscan/scan/grouping.py).
enum Grouping {
    static func groups(_ frames: [ScreenReading]) -> [[ScreenReading]] {
        var groups: [[ScreenReading]] = []
        for (index, frame) in frames.enumerated() {
            if let current = groups.last,
               !(conflicts(current, frame) && confirmed(current, frames[(index + 1)...]) == true) {
                groups[groups.count - 1].append(frame)
            } else {
                groups.append([frame])
            }
        }
        return groups
    }

    /// The last screens, from one on that seems to show another Pokémon than the group they are in, as long as no
    /// later one says whether it was only misread. Empty when all is decided.
    static func undecided(_ frames: [ScreenReading]) -> [ScreenReading] {
        guard let group = groups(frames).last else { return [] }
        for index in max(1, group.lastIndex(where: decides) ?? 1)..<max(1, group.count) {
            let before = Array(group[..<index])
            if conflicts(before, group[index]), confirmed(before, group[(index + 1)...]) == nil {
                return Array(group[index...])
            }
        }
        return []
    }

    private static func decides(_ frame: ScreenReading) -> Bool {
        frame.cp != nil || frame.maxHP != nil || frame.species != nil || frame.code != nil
    }

    /// Whether the next screen with a value conflicts with the group too; one stray reading starts no new Pokémon.
    /// Nil when no such screen has come yet.
    private static func confirmed(_ group: [ScreenReading], _ following: ArraySlice<ScreenReading>) -> Bool? {
        for frame in following {
            if decides(frame) { return conflicts(group, frame) }
            guard let fast = frame.fast else { continue }
            if conflicts(group, frame) { return true }
            if vote(group.compactMap(\.fast))?.value == fast { return false }
        }
        return nil
    }

    private static func conflicts(_ group: [ScreenReading], _ frame: ScreenReading) -> Bool {
        if let cp = frame.cp, let seen = vote(group.compactMap(\.cp)), seen.votes >= 2, cp != seen.value,
           !croppedCP(cp, seen.value) { return true }
        if let hp = frame.maxHP, let seen = vote(group.compactMap(\.maxHP)), seen.votes >= 2, hp != seen.value {
            return true
        }
        if let fast = frame.fast, let seen = vote(group.compactMap(\.fast)), seen.votes >= 2, fast != seen.value,
           similarity(fast, seen.value) < 0.75 { return true }
        // The computer puts a misread species right with the list of all species before it groups the screens
        // (analysis.correct_species_names). There is no such list here.
        return isNew(frame.species, group.compactMap(\.species), same: sameName)
            || isNew(frame.code, group.compactMap(\.code), same: ==)
    }

    private static func isNew(_ value: String?, _ seen: [String], same: (String, String) -> Bool) -> Bool {
        guard let value, !value.isEmpty, !seen.isEmpty, !seen.contains(value) else { return false }
        return !Set(seen).contains { same(value, $0) }
    }

    /// One CP is the other with its last digit cut off (2787 read as 278 behind the Pokémon).
    static func croppedCP(_ a: Int, _ b: Int) -> Bool {
        let (short, long) = String(a).count <= String(b).count ? (String(a), String(b)) : (String(b), String(a))
        return long.count == short.count + 1 && long.hasPrefix(short)
    }

    /// The CP vote, leaving out readings that are another reading with its last digit cut off.
    static func cp(_ group: [ScreenReading]) -> Int? {
        let values = group.compactMap(\.cp)
        let whole = values.filter { value in
            !values.contains { croppedCP(value, $0) && String($0).count > String(value).count }
        }
        return vote(whole.isEmpty ? values : whole)?.value
    }
}
