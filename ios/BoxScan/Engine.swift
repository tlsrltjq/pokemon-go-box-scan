import Foundation

/// The computer's program (boxscan/, Python) inside the app, and the data folder it works on. No socket is opened:
/// a screen's request goes to Python as a function call and the answer comes back the same way
/// (boxscan/server/phone.py). The folder begins as the seed that the app was built with (ios/python.sh), and from then
/// on it is the phone's own (ScanCore/DataFolder.swift).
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

    struct Started: Sendable {
        var info: Info
        /// What the data was made from.
        var seed: DataFolder.Seed
        var data: URL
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
        /// How many Pokémon the box has.
        var box: Int
        var party: [String]
        var detail: String?
    }

    /// How far the calculation is that a request waits for (phone.progress): part 3 of 8, say. 0 of 0: not known.
    struct Progress: Decodable, Equatable, Sendable {
        var done = 0
        var of = 0
    }

    struct Answer: Sendable {
        var status: Int
        var headers: [(String, String)]
        var body: Data

        /// What the app answers itself, in the program's way of refusing something.
        static func refused(_ status: Int, _ detail: String) -> Answer {
            let said = try? JSONSerialization.data(withJSONObject: ["detail": detail])
            return Answer(status: status, headers: [("content-type", "application/json")], body: said ?? Data())
        }

        /// Why it was refused, in the program's words.
        var refusal: String {
            let said = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
            return said?["detail"] as? String ?? "앱의 Python이 요청을 받지 못했습니다(\(status))."
        }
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
    /// The data folder; there before the first request.
    private var folder: DataFolder?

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
        let folder = DataFolder(data)
        let seed = try folder.plant(app.appendingPathComponent("seed", isDirectory: true)).seed
        self.folder = folder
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
        return Started(info: info, seed: seed, data: data, loading: loading,
                       preparing: Date().timeIntervalSince(clock), compiled: compiled)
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

    /// One request of a screen, answered by Python: a line of JSON and the body. The answer has a line feed between
    /// the two. It waits while Python works; from any thread. By its `id` it can be asked after and given up meanwhile.
    func request(method: String, target: String, headers: [(String, String)] = [], body: Data = Data(),
                 id: String = "") -> Answer {
        do {
            let head: [String: Any] = ["method": method, "target": target, "headers": headers.map { [$0.0, $0.1] },
                                       "id": id]
            let answered = try PythonHost.call("request", with: JSONSerialization.data(withJSONObject: head), body: body)
            guard let cut = answered.firstIndex(of: 0x0A),
                  let said = try JSONSerialization.jsonObject(with: Data(answered[..<cut])) as? [String: Any],
                  let status = said["status"] as? Int
            else { throw Failure("Python의 답을 읽지 못했습니다.") }
            if (200..<300).contains(status), let url = URL(string: Pages.origin + target), Place.changes(method, url) {
                folder?.changed(by: url)
            }
            let pairs = (said["headers"] as? [[String]] ?? []).filter { $0.count == 2 }.map { ($0[0], $0[1]) }
            return Answer(status: status, headers: pairs, body: Data(answered[answered.index(after: cut)...]))
        } catch {
            return .refused(500, error.localizedDescription)
        }
    }

    /// How far the request with this id is.
    func progress(of id: String) -> Progress {
        guard let asked = try? JSONSerialization.data(withJSONObject: ["id": id]),
              let told = try? PythonHost.call("progress", with: asked) else { return Progress() }
        return (try? JSONDecoder().decode(Progress.self, from: told)) ?? Progress()
    }

    /// Nobody waits any more for the request with this id: Python ends what it calculates for it.
    func giveUp(_ id: String) {
        guard let asked = try? JSONSerialization.data(withJSONObject: ["id": id]) else { return }
        _ = try? PythonHost.call("give_up", with: asked)
    }

    /// Whether the user has the app before them, and whether it reads a screen just now. What nobody has asked for
    /// (new lists, recommendations ahead) Python does only while the app is shown and does not scan. True when it does.
    @discardableResult
    func attend(shown: Bool, scanning: Bool) -> Bool {
        guard let told = try? JSONSerialization.data(withJSONObject: ["shown": shown, "scanning": scanning]),
              let answer = try? PythonHost.call("attend", with: told),
              let said = try? JSONSerialization.jsonObject(with: answer) as? [String: Any] else { return false }
        return said["at_work"] as? Bool ?? false
    }

    /// One of the program's answers as a value. When it refuses, what it says is the error.
    func ask<T: Decodable>(_ kind: T.Type, _ target: String, method: String = "GET",
                           sending: [String: String]? = nil) throws -> T {
        let body = try sending.map { try JSONSerialization.data(withJSONObject: $0) }
        let answer = request(method: method, target: target,
                             headers: body == nil ? [] : [("Content-Type", "application/json")], body: body ?? Data())
        guard (200..<300).contains(answer.status) else { throw Failure(answer.refusal) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(kind, from: answer.body)
    }

    /// Gives Python a scan file to read for that profile's box (phone.take), and gets the scan's id in the program. It
    /// answers at once and reads in the background; asked again for the same file it gives the same scan.
    func take(_ file: URL, profile: String) throws -> String {
        struct Taken: Decodable {
            var id: String?
            var detail: String?
        }
        let asked = try JSONSerialization.data(withJSONObject: ["path": file.path(percentEncoded: false),
                                                                "profile": profile])
        let taken = try JSONDecoder().decode(Taken.self, from: PythonHost.call("take", with: asked))
        guard let id = taken.id else { throw Failure(taken.detail ?? "스캔 파일을 열지 못했습니다.") }
        return id
    }

    /// Times one raid recommendation for the first profile's box, as a screen asks for one. It waits for it.
    func measure(species: String, tier: String) throws -> Timed {
        let wanted: [String: Any] = ["species": species, "tier": tier, "runs": 1]
        let asked = try JSONSerialization.data(withJSONObject: wanted)
        return try JSONDecoder().decode(Timed.self, from: PythonHost.call("measure", with: asked))
    }
}

private extension PythonHost {
    static func call(_ name: String, with input: Data) throws -> Data { try call(name, with: input, body: nil) }
}

/// Runs work that waits (Python) off the main thread, and off the few threads that Swift's own tasks share.
func away<T: Sendable>(_ work: @escaping @Sendable () -> T) async -> T {
    await withCheckedContinuation { done in
        DispatchQueue.global(qos: .userInitiated).async { done.resume(returning: work()) }
    }
}
