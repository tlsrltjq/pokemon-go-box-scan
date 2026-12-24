import Foundation

/// The computer's program (boxscan/, Python) inside the app, and the data folder it works on. No socket is opened:
/// a screen's request goes to Python as a function call and the answer comes back the same way
/// (boxscan/server/phone.py). This is the trial of docs/phone-apps.md 8.7: the data is the seed that the app was
/// built with (ios/python.sh), not yet a box that the app made itself.
final class Engine: @unchecked Sendable {
    static let shared = Engine()

    /// What Python says when it has started (phone.start).
    struct Info: Decodable, Sendable {
        var python: String
        /// Where the first profile's pages are: "/p/p-12ab34/".
        var home: String
        var profiles: Int
        var reference: String?
    }

    /// What the trial's data is (seed.json, written by harness/phone_seed.py).
    struct Seed: Decodable, Sendable {
        var madeUp: Bool
        var boss: String
        var tier: String
        var box: Int
        var reference: String

        enum CodingKeys: String, CodingKey {
            case madeUp = "made_up", boss, tier, box, reference
        }
    }

    struct Started: Sendable {
        var info: Info
        var seed: Seed
        /// Seconds until Python and the program's modules were loaded, and until the program was ready after that.
        var loading: Double
        var preparing: Double
        /// The modules that an earlier start of this install compiled were there.
        var compiled: Bool
    }

    /// One timed recommendation (phone.measure).
    struct Timed: Decodable, Sendable {
        struct Run: Decodable, Sendable {
            var seconds: Double
            var status: Int
        }

        var runs: [Run]
        var party: [String]
        var detail: String?
    }

    struct Answer: Sendable {
        var status: Int
        var headers: [(String, String)]
        var body: Data
    }

    struct Failure: LocalizedError {
        var errorDescription: String?

        init(_ text: String) {
            errorDescription = text
        }
    }

    private final class Found: @unchecked Sendable {
        var result: Result<Started, Error> = .failure(Failure("Python을 켜지 못했습니다."))
    }

    private let lock = NSLock()
    private var result: Result<Started, Error>?

    /// Starts Python, once; a later call gives the first result. It waits until Python is ready, which takes
    /// seconds: not for the main thread.
    func start() -> Result<Started, Error> {
        lock.lock()
        defer { lock.unlock() }
        if let result { return result }
        // Python takes the thread that starts it as its main one, and loading modules goes deep. So it gets a
        // thread of its own, with a stack as large as Python gives its own threads, that stays as long as the app.
        let found = Found(), done = DispatchSemaphore(value: 0)
        let thread = Thread {
            found.result = Result { try self.begin() }
            done.signal()
            while true { Thread.sleep(forTimeInterval: 3600) }
        }
        thread.name = "Python"
        thread.stackSize = 16 << 20
        thread.start()
        done.wait()
        result = found.result
        return found.result
    }

    private func begin() throws -> Started {
        let files = FileManager.default
        guard let app = Bundle.main.resourceURL else { throw Failure("앱 폴더를 찾지 못했습니다.") }
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil,
                                    create: true)
        let caches = try files.url(for: .cachesDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let data = support.appendingPathComponent("data", isDirectory: true)
        let seed = try plant(app.appendingPathComponent("seed", isDirectory: true), in: data)
        let cache = caches.appendingPathComponent("python", isDirectory: true)
        let compiled = keep(cache, of: app)

        var clock = Date()
        try PythonHost.start(home: app.appendingPathComponent("python").path,
                             code: app.appendingPathComponent("app").path, cache: cache.path,
                             console: ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] != nil)
        let loading = Date().timeIntervalSince(clock)
        clock = Date()
        let asked = try JSONSerialization.data(withJSONObject: ["data": data.path, "origin": Pages.origin])
        let info = try JSONDecoder().decode(Info.self, from: PythonHost.call("start", with: asked))
        // Only now are the compiled modules this install's: a start that was cut short begins anew next time.
        try? app.path.write(to: cache.appendingPathComponent("owner.txt"), atomically: true, encoding: .utf8)
        return Started(info: info, seed: seed, loading: loading, preparing: Date().timeIntervalSince(clock),
                       compiled: compiled)
    }

    /// The trial's data: the seed that the app carries, copied to where Python may write. An app built with
    /// another seed replaces it. When the app holds a box of its own (stage 4), this must go.
    private func plant(_ seed: URL, in data: URL) throws -> Seed {
        let files = FileManager.default
        let stamp = try Data(contentsOf: seed.appendingPathComponent("seed.json"))
        if (try? Data(contentsOf: data.appendingPathComponent("seed.json"))) != stamp {
            let partial = data.appendingPathExtension("partial")
            try? files.removeItem(at: partial)
            try files.copyItem(at: seed, to: partial)
            // What comes out of the app may be marked as not to be written; Python writes to the box's file.
            try? files.setAttributes([.posixPermissions: 0o755], ofItemAtPath: partial.path)
            let all = files.enumerator(at: partial, includingPropertiesForKeys: [.isDirectoryKey])
            while let item = all?.nextObject() as? URL {
                let folder = (try? item.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true
                try? files.setAttributes([.posixPermissions: folder ? 0o755 : 0o644], ofItemAtPath: item.path)
            }
            if files.fileExists(atPath: data.path) { try files.removeItem(at: data) }
            try files.moveItem(at: partial, to: data)
        }
        // A copy of what the app carries, so the phone's backups (iCloud, a computer) need not hold it too.
        var kept = data, values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? kept.setResourceValues(values)
        return try JSONDecoder().decode(Seed.self, from: stamp)
    }

    /// Where Python keeps the modules it has compiled, so that the next start need not compile them again. Their
    /// names hold the app's place on the phone, which changes with every install, so what an earlier install
    /// left is removed. True when this install's are there: owner.txt says whose they are, and begin() writes it
    /// once Python has started.
    private func keep(_ cache: URL, of app: URL) -> Bool {
        let files = FileManager.default, owner = cache.appendingPathComponent("owner.txt")
        if (try? String(contentsOf: owner, encoding: .utf8)) == app.path { return true }
        try? files.removeItem(at: cache)
        try? files.createDirectory(at: cache, withIntermediateDirectories: true)
        return false
    }

    /// One request of a screen, answered by Python: a line of JSON, a line feed and the body, both ways. It waits
    /// while Python works; from any thread.
    func request(method: String, target: String, headers: [(String, String)], body: Data) -> Answer {
        do {
            let head: [String: Any] = ["method": method, "target": target, "headers": headers.map { [$0.0, $0.1] }]
            var packed = try JSONSerialization.data(withJSONObject: head)
            packed.append(0x0A)
            packed.append(body)
            let answered = try PythonHost.call("request", with: packed)
            guard let cut = answered.firstIndex(of: 0x0A),
                  let said = try JSONSerialization.jsonObject(with: Data(answered[..<cut])) as? [String: Any],
                  let status = said["status"] as? Int
            else { throw Failure("Python의 답을 읽지 못했습니다.") }
            let pairs = (said["headers"] as? [[String]] ?? []).filter { $0.count == 2 }.map { ($0[0], $0[1]) }
            return Answer(status: status, headers: pairs, body: Data(answered[answered.index(after: cut)...]))
        } catch {
            let detail = try? JSONSerialization.data(withJSONObject: ["detail": error.localizedDescription])
            return Answer(status: 500, headers: [("content-type", "application/json")], body: detail ?? Data())
        }
    }

    /// Times one raid recommendation for the first profile's box, as a screen asks for one. It waits for it.
    func measure(species: String, tier: String) throws -> Timed {
        let wanted: [String: Any] = ["species": species, "tier": tier, "runs": 1]
        let asked = try JSONSerialization.data(withJSONObject: wanted)
        return try JSONDecoder().decode(Timed.self, from: PythonHost.call("measure", with: asked))
    }
}

/// Runs work that waits (Python) off the main thread, and off the few threads that Swift's own tasks share.
func away<T: Sendable>(_ work: @escaping @Sendable () -> T) async -> T {
    await withCheckedContinuation { done in
        DispatchQueue.global(qos: .userInitiated).async { done.resume(returning: work()) }
    }
}
