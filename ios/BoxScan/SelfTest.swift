#if SELFTEST
import UIKit
import WebKit

/// The app's own test in a simulator, only in a build with the SELFTEST condition, which ios/simulator-test.sh asks
/// for: the app that Xcode builds has none of it. With BOXSCAN_SELFTEST set it goes through the app the way a user
/// does, says each result in a line that begins with SELFTEST, and ends the app. "SELFTEST SHOT name" asks for a
/// picture of the screen; the app goes on when the file "shot-name" appears in its temporary folder, or after a
/// minute. Set to "start", it ends as soon as Python is ready; set to "empty", it goes through an app that came without
/// a box.
@MainActor
struct SelfTest {
    let model: ScanModel, program: Program, trial: Trial

    func runIfAsked() async {
        guard let kind = ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] else { return }
        if kind == "empty" { program.choose(.schedule) }  // before there is a page for it
        let started = await start()
        if kind == "empty" {
            await early()
            await empty(started)
        } else if kind != "start" {
            await picture("home")
            await times(started)
            await battle(started)
            await calculating(started)
            await texts()
            await limits()
            await share()
            await returning()
            await scan()
            await backup()
            await recording()
            await profiles()
            await pages()
            say("memory \(DeviceWatch.memory())MB with every tab open")
            await letters()
        }
        say("DONE")
        exit(0)
    }

    // MARK: - What it goes through

    private func start() async -> Engine.Started {
        let rows = program.rows.map(\.summary)
        while program.started == nil {
            if case .failed(let why) = program.state { fail("python: \(why)") }
            await pause(0.1)
        }
        let started = program.started!
        say("python \(started.info.python) loading \(started.loading.two) preparing \(started.preparing.two)"
            + " compiled \(started.compiled) home \(started.info.home) made-up \(started.seed.madeUp)"
            + " seed \(started.seed.box) box \(await box())")
        guard await wait(20, { program.listed }), program.rows.map(\.summary) == rows
        else { fail("the scans were listed as \(rows) before Python was ready, now as \(program.rows.map(\.summary))") }
        return started
    }

    /// The tab that was chosen while Python still started has its page now.
    private func early() async {
        let tab = program.tab(.schedule)
        guard program.part == .schedule,
              await wait(60, { await text("document.querySelector('h1')?.textContent ?? ''", in: tab) == "이벤트" })
        else { fail("the tab that was chosen while the app started stays empty") }
        program.choose(.scan)
    }

    private func times(_ started: Engine.Started, _ which: String = "") async {
        program.choose(.scan)
        program.way = [.settings, .trial]
        trial.time()
        while trial.timing { await pause(0.1) }
        say("runs " + trial.runs.map { "\($0.status):\($0.seconds.two)" }.joined(separator: " ")
            + " party \(trial.party.count) memory \(DeviceWatch.memory())MB")
        if let problem = trial.problem { fail("measure: \(problem)") }
        guard trial.runs.count == Trial.rounds, trial.runs.allSatisfy({ $0.status == 200 }), !trial.party.isEmpty
        else { fail("measure: not every run gave a party") }
        for line in trial.record.split(separator: "\n") { say("record \(line)") }
        await picture(which + "trial")
        program.way = []
    }

    /// The battle screen calculates a party by itself when its address names the boss.
    private func battle(_ started: Engine.Started, _ which: String = "") async {
        program.open(Trial.raid(started.seed))
        let tab = program.tab(.battle)
        var seen: [String: Any] = [:]
        let ready = await wait(120) {
            seen = await object("""
                (() => { const result = document.querySelector("#result"), status = document.querySelector("#status");
                return { origin: location.origin, shown: !!result && !result.hidden, address: location.href,
                status: status ? status.textContent : "", members: document.querySelectorAll("#party > *").length };
                })()
                """, in: tab)
            let status = seen["status"] as? String ?? ""
            return seen["shown"] as? Bool == true || !(status.isEmpty || status.hasPrefix("계산하고"))
        }
        say("battle origin \(seen["origin"] ?? "?") shown \(seen["shown"] ?? "?") members \(seen["members"] ?? "?")"
            + " status [\(seen["status"] ?? "?")] address \(seen["address"] ?? "?")")
        guard ready, program.part == .battle, seen["shown"] as? Bool == true, (seen["members"] as? Int ?? 0) > 0,
              seen["origin"] as? String == Pages.origin
        else { fail("the battle screen did not show a party") }
        await picture(which + "battle")
        // The party is further down the page than the first picture reaches.
        _ = await text("(() => { document.querySelector('#party').scrollIntoView({ block: 'center' }); return ''; })()",
                       in: tab)
        await picture(which + "party")

        // An address that the server moves, twice (/raids, to the profile's, to its raid page): a web view follows no
        // redirect of a scheme like this one, so each answer is a small page that goes on. The page it ends on is
        // the one that is open now, without the boss in its address.
        tab.view.load(URLRequest(url: URL(string: Pages.origin + "/raids")!))
        var arrived = ""
        _ = await wait(30) {
            arrived = await text("document.querySelector('#boss-list') && !location.search ? location.pathname : ''",
                                 in: tab)
            return !arrived.isEmpty
        }
        say("moved /raids -> \(arrived)")
        guard arrived == program.home + "raid" else { fail("a moved address did not arrive") }
    }

    /// What takes long: today's bosses, and one boss in every weather. The user sees how far it is and stops first the
    /// one that they have asked for, then the list; a press on the tab goes on with that. There is no picture between
    /// the start of a calculation and its stop: on a slow Mac that takes longer than the calculation.
    private func calculating(_ started: Engine.Started) async {
        let tab = program.tab(.battle), form = "document.querySelector('#raid-form')", first = "추천을 계산하는 중입니다"
        /// How many of today's bosses have this in the place of a party.
        func cards(_ words: String) async -> Int {
            Int(await text("""
                String([...document.querySelectorAll('.boss-card .boss-outcome')].filter(end => end.textContent.includes('\(words)')).length)
                """, in: tab)) ?? -1
        }
        /// Asks for the trial's boss in every weather and waits until the app says how far that is. Sent as with the
        /// keyboard's return key, which the browser here keeps for the names that the field suggests. On a fast Mac one
        /// calculation is over too soon, so the page asks for others at the same time: for more and more trainers.
        func ask(_ trainers: Int) async {
            _ = await text("""
                (() => {
                    const form = \(form), wanted = { species: '\(started.seed.boss)', tier: '\(started.seed.tier)' };
                    document.querySelector('#manual-open').click();
                    form.elements.species.value = wanted.species;
                    form.elements.tier.value = wanted.tier;
                    form.elements.trainers.value = '\(trainers)';
                    form.elements.compare_weather.checked = true;
                    form.elements.species.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', cancelable: true }));
                    for (const more of [1, 2, 3, 4]) fetch('api/raid/recommend', { method: 'POST',
                        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...wanted,
                            trainers: \(trainers) + more, mega: 'off', rejoin_delay_s: 10, compare_weather: true }) });
                    return '';
                })()
                """, in: tab)
            guard await wait(120, { program.work.map { $0.progress.of == 8 && $0.progress.done > 0 } == true })
            else { fail("it does not say how far the calculation is: \(program.work?.words ?? "nothing")") }
        }
        // The page is open since the moved address: opened again now, it would take the place of the one asked below. It
        // may have its whole list by now, partly calculated ahead (battle/prewarm.py): when GitHub's Mac was slow with
        // the pictures, nothing was left to wait for. So the list is asked for in a weather that nobody had it in yet.
        guard await wait(30, { await text("""
            (() => {
                const form = document.querySelector('#raids-form');
                form.elements.weather.value = 'RAINY';  // it stays empty until the page knows the weathers
                form.dispatchEvent(new Event('change'));
                return form.elements.weather.value;
            })()
            """, in: tab) == "RAINY" })
        else { fail("the list cannot be had in another weather") }
        guard await wait(60, { await cards("계산 중") > 1 && program.work?.words == first })
        else { fail("the list does not say that it is being calculated: \(program.work?.words ?? "nothing"),"
                    + " \(await cards("계산 중")) of \(await cards("")) bosses wait") }
        await ask(1)
        say("work [\(program.work?.words ?? "")]")
        program.stopWork()
        guard await wait(10, { await text("""
            String(document.querySelector('#status').textContent === '\(Calculations.oneStopped)'
                && [...\(form).querySelectorAll('button')].every(button => !button.disabled))
            """, in: tab) == "true" })
        else { fail("the page did not hear that its calculation was stopped") }
        guard await wait(30, { program.work?.words == first }) else { fail("the list is not gone on with") }
        _ = await text("(() => { document.querySelector('#manual-close').click(); return ''; })()", in: tab)
        program.stopWork()
        guard await wait(10, { await cards("계산 중") == 0 }), program.work?.stopped == true
        else { fail("the list goes on: \(await cards("계산 중")) bosses wait") }
        let left = await cards("계산하지 못함"), all = await cards("")
        // Python has stopped too: a trial waits for whatever it still calculates.
        let began = Date(), again = try? await away { Result { try Engine.shared.measure(species: started.seed.boss,
                                                                                         tier: started.seed.tier) } }.get()
        let waited = Date().timeIntervalSince(began) - (again?.runs.map(\.seconds).reduce(0, +) ?? 0)
        say("stopped: \(left) of \(all) bosses have no party; after \(waited.two) s the next calculation could begin")
        guard left > 0, again != nil, waited < 3 else { fail("the calculations were not stopped") }
        await picture("stopped")
        program.goOn()
        guard await wait(120, {
            let some = await cards(""), waiting = await cards("계산 중"), failed = await cards("계산하지 못함")
            return some == all && waiting == 0 && failed == 0
        })
        else { fail("the list was not gone on with: \(await cards("계산하지 못함")) bosses have no party") }
        guard await text("document.querySelector('#raids-form').elements.weather.value", in: tab) == "RAINY"
        else { fail("the list was gone on with in another weather than the user's") }
        await picture("bosses")
        await ask(6)
        await picture("calculating")
        guard await wait(120, { program.work == nil }) else { fail("the calculations do not end: \(program.work?.words ?? "")") }
        _ = await text("(() => { document.querySelector('#manual-close').click(); return ''; })()", in: tab)
    }

    /// The two long texts behind the settings, every paragraph of them.
    private func texts() async {
        LicencesView.allOpen = true
        program.choose(.scan)
        program.way = [.settings]
        await picture("settings")
        for (screen, file, kind) in [(Program.Screen.privacy, "privacy", "md"), (.licences, "licences", "txt")] {
            program.way = [.settings, screen]
            await pause(1.5)
            await picture(file)
            guard let page = shown else { fail("the text \(file) is not shown") }
            var steps = 0, height = 0.0, hole = 0.0
            while steps < 2000 {
                let end = page.contentSize.height + page.adjustedContentInset.bottom - page.bounds.height
                if page.contentOffset.y >= end - 1, page.contentSize.height == height { break }
                height = page.contentSize.height
                page.contentOffset.y = min(end, page.contentOffset.y + page.bounds.height * 0.8)
                steps += 1
                await pause(0.05)
                hole = max(hole, emptiest(page))
            }
            let parts = await TextPart.own(file, kind)
            say("text \(file): \(parts.count) parts, \(parts.flatMap(\.paragraphs).count) paragraphs, read to the end"
                + " in \(steps) steps, \(Int(height)) points, at most \(Int(hole)) without a letter")
            guard steps > 1, steps < 2000, parts.count > 5 else { fail("the text \(file) has no end, or is not all there") }
            guard hole < UIFontMetrics(forTextStyle: .body).scaledValue(for: 70)
            else { fail("the text \(file) has holes") }
            await picture("\(file)-end")
        }
        program.way = []
    }

    /// The page that can be scrolled on the screen now.
    private var shown: UIScrollView? {
        func all(_ view: UIView) -> [UIScrollView] {
            (view as? UIScrollView).map { [$0] } ?? view.subviews.filter { !$0.isHidden }.flatMap(all)
        }
        return UIApplication.shared.front?.view.window.map(all)?.last { $0.bounds.height > 300 }
    }

    /// The highest stretch of the screen in which the page has nothing, in points: a line that is not drawn leaves one.
    private func emptiest(_ page: UIScrollView) -> Double {
        guard let window = page.window else { return .infinity }
        let area = page.convert(page.bounds, to: window).inset(by: page.adjustedContentInset), format = UIGraphicsImageRendererFormat()
        (format.scale, format.preferredRange) = (1, .standard)
        let picture = UIGraphicsImageRenderer(size: area.size, format: format).image { _ in
            window.drawHierarchy(in: window.bounds.offsetBy(dx: -area.minX, dy: -area.minY), afterScreenUpdates: false)
        }
        guard let image = picture.cgImage, let data = image.dataProvider?.data as Data? else { return .infinity }
        var longest = 0, now = 0
        for y in 0..<image.height {
            let row = data[(data.startIndex + y * image.bytesPerRow)...].prefix((image.width - 12) * 4)  // not the scroll bar
            let empty = zip(row, row.dropFirst(4)).allSatisfy { abs(Int($0) - Int($1)) < 12 }
            now = empty ? now + 1 : 0
            longest = max(longest, now)
        }
        return Double(longest)
    }

    /// What the app does not do: go to another computer, and take more from a page than there is room for.
    private func limits() async {
        // An address that belongs to nobody. A page that could go there would wait for it.
        let outside = await answer(to: "'https://192.0.2.1/', { signal: AbortSignal.timeout(3000) }")
        say("outside \(outside)")
        guard outside.contains("TypeError") else { fail("a page can go to the internet") }
        let refused = await answer(to: "'api/raids/current/refresh', { method: 'POST' }")
        say("refresh \(refused)")
        guard refused.hasPrefix("502 "), refused.contains("받지 않습니다") else { fail("a download was not refused") }
        let large = await answer(to: "'api/raid/recommend', { method: 'POST', headers: { 'Content-Type': "
                                 + "'application/json' }, body: 'x'.repeat(\(Pages.limit) + 1) }")
        say("large \(large)")
        guard large.hasPrefix("413 ") else { fail("a body that is too large was not refused") }

        // One that is just taken: it is copied on its way from the page to Python. It is no backup, and Python says so.
        let before = DeviceWatch.memory(), peak = Peak()
        let file = await answer(to: "'api/backups/preview', { method: 'POST', headers: { 'Content-Type': "
                                + "'application/octet-stream' }, body: new Uint8Array(60 * 1024 * 1024) }")
        let most = peak.end()
        say("file of 60 MB: \(file) memory \(before) -> \(most) MB")
        guard file.hasPrefix("4"), !file.hasPrefix("413 ") else { fail("a large file did not reach Python") }
        guard most > before, most - before <= 200 else { fail("a large file is copied too often") }
    }

    /// A file that a page offers goes to the iPhone's own sheet.
    private func share() async {
        program.choose(.box)
        program.share(URL(string: Pages.origin + program.home + "api/exports/box.xlsx")!)
        guard await wait(60, { UIApplication.shared.front is UIActivityViewController }), program.work == nil
        else { fail("no sheet for a file: \(program.problem ?? "?")") }
        say("the box as a file is offered to be shared")
        await picture("share")
        UIApplication.shared.front?.dismiss(animated: false)
        guard await wait(10, { !(UIApplication.shared.front is UIActivityViewController) })
        else { fail("the sheet does not go away") }
        // A backup with the pictures of the scans could not be brought back.
        guard await text("String(document.querySelector('[name=with_scans]').closest('label').checkVisibility())",
                         in: program.tab(.box)) == "false"
        else { fail("the app offers a backup that it cannot bring back") }
    }

    /// A page is read again when something was changed elsewhere meanwhile, or when iOS has taken its memory: it is all
    /// there, and where the user had left it, be it at its top or far down.
    private func returning() async {
        let end = NSSelectorFromString("_killWebContentProcess")  // for tests only
        for part in [Part.box, .battle] {
            let tab = program.tab(part), scroll = tab.view.scrollView
            program.choose(part)
            for (share, taken) in [(nil, false), (1, false), (0.5, false), (0.5, true)] as [(Double?, Bool)] {
                guard await wait(60, { scroll.contentSize.height > 3 * scroll.bounds.height })
                else { fail("the page \(tab.page) is too short for this") }
                for _ in 0..<2 {  // the list of the box goes on when its end is seen
                    guard let share else { break }
                    guard await wait(20, {  // a page that was just read again is held for some seconds
                        let there = (scroll.contentSize.height - scroll.bounds.height) * share
                        scroll.contentOffset.y = there
                        await pause(1)
                        return abs(scroll.contentOffset.y - there) < 2
                    })
                    else { fail("the page \(tab.page) cannot be moved") }
                }
                let place = scroll.contentOffset.y
                program.choose(.scan)
                await pause(3)  // by then iOS has put the page to sleep
                if !taken {
                    tab.stale = true
                } else if tab.view.responds(to: end) {
                    tab.view.perform(end)
                    guard await wait(20, { tab.stale }) else { fail("the app has not heard that the page is gone") }
                } else {
                    say("the page's process cannot be ended here")
                    continue
                }
                program.choose(part)
                await pause(4)
                let now = scroll.contentOffset.y, hole = emptiest(scroll)
                say("read again\(taken ? " after iOS took it" : ""): \(tab.page) left at \(Int(place)), now at \(Int(now))"
                    + " of \(Int(scroll.contentSize.height)), at most \(Int(hole)) without a letter")
                guard abs(now - place) < 2, hole < 100 else { fail("the page \(tab.page) is not shown as it was left") }
            }
        }
        await picture("again")
    }

    /// The scan file that the script has put into the app's folder: it is read, one Pokémon is saved from its page,
    /// the box has it, and then the scan is deleted. The next build must leave a box with something in it alone.
    private func scan() async {
        program.choose(.scan)
        model.load()
        guard let row = program.rows.first, let file = row.file, row.waits, program.waiting == 1
        else { fail("the scan file is not in the list") }
        let all = file.manifest.pokemon.count, before = await box()
        await picture("waiting")
        program.open(row)
        let cards = "String(document.querySelectorAll('article.cand').length)"
        guard await wait(60, { await text(cards, in: program.review) == String(all) })
        else { fail("the scan's page shows \(await text(cards, in: program.review)) of \(all)") }
        // The icons of the first one's mega level are read from the picture, which the iPhone opens for Python.
        let mega = await text("document.querySelector('article.cand [name=mega_level]')?.value ?? 'none'",
                              in: program.review)
        say("mega level of the first one: \(mega)")
        guard mega == "2" else { fail("the mega level icons were not read") }
        let beyond = await text("String(\(Self.beyond))", in: program.review)
        guard beyond == "0" else { fail("the scan's page is wider than the screen by \(beyond)") }
        await picture("review")
        // The page is as the user left it after a look at another tab.
        let field = "[...document.querySelectorAll('article.cand [name=nickname]')].at(-1)"
        _ = await text("(() => { \(field).value = '잠깐'; return ''; })()", in: program.review)
        program.choose(.box)
        await pause(1.5)
        program.choose(.scan)
        await pause(1.5)
        let typed = await text("\(field).value", in: program.review)
        guard typed == "잠깐" else { fail("what was typed on the scan's page is gone: [\(typed)]") }
        _ = await text("(() => { document.querySelector('article.cand form button[type=submit]').click(); return ''; })()",
                       in: program.review)
        guard await wait(20, { await text("String(document.querySelectorAll('article.cand.saved').length)",
                                          in: program.review) == "1" })
        else { fail("the first card was not saved") }
        let after = await box()
        guard after == before + 1, await wait(10, { program.rows.first?.read?.saved == 1 })
        else { fail("the box had \(before) and has \(after)") }
        say("scan of \(all): box \(before) -> \(after), \(program.rows.first?.summary ?? "?")")
        await picture("saved")

        // The box's page was read before that: it is read again when its tab is opened.
        program.choose(.box)
        guard await wait(20, { await text("document.querySelector('#box-count').textContent", in: program.tab(.box))
            .contains(String(after)) })
        else { fail("the box's page does not count the new one") }
        await program.delete(row)
        await pause(1)  // what still looks for scans has looked
        guard program.rows.isEmpty, !FileManager.default.fileExists(atPath: file.url.path)
        else { fail("the scan was not deleted: \(program.rows.map(\.summary))") }
        say("deleted, box \(await box())")
    }

    /// The box's page makes a backup, which the script gives to an app without a box later (empty).
    private func backup() async {
        let tab = program.tab(.box), full = await box(), status = "document.querySelector('#backup-status')"
        await openBackups()
        await press("#backup-form button", in: tab)
        guard await wait(60, { await text("\(status).querySelector('a')?.download ?? ''", in: tab) != "" }),
              await text("\(status).textContent", in: tab).contains("박스 \(full)개체")
        else { fail("no backup: \(await text("\(status).textContent", in: tab))") }
        say("backup of \(full): \(await text("\(status).querySelector('a').download", in: tab))")
        await picture("backup")
        await press("#tools-close", in: tab)
    }

    private func openBackups() async {
        program.open("box#backup")
        guard await wait(30, { await text("""
            String(location.hash === '' && !!document.querySelector('#backup-form')?.checkVisibility())
            """, in: program.tab(.box)) == "true" })
        else { fail("the box's page does not open its backups") }
    }

    /// An app for others comes without a box (ios/python.sh --game). It begins with an empty one of its own, and
    /// everything works from there: a Pokémon that is typed in, a backup, a party.
    private func empty(_ started: Engine.Started) async {
        guard program.profiles.map(\.name) == ["내 박스"], await box() == 0
        else { fail("no empty box of its own: \(program.profiles.map(\.name)), \(await box())") }
        await picture("empty-home")
        await pages("empty-")

        let tab = program.tab(.box), boss = started.seed.boss
        program.choose(.box)
        await press("#add-button", in: tab)
        _ = await text("(() => { document.querySelector('.edit-form [name=species]').value = '\(boss)'; return ''; })()", in: tab)
        await press(".edit-form > .actions button", in: tab)
        guard await wait(20, { await box() == 1 }),
              await wait(20, { await text("document.querySelector('.entry-list')?.innerText ?? ''", in: tab).contains(boss) })
        else { fail("the first Pokémon was not added: \(await text("document.body.innerText", in: tab).prefix(400))") }
        say("the first Pokémon was typed into the empty box")
        await picture("empty-first")

        // The backup as the iPhone hands over a file that the user picked.
        guard let file = try? Data(contentsOf: .temporaryDirectory.appendingPathComponent("backup.zip"))
        else { fail("there is no backup to bring back") }
        await openBackups()
        _ = await text("""
            (() => {
                const bytes = Uint8Array.from(atob('\(file.base64EncodedString())'), letter => letter.charCodeAt(0));
                const picked = new DataTransfer(), input = document.querySelector('#restore-file');
                picked.items.add(new File([bytes], 'backup.zip', { type: 'application/zip' }));
                input.files = picked.files;
                input.dispatchEvent(new Event('change'));
                return '';
            })()
            """, in: tab)
        let said = "document.querySelector('#restore-preview').textContent"
        guard await wait(60, { await text(said, in: tab).contains("검사 통과") })
        else { fail("the backup is refused: \(await text(said, in: tab))") }
        await picture("empty-restore")
        await press("#restore-preview button", in: tab)
        guard await wait(60, { await text(said, in: tab).contains("복원했습니다") })
        else { fail("the backup was not brought back: \(await text(said, in: tab))") }
        await press("#tools-close", in: tab)
        let full = await box()
        say("a backup brought back: box \(full) in \(program.profiles.map(\.name))")
        guard full > 1 else { fail("the box did not get the backup") }
        await times(started, "empty-")
        await battle(started, "empty-")
    }

    /// The recording of the same two Pokémon, which the script has put into the temporary folder. The iPhone's own
    /// functions decode it and read its text here, so this is the way of a real one, but for choosing it in Photos.
    private func recording() async {
        let movie = URL.temporaryDirectory.appendingPathComponent("made-up.mov")
        guard FileManager.default.fileExists(atPath: movie.path) else { fail("there is no recording to read") }
        guard program.attention == .init(shown: true, scanning: false)
        else { fail("Python was not told that the user is here: \(String(describing: program.attention))") }
        let broken = URL.temporaryDirectory.appendingPathComponent("broken.mov")
        if let whole = try? Data(contentsOf: movie) { try? whole.prefix(whole.count * 7 / 10).write(to: broken) }
        // Whoever looks at another tab meanwhile stays there. The scan waits in the list then, with a mark on its tab.
        model.read(movie, for: program.profile)
        guard model.phase == .recording, program.part == .box, program.attention?.scanning == true
        else { fail("the recording is not read, or Python was not told: \(model.message ?? "?")") }
        guard await wait(300, { model.phase == .home && program.waiting == 1 }), program.part == .box, program.way.isEmpty
        else { fail("the end of the recording took the user away from the box, or it does not wait in the list") }
        guard program.attention?.scanning == false else { fail("Python was not told that the reading is over") }
        program.choose(.scan)
        await picture("recorded")
        guard let row = program.rows.first, let manifest = row.file?.manifest,
              let read = manifest.measured.recording
        else { fail("no scan came of the recording: \(model.message ?? "?")") }
        let measured = manifest.measured, all = manifest.pokemon.count
        say("record " + Report(manifest).text.replacingOccurrences(of: "\n", with: " / "))
        say("recording \(read.size) of \(read.length.two) s read in \(read.took?.two ?? "?") s: \(measured.textRuns)"
            + " pictures, \(measured.textFailures) not read, \(all) Pokémon, \(measured.stopped ?? "?")")
        if measured.textFailures > 0, measured.textFailures == measured.textRuns {
            say("Apple Vision cannot read here: \(measured.textError ?? "?")")  // GitHub's virtual Macs
        } else {
            let values = """
                [...document.querySelectorAll('article.cand form')].map(form => ['cp', 'max_hp', 'iv_attack', 'iv_defense',
                'iv_stamina', 'fast_move', 'mega_level'].map(name => form.querySelector(`[name=${name}]`)?.value).join(' ')).join(' | ')
                """
            let wanted = "3818 187 15 14 13 물기 2 | 3104 158 1 12 0 애교부리기 "
            program.open(row)
            guard await wait(60, { await text(values, in: program.review) == wanted })
            else { fail("the recording was read as [\(await text(values, in: program.review))]") }
        }
        let left = (try? FileManager.default.contentsOfDirectory(
            atPath: URL.applicationSupportDirectory.appendingPathComponent("scans").path)) ?? []
        guard left.isEmpty, !FileManager.default.fileExists(atPath: movie.path) else { fail("the recording is still here") }
        await program.delete(row)
        await pause(1)
        guard program.rows.isEmpty else { fail("the recording's scan was not deleted") }
        guard measured.textFailures == 0 else { return }

        // The end of this one is missing. What was read before that is kept, and the user hears of it.
        model.read(broken, for: program.profile)
        guard await wait(300, { model.phase == .home && program.rows.first?.read?.busy == false }),
              let kept = program.rows.first?.file?.manifest, kept.pokemon.first?.cp == 3818,
              let told = model.message, told.hasPrefix("영상을 끝까지 읽지 못해")
        else { fail("a broken recording: \(model.message ?? "no message"), \(program.rows.count) scans") }
        say("broken recording: \(told) [\(kept.measured.stopped ?? "?")]")
        await picture("broken")
        program.way = []
        if let row = program.rows.first { await program.delete(row) }
        model.message = nil
    }

    /// A second profile has a box of its own, and goes again.
    private func profiles() async {
        let first = program.profile, full = await box()
        await program.add("둘째")
        guard program.problem == nil, program.profiles.count == 2, program.profile != first,
              let second = program.profiles.first(where: { $0.id == program.profile })
        else { fail("no second profile: \(program.problem ?? "?")") }
        let empty = await box()
        program.choose(.scan)
        await picture("profiles")
        await program.rename(second, to: "부계정")
        let name = program.profiles.last?.name ?? "?"
        await program.remove(second)
        let left = await box()
        say("profiles: box of the second \(empty), renamed \(name), after its removal \(left)")
        guard empty == 0, name == "부계정", program.profile == first, left == full, program.rows.isEmpty
        else { fail("the profiles are mixed up") }
    }

    /// Every page of every tab opens without a problem in its script, and says something.
    private func pages(_ which: String = "") async {
        for part in Part.allCases where part != .scan {
            program.choose(part)
            let tab = program.tab(part)
            for page in part.pages {
                tab.go(page.path)
                var seen: [String: Any] = [:], before = ""
                let ready = await wait(60) {
                    seen = await object("""
                        ({ path: location.pathname, state: document.readyState, app: document.documentElement.className,
                        text: document.body.innerText, problems: (window.boxscanProblems || []).join(" | "),
                        beyond: \(Self.beyond) })
                        """, in: tab)
                    let now = seen["text"] as? String ?? "", same = now == before
                    before = now
                    await pause(0.4)
                    return same && now.count > 15 && !now.contains("불러오는 중")
                        && seen["state"] as? String == "complete" && seen["path"] as? String == program.home + page.path
                }
                let problems = seen["problems"] as? String ?? "?", beyond = seen["beyond"] as? Int ?? -1
                say("page \(page.path) letters \((seen["text"] as? String ?? "").count) shown at \(Double(tab.view.scrollView.zoomScale).two)"
                    + " beyond the screen \(beyond) problems [\(problems)]")
                guard ready, problems.isEmpty, beyond == 0, seen["app"] as? String == "in-app"
                else { fail("the page \(page.path) did not open as it should") }
                await picture(which + page.path)
            }
        }
    }

    /// The user may choose the largest letters while the app is open. The page of each tab is larger then, and no wider
    /// than the screen; and the bar above it has no title of its own while the page's heading is still in sight.
    private func letters() async {
        program.choose(.scan)
        guard let window = UIApplication.shared.front?.view.window else { fail("the app has no window") }
        window.traitOverrides.preferredContentSizeCategory = .accessibilityExtraExtraExtraLarge
        await picture("letters")
        for part in Part.allCases where part != .scan {
            let tab = program.tab(part)
            program.choose(part)
            guard await wait(20, { tab.view.scrollView.zoomScale > 1.2 })
            else { fail("the page \(tab.page) does not follow the letters") }
            await pause(1)
            let beyond = await text("String(\(Self.beyond))", in: tab)
            say("letters: \(tab.page) shown at \(Double(tab.view.scrollView.zoomScale).two), beyond the screen \(beyond),"
                + " title in the bar \(tab.scrolled)")
            guard beyond == "0", !tab.scrolled else { fail("the page \(tab.page) is not shown as it should with large letters") }
            await picture("letters-\(tab.page)")
        }
        window.traitOverrides.remove(UITraitPreferredContentSizeCategory.self)
    }

    // MARK: - Tools

    /// How much wider a page is than it was laid out for: whoever moves it up would move it sideways too.
    private static let beyond =
        "Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"

    private func say(_ words: String) { fputs("SELFTEST \(words)\n", stderr) }

    private func fail(_ why: String) -> Never {
        say("FAILED \(why)")
        exit(1)
    }

    private func pause(_ seconds: Double) async { try? await Task.sleep(for: .seconds(seconds)) }

    private func wait(_ seconds: Double, _ done: () async -> Bool) async -> Bool {
        let end = Date(timeIntervalSinceNow: seconds)
        while Date() < end {
            if await done() { return true }
            await pause(0.25)
        }
        return false
    }

    /// A picture of a simulator can take many seconds on a busy Mac, so the screen stays until it is taken.
    private func picture(_ name: String) async {
        let taken = FileManager.default.temporaryDirectory.appendingPathComponent("shot-\(name)")
        try? FileManager.default.removeItem(at: taken)
        await pause(0.8)  // what moves on the screen has come to rest
        say("SHOT \(name)")
        _ = await wait(60) { FileManager.default.fileExists(atPath: taken.path) }
    }

    private func press(_ button: String, in tab: WebTab) async {
        guard await text("(() => { document.querySelector('\(button)').click(); return 'pressed'; })()", in: tab) == "pressed"
        else { fail("there is no \(button)") }
    }

    private func text(_ script: String, in tab: WebTab) async -> String {
        (try? await tab.view.evaluateJavaScript(script)) as? String ?? ""
    }

    private func object(_ script: String, in tab: WebTab) async -> [String: Any] {
        (try? await tab.view.evaluateJavaScript(script)) as? [String: Any] ?? [:]
    }

    /// What a request of a page is answered: "200 …", with what the answer says when it is refused.
    private func answer(to request: String) async -> String {
        let ask = "try { const answer = await fetch(\(request)); return answer.status + ' ' + (await answer.json()).detail; }"
            + " catch (error) { return String(error); }"
        return (try? await program.tab(.battle).view.callAsyncJavaScript(ask, arguments: [:], in: nil,
                                                                         contentWorld: .page)) as? String ?? "?"
    }

    private func box() async -> Int {
        struct Box: Decodable, Sendable {
            struct One: Decodable, Sendable {}
            var pokemon: [One]
        }
        return (try? await program.ask(Box.self, program.home + "api/pokemon").pokemon.count) ?? -1
    }
}

/// The most memory that the app takes meanwhile. A thread of its own looks at it: the main one is busy with the file.
private final class Peak: @unchecked Sendable {
    private let lock = NSLock()
    private var most = 0, over = false

    init() {
        Thread.detachNewThread { [self] in
            while look() { usleep(1000) }
        }
    }

    private func look() -> Bool {
        let now = DeviceWatch.memory()
        return lock.withLock {
            most = max(most, now)
            return !over
        }
    }

    func end() -> Int {
        lock.withLock {
            over = true
            return most
        }
    }
}

private extension Double {
    var two: String { formatted(.number.precision(.fractionLength(2))) }
}
#endif
