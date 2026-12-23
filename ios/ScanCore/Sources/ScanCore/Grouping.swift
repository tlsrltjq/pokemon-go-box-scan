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
               !(conflicts(current, frame) && confirmed(current, frames[(index + 1)...])) {
                groups[groups.count - 1].append(frame)
            } else {
                groups.append([frame])
            }
        }
        return groups
    }

    /// Whether the next screen with a value conflicts with the group too; one stray reading starts no new Pokémon.
    private static func confirmed(_ group: [ScreenReading], _ following: ArraySlice<ScreenReading>) -> Bool {
        for frame in following {
            if frame.cp != nil || frame.maxHP != nil || frame.species != nil || frame.code != nil {
                return conflicts(group, frame)
            }
            guard let fast = frame.fast else { continue }
            if conflicts(group, frame) { return true }
            if vote(group.compactMap(\.fast))?.value == fast { return false }
        }
        return false
    }

    private static func conflicts(_ group: [ScreenReading], _ frame: ScreenReading) -> Bool {
        if let cp = frame.cp, let seen = vote(group.compactMap(\.cp)), seen.votes >= 2, cp != seen.value,
           !croppedCP(cp, seen.value) { return true }
        if let hp = frame.maxHP, let seen = vote(group.compactMap(\.maxHP)), seen.votes >= 2, hp != seen.value {
            return true
        }
        if let fast = frame.fast, let seen = vote(group.compactMap(\.fast)), seen.votes >= 2, fast != seen.value,
           similarity(fast, seen.value) < 0.75 { return true }
        for key in [\ScreenReading.species, \ScreenReading.code] {
            let seen = Set(group.compactMap { $0[keyPath: key] })
            if let value = frame[keyPath: key], !value.isEmpty, !seen.isEmpty, !seen.contains(value) { return true }
        }
        return false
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
