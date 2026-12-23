import AVFoundation

/// The web page's three sounds (web/scan.js) over the game's own, and one for a scan that ended by itself. They are
/// made here, so there are no sound files.
final class Sounds {
    enum Tone: CaseIterable { case tick, chime, missed, ended }

    private struct Note { var frequency, delay, length, volume: Double, soft: Bool }

    private static func notes(_ tone: Tone) -> [Note] {
        switch tone {
        case .tick:
            [Note(frequency: 1760, delay: 0, length: 0.06, volume: 0.24, soft: true)]
        case .chime:
            [Note(frequency: 880, delay: 0, length: 0.25, volume: 0.5, soft: true),
             Note(frequency: 1320, delay: 0.16, length: 0.25, volume: 0.5, soft: true)]
        case .missed:
            [Note(frequency: 440, delay: 0, length: 0.3, volume: 0.6, soft: false),
             Note(frequency: 330, delay: 0.32, length: 0.3, volume: 0.6, soft: false),
             Note(frequency: 262, delay: 0.64, length: 0.45, volume: 0.6, soft: false)]
        case .ended:
            [Note(frequency: 523, delay: 0, length: 0.18, volume: 0.6, soft: true),
             Note(frequency: 523, delay: 0.26, length: 0.18, volume: 0.6, soft: true),
             Note(frequency: 392, delay: 0.52, length: 0.5, volume: 0.6, soft: true)]
        }
    }

    private var players: [Tone: AVAudioPlayer] = [:]
    private var ending: DispatchWorkItem?

    /// Also what lets the small window open: it is a video to the system.
    func begin() throws {
        ending?.cancel()
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playback, mode: .default, options: [.mixWithOthers])
        try session.setActive(true)
        for tone in Tone.allCases where players[tone] == nil {
            let player = try AVAudioPlayer(data: Self.wave(Self.notes(tone)))
            player.prepareToPlay()
            players[tone] = player
        }
    }

    func play(_ tone: Tone) {
        guard let player = players[tone] else { return }
        player.currentTime = 0
        if !player.play() {  // a call or an alarm took the sound away
            try? AVAudioSession.sharedInstance().setActive(true)
            player.play()
        }
    }

    /// Lets the sound that is playing finish first.
    func end() {
        let rest = players.values.filter(\.isPlaying).map { $0.duration - $0.currentTime }.max() ?? 0
        let ending = DispatchWorkItem {
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
        self.ending = ending
        DispatchQueue.main.asyncAfter(deadline: .now() + rest, execute: ending)
    }

    /// A WAV file in memory: 44,100 samples a second, one channel, 16 bits.
    private static func wave(_ notes: [Note]) -> Data {
        let rate = 44_100.0
        let seconds = notes.map { $0.delay + $0.length }.max()! + 0.05
        var samples = [Double](repeating: 0, count: Int(seconds * rate))
        for note in notes {
            for i in 0..<Int(note.length * rate) {
                let time = Double(i) / rate, turn = (time * note.frequency).truncatingRemainder(dividingBy: 1)
                let wave = note.soft ? sin(2 * .pi * turn) : 4 * abs(turn - 0.5) - 1
                let low = 0.0001, rise = 0.02
                let level = time < rise ? low * pow(note.volume / low, time / rise)
                    : note.volume * pow(low / note.volume, (time - rise) / (note.length - rise))
                samples[Int(note.delay * rate) + i] += wave * level
            }
        }
        func number(_ value: Int, _ count: Int) -> Data { ScanFile.bytes(value, count) }
        let size = samples.count * 2
        var data = ScanFile.joined(Data("RIFF".utf8), number(36 + size, 4), Data("WAVEfmt ".utf8), number(16, 4),
                                   number(1, 2), number(1, 2), number(Int(rate), 4), number(Int(rate) * 2, 4),
                                   number(2, 2), number(16, 2), Data("data".utf8), number(size, 4))
        for sample in samples { data.append(number(Int(max(-1, min(1, sample)) * 32_767), 2)) }
        return data
    }
}
