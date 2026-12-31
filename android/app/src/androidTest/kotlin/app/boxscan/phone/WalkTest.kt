package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.Rect
import android.net.ConnectivityManager
import android.net.TrafficStats
import android.net.Uri
import android.os.Build
import android.os.Process
import android.security.NetworkSecurityPolicy
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.Configurator
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import app.boxscan.core.Part
import app.boxscan.fixtures.Made
import com.chaquo.python.Python
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.KeyStore
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.regex.Pattern
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import kotlin.math.abs

/**
 * Through the whole app the way a user goes, with made-up content only: the times of a recommendation, a party on the
 * battle page, a file from a page, a scan that is looked at and saved, a recording that is read while another tab is
 * open, a second profile, and every page. What it finds goes to the log (`adb logcat -s BoxScan`), a picture of each
 * screen to files/test/shots. The iPhone app has the same (ios/BoxScan/SelfTest.swift). After ReadingTest, whose scan
 * file it opens.
 */
@RunWith(AndroidJUnit4::class)
class WalkTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val app = context.applicationContext as BoxScanApp
    private val device = UiDevice.getInstance(instrumentation)
    private val program get() = app.program
    private val model get() = app.model
    private val shots = File(context.filesDir, "test/shots")

    /** The app is in front, on its first screen, with nothing open over it. */
    @Before
    fun begin() {
        // The pages need a newer one than an old emulator has. Phones get theirs from the Play store.
        assumeTrue("the web view is too old for the pages", main { WebTab.ready })
        shots.mkdirs()
        // As the launcher opens it: the screen that is already there comes to the front.
        val launcher = "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
        device.executeShellCommand("am start $launcher -n ${context.packageName}/${MainActivity::class.java.name}")
        waitFor("the program", 120) { program.state !is Program.State.Starting && program.state !is Program.State.Off }
        val started = main { program.started } ?: throw AssertionError("not started: ${program.state}")
        assertTrue("the app's data is not the made-up one", started.seed.madeUp)
        main {
            program.made = null
            program.problem = null
            program.searching = false
            program.way = emptyList()
            program.choose(Part.Scan)
        }
        val here = Until.hasObject(By.pkg(context.packageName))
        if (device.wait(here, 5000) != true) {  // a slow emulator's question about one of its own apps may be over it
            device.findObject(By.res("android", "aerr_wait"))?.click()
        }
        assertTrue("the app is not in front", device.wait(here, 20_000) == true)
    }

    @Test
    fun theFirstScreen() {
        val started = program.started!!
        say(
            "Python ${started.info.python}: ${started.planting.two} + ${started.loading.two} + " +
                "${started.preparing.two} s, a box of ${box()}",
        )
        picture("home")
    }

    /** The settings' own trial: three recommendations. */
    @Test
    fun theTrialsTimes() {
        main {
            program.way = listOf(Program.Screen.Settings, Program.Screen.Trial)
            program.trial.time()
        }
        waitFor("the times", 180) { !program.trial.timing }
        val trial = program.trial
        assertEquals("${trial.problem}", List(Trial.ROUNDS) { 200 }, main { trial.runs }.map { it.status })
        assertTrue("no party", main { trial.party }.isNotEmpty())
        main { trial.record }.lines().forEach(::say)
        picture("trial")
        main { program.way = emptyList() }
    }

    /** The battle page calculates a party by itself when its address names the boss. */
    @Test
    fun aPartyOnTheBattlePage() {
        val seed = program.started!!.seed
        val began = System.nanoTime()
        val boss = "raid?species=${Uri.encode(seed.boss)}&tier=${seed.tier}"
        val tab = open(Part.Battle, boss, "document.querySelectorAll('#party > *').length > 0", 120)
        say("a party on the battle page after ${((System.nanoTime() - began) / 1e9).two} s")
        assertEquals(Part.Battle, main { program.part })
        assertEquals(Engine.ORIGIN, page(tab, "location.origin"))
        picture("battle")
        page(tab, "(() => { document.querySelector('#party').scrollIntoView({ block: 'center' }); })()")
        picture("party")

        // An address that the server moves, twice: /raids, to the profile's, to its raid page. The page that it ends on
        // is the one that is open now, without the boss in its address.
        main { tab.load(Engine.ORIGIN + "/raids") }
        waitForPage(tab, "the moved page", "!!document.querySelector('#boss-list') && !location.search")
        assertEquals(program.home + "raid", page(tab, "location.pathname"))
    }

    /** The longest calculation, one boss in every weather: the user sees how far it is, and stops it. */
    @Test
    fun aCalculationIsStopped() {
        val seed = program.started!!.seed
        val form = "document.querySelector('#raid-form')"
        val filled = listOf("weather", "tier").joinToString(" && ") { "$form.elements.$it.options.length > 1" }
        val tab = open(Part.Battle, "raid", "$form && $filled")
        page(
            tab,
            """
            (() => {
                const form = $form;
                document.querySelector('#manual-open').click();
                form.elements.species.value = ${JsonPrimitive(seed.boss)};
                form.elements.tier.value = ${JsonPrimitive(seed.tier)};
                form.elements.compare_weather.checked = true;
                form.requestSubmit(form.querySelector('button'));
            })()
            """,
        )
        val far = By.text(Pattern.compile("추천을 계산하는 중입니다 · [1-8]/8"))
        waitForScreen(far, "it does not say how far it is", 60)
        assertEquals("true", page(tab, "String($form.querySelector('button').disabled)"))
        picture("calculating")
        pressAtOnce("취소")
        val told = "document.querySelector('#status').textContent === '계산을 멈췄습니다.'"
        waitForPage(tab, "the page to hear of it", "$told && !$form.querySelector('button').disabled", 10)
        assertTrue("the bar stays", device.wait(Until.gone(By.text("취소")), 10_000) == true)
        // Python has stopped too: it is ready at once, and a trial waits for whatever it still calculates.
        val (again, seconds) = System.nanoTime().let { began ->
            app.engine.measure(seed.boss, seed.tier) to (System.nanoTime() - began) / 1e9
        }
        say("stopped; after ${(seconds - again.runs.sumOf { it.seconds }).two} s the next one could begin")
        assertTrue("it waited $seconds s", seconds < 3 * again.runs.sumOf { it.seconds } + 2)
    }

    /**
     * The user stops today's bosses, and the tab goes on with them when it is chosen again: on the page that is there,
     * for the weather and the trainers that they have chosen, and where they have it when they come from another tab.
     */
    @Test
    fun aListIsGoneOnWithAsItWasAskedFor() = withBosses {
        // Without a weather the list may have been calculated ahead by now. Nobody has had it in these yet.
        for ((weather, elsewhere) in listOf("RAINY" to false, "CLEAR" to true)) {
            val tab = asked("raid", weather)
            pressAtOnce("취소")
            waitFor("the app to hear that the list is stopped", 5) { tab.calculations.halted }
            val stopped = "${bosses("계산 중")} === 0 && ${bosses("계산하지 못함")} > 0"
            waitForPage(tab, "the list to stop", stopped, 20)
            waitFor("the bar to go", 20) { tab.calculations.seen == null }
            picture("stopped")
            page(tab, "scrollTo(0, ${if (elsewhere) 400 else 0})")
            Thread.sleep(500)
            val before = onScreen(tab, ".boss-card").first { it.second >= 0 }
            if (elsewhere) {
                main { program.choose(Part.Scan) }
                waitForPage(tab, "the page to be hidden", "document.hidden")
            }
            main { program.choose(Part.Battle) }
            waitForPage(tab, "the rest of the list", ALL_BOSSES, 240)
            assertEquals("raid $weather 3 true", page(tab, ASKED))
            waitFor("the bar to go", 20) { tab.calculations.seen == null }
            // The cards above it have a party by now, and are higher than before.
            val after = onScreen(tab, ".boss-card").firstOrNull { it.first == before.first }
            assertTrue("$before is now $after", after != null && abs(before.second - after.second) <= 2)
        }
        picture("bosses")

        // The Max Battles are not the page that the tab begins with. In the made-up box nobody is for them, which is
        // said too soon to be stopped by hand.
        val tab = asked("max", "RAINY")
        waitForPage(tab, "the list", ALL_BOSSES)
        main {
            tab.calculations.stop()
            program.choose(Part.Battle)
        }
        waitFor("the page to begin with the list again", 20) { !tab.calculations.halted }
        assertEquals("max RAINY 3 true", page(tab, ASKED))
    }

    /** One of the two pages with a list of bosses, which the user has asked for in this weather, for three trainers. */
    private fun asked(address: String, weather: String): WebTab {
        val form = "document.querySelector('#raids-form').elements"
        val tab = open(Part.Battle, address, "$form.weather.options.length > 1 && ${bosses("")} > 0")
        page(
            tab,
            """
            (() => {
                window.before = true;
                $form.weather.value = '$weather';
                $form.trainers.value = 3;
                $form.weather.dispatchEvent(new Event('change', { bubbles: true }));
            })()
            """,
        )
        return tab
    }

    /** How many of today's bosses have this in the place of a party. */
    private fun bosses(words: String) = "[...document.querySelectorAll('.boss-card .boss-outcome')]" +
        ".filter(it => it.textContent.includes('$words')).length"

    /** With bosses of today, as their source lists them. The made-up data has none. */
    private fun withBosses(work: () -> Unit) {
        val lists = File(app.engine.data, "raid-bosses")
        lists.deleteRecursively()
        val python = Python.getInstance().builtins
        val names = python.callAttr("dict")
        names.callAttr("__setitem__", "data", app.engine.data.path)
        python.callAttr("exec", BOSSES, names)
        try {
            work()
        } finally {
            lists.deleteRecursively()
        }
    }

    /** What the app does not do: fetch lists for made-up data, and take more from a page than there is room for. */
    @Test
    fun whatIsRefused() {
        val tab = open(Part.Battle, "raid", "document.querySelector('#boss-list')")
        val refresh = answer(tab, "'api/raids/current/refresh', { method: 'POST' }")
        assertTrue(refresh, refresh.startsWith("502 ") && refresh.contains("받지 않습니다"))
        val large = answer(
            tab,
            "'api/raid/recommend', { method: 'POST', headers: { 'Content-Type': 'application/json' }, " +
                "body: 'x'.repeat(64 * 1024 * 1024 + 1) }",
        )
        assertTrue(large, large.startsWith("413 "))
    }

    /** What a request of a page is answered: "200 …", with what the answer says when it is refused. */
    private fun answer(tab: WebTab, request: String): String {
        page(
            tab,
            "window.walk = null; fetch($request)" +
                ".then(async answer => { walk = answer.status + ' ' + (await answer.json()).detail; })" +
                ".catch(error => { walk = 'failed: ' + error; })",
        )
        waitForPage(tab, "an answer", "!!window.walk", 60)
        return page(tab, "walk")
    }

    /**
     * Python fetches new lists and calculates ahead by itself only while the app is on the screen, and a page knows
     * whether it is seen, also when another tab is open.
     */
    @Test
    fun whatGoesOnByItselfStopsWhenTheAppIsLeft() {
        val box = program.tab(Part.Box)
        val battle = program.tab(Part.Battle)
        main { program.choose(Part.Box) }
        waitForPage(box, "the box", "!!document.querySelector('#box-count')")
        main { program.choose(Part.Battle) }
        waitForPage(battle, "the battle page", "!!document.querySelector('#boss-list')")
        waitForPage(box, "the box to be hidden", "document.hidden")
        assertEquals("false", page(battle, "String(document.hidden)"))
        assertEquals(true, main { program.atWork })
        device.pressHome()
        waitFor("Python to hear that the app was left", 20) { program.atWork == false }
        waitForPage(battle, "the battle page to be hidden", "document.hidden")
        begin()
        waitFor("Python to hear that the app is back", 20) { program.atWork == true }
        main { program.choose(Part.Box) }
        waitForPage(box, "the box to be seen", "!document.hidden")
    }

    /** The internet is there for Python's lists. The rest of the app, Google's libraries too, trusts nobody there. */
    @Test
    fun onlyPythonFindsAnybodyOnTheInternet() {
        assertFalse(NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted)
        val usual = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        usual.init(null as KeyStore?)
        val trusted = usual.trustManagers.filterIsInstance<X509TrustManager>().map { it.acceptedIssuers.size }
        assertEquals(listOf(0), trusted)
        val python = Python.getInstance().getModule("boxscan.gamedata.download").callAttr("certificates")
        val counts = python.callAttr("cert_store_stats").asMap().mapKeys { it.key.toString() }
        val known = counts.getValue("x509_ca").toInt()
        say("Python knows $known authorities")
        assertTrue("Python trusts nobody either", known > 50)
    }

    /**
     * With made-up data nothing is fetched, so nothing at all may leave the phone. The engine of a web view would send
     * something by itself: it asks Google about the forms of a page. Its way ends within the phone now
     * (WebTab.keepOffTheInternet), but Android counts that as sent too. Only a device with a network shows more.
     */
    @Test
    fun nothingIsSentByItself() {
        assumeTrue("Android does not say what stays within the phone", Build.VERSION.SDK_INT >= 31)
        val left = { TrafficStats.getUidTxBytes(Process.myUid()) - TrafficStats.getTxBytes("lo") }
        val before = left()
        open(Part.Battle, "raid", "document.querySelectorAll('form').length > 0")
        Thread.sleep(12_000)  // it tries again every ten seconds
        val network = context.getSystemService(ConnectivityManager::class.java).activeNetwork
        val bytes = left() - before
        val where = if (network == null) "no network" else "a network"
        say("with $where: $bytes bytes more than stayed within the phone")
        assertTrue("$bytes bytes have left the phone", bytes <= 0)
    }

    /** A file that a page offers is made by the app, which asks where to put it. */
    @Test
    fun aFileThatAPageOffers() {
        val tab = open(Part.Box, "box", "document.querySelectorAll('a[download]').length > 0")
        // A backup with the pictures of scans would be too large to be handed out here, or to be taken back.
        assertEquals("true", page(tab, "document.querySelector('[name=with_scans]').closest('label').hidden"))
        page(tab, "document.querySelector('a[download]').click()")
        waitFor("the file", 60) { program.made != null || program.problem != null }
        val made = main { program.made } ?: throw AssertionError("no file: ${program.problem}")
        assertTrue("an empty file", made.length() > 0)
        say("a page's file: ${made.name}, ${made.length()} bytes")
        picture("file")
        found("다른 앱으로 보내기").click()
        // The system's window for choosing an app lies over this one.
        val system = device.wait(Until.hasObject(By.pkg(SHARING)), 15_000)
        assertTrue("no window for sharing: ${device.currentPackageName}", system == true)
        picture("share")
        device.pressBack()
        assertTrue("it does not go", device.wait(Until.gone(By.pkg(SHARING)), 10_000) == true)
    }

    /**
     * The scan file that ReadingTest left: it is read, one Pokémon is saved from its page, the box has it, and then
     * the scan is deleted.
     */
    @Test
    fun aScanIsLookedAtAndSaved() {
        val file = File(ScanFiles.folder(context).apply { mkdirs() }, "박스 스캔 2027-01-15 170000.boxscan")
        // One that a walk before this one was stopped in the middle of.
        val earlier = main { program.rows.filter { it.id == file.name } }
        if (earlier.isNotEmpty()) main { program.delete(earlier) }
        waitFor("an earlier one to go", 20) { program.rows.none { it.id == file.name } }
        forget()
        File(context.filesDir, "test/made-up.boxscan").copyTo(file, overwrite = true)
        val before = box()
        val waiting = main { program.waiting }
        main {
            model.note(file.name) { ScanModel.Note(profile = program.profile) }
            program.choose(Part.Scan)
            model.refresh()
        }
        waitFor("the scan to be read", 60) { program.rows.any { it.id == file.name && it.read?.busy == false } }
        assertEquals(waiting + 1, main { program.waiting })
        picture("waiting")
        val review = opened(file.name)
        assertEquals(VALUES, values(review))
        // The icons of the first one's mega level are read from the picture, which Android opens for Python.
        assertEquals("2", page(review, "document.querySelector('article.cand [name=mega_level]')?.value ?? 'none'"))
        picture("review")

        // The page is as the user left it after a look at another tab.
        val field = "[...document.querySelectorAll('article.cand [name=nickname]')].at(-1)"
        page(review, "(() => { $field.value = '잠깐'; })()")
        main { program.choose(Part.Box) }
        val box = program.tab(Part.Box)
        waitForPage(box, "the box", "document.querySelectorAll('#pokemon li').length > 50")
        page(box, "scrollTo(0, 2000)")
        Thread.sleep(1500)
        val seen = onScreen(box, "#pokemon li")
        main { program.choose(Part.Scan) }
        Thread.sleep(1500)
        assertEquals("잠깐", page(review, "$field.value"))

        page(review, "document.querySelector('article.cand form button[type=submit]').click()")
        waitForPage(review, "a saved card", "document.querySelectorAll('article.cand.saved').length === 1")
        assertEquals(before + 1, box())
        waitFor("the list to say so", 20) { program.rows.first { it.id == file.name }.read?.saved == 1 }
        val summary = main { program.rows.first { it.id == file.name }.summary }
        say("a scan of 2: the box had $before and has ${box()}, $summary")
        // The next start lists it so too, before Python is there.
        assertEquals(main { program.rows }, main { Program(context, app.engine, ScanModel(context)).rows })
        picture("saved")
        main { program.way = listOf(Program.Screen.Record(file.name)) }
        waitForScreen(By.text("시험 기록"), "no record")
        picture("record")

        // The box's page was read before that: it is read again when its tab is opened, and is where the user left it.
        main { program.choose(Part.Box) }
        val counted = "document.querySelector('#box-count')?.textContent.includes('${before + 1}')"
        waitForPage(box, "the box to count it", counted)
        val now = onScreenAgain(box, "#pokemon li", seen)
        assertTrue("$seen is now $now", same(seen, now))
        main { program.delete(listOf(program.rows.first { it.id == file.name })) }
        waitFor("the scan to be deleted", 20) { program.rows.none { it.id == file.name } && !file.exists() }
        assertEquals(before + 1, box())
        forget()
        assertEquals(before, box())
    }

    /** Takes the scan's Pokémon out of the box again, so that the next walk finds it as this one did. */
    private fun forget() = runBlocking {
        val scanned = program.ask(Box.serializer(), program.home + "api/pokemon").pokemon
            .filter { one -> Made.all.any { it.name == one.species && it.cp == one.cp } }
        for (one in scanned) {
            val target = "${program.home}api/pokemon/${one.id}?revision=${one.revision}"
            assertTrue(app.engine.request("DELETE", target, listOf("Origin" to Engine.ORIGIN)).good)
        }
    }

    /** A recording of the same two Pokémon. The phone's own functions decode it and read its text. */
    @Test
    fun aRecordingIsReadMeanwhile() {
        val film = File(context.cacheDir, "films/walk.mp4").apply { parentFile?.mkdirs() }
        MadeFilm.write(film)
        val waiting = main { program.waiting }
        val known = main { model.saved.map { it.id } }
        // Whoever looks at another tab meanwhile stays there. The scan waits in the list then, with a mark on its tab.
        main {
            program.choose(Part.Box)
            model.read(Uri.fromFile(film), program.profile)
        }
        assertEquals(model.message, ScanModel.Phase.Recording, main { model.phase })
        waitFor("some of the recording", 60) { model.progress.all > 0 && model.pokemon.isNotEmpty() }
        waitFor("Python to do nothing by itself meanwhile", 10) { program.atWork == false }
        main { program.choose(Part.Scan) }
        picture("reading")
        main { program.choose(Part.Box) }
        waitFor("the recording", 180) { model.phase == ScanModel.Phase.Home }
        waitFor("Python to hear that it is over", 10) { program.atWork == true }
        val saved = main { model.saved.firstOrNull { it.id !in known } }
            ?: throw AssertionError("no scan: ${model.message}")
        waitFor("the scan in the list", 60) { program.rows.any { it.id == saved.id && it.read?.busy == false } }
        assertEquals(Part.Box to waiting + 1, main { program.part to program.waiting })
        val measured = saved.manifest.measured
        val recorded = measured.recording ?: throw AssertionError("not from a recording")
        say(
            "a recording ${recorded.size} of ${recorded.length.two} s read in ${recorded.took?.two} s: " +
                "${measured.textRuns} pictures, ${measured.textFailures} not read, " +
                "${saved.manifest.pokemon.size} Pokémon",
        )
        assertEquals(measured.textError.orEmpty(), 0, measured.textFailures)
        main { program.choose(Part.Scan) }
        assertEquals(VALUES, values(opened(saved.id)))
        picture("recorded")
        val left = ScanFiles.working(context).listFiles().orEmpty().toList()
        assertEquals("something is left of it", emptyList<File>(), left)
        assertTrue("the user's recording is not touched", film.exists())
        main { program.delete(listOf(program.rows.first { it.id == saved.id })) }
        waitFor("the scan to be deleted", 20) { program.rows.none { it.id == saved.id } }
    }

    /** The scan's page with its two cards, not the one of the scan before. */
    private fun opened(scan: String): WebTab {
        main { program.open(program.rows.first { it.id == scan }) }
        waitFor("the scan's page", 60) { program.reviewed == scan && !program.review.empty }
        val id = main { program.scans.first { it.filename == scan }.id }
        val there = "location.search === '?scan=$id' && document.querySelectorAll('article.cand').length === 2"
        return program.review.also { waitForPage(it, "two cards", there) }
    }

    private fun values(tab: WebTab) = page(
        tab,
        """
        [...document.querySelectorAll('article.cand form')].map(form => ['cp', 'max_hp', 'iv_attack', 'iv_defense',
        'iv_stamina', 'fast_move'].map(name => form.querySelector(`[name=${"$"}{name}]`)?.value).join(' ')).join(' | ')
        """,
    )

    /** The phone's way back: out of a page's sheet, to the tab that a link came from, to the first tab. */
    @Test
    fun theWayBack() {
        val growth = program.tab(Part.Growth)
        main {
            program.choose(Part.Growth)
            growth.go("rankings")
        }
        val tab = open(Part.Box, "box", "document.querySelectorAll('#pokemon li button').length > 0")
        page(tab, "document.querySelector('#pokemon li button').click()")
        waitForPage(tab, "the sheet", "document.querySelector('#entry-dialog').open")
        picture("entry")
        device.pressBack()
        waitForPage(tab, "the sheet to close", "!document.querySelector('dialog[open]')")
        assertEquals(Part.Box, main { program.part })
        device.pressBack()
        waitFor("the tab before", 10) { program.part == Part.Growth && growth.page == "rankings" }
        device.pressBack()
        waitFor("the first page of that tab", 10) { program.part == Part.Growth && growth.page == "growth" }
        device.pressBack()
        waitFor("the first tab", 10) { program.part == Part.Scan }
    }

    /** A name leads to a Pokémon in the box, and to the battle page with it as the boss. */
    @Test
    fun theSearch() {
        main { program.searching = true }
        // It can be typed in without a touch. What is typed here does not go through the emulator's own keyboard, which
        // may only just be starting.
        waitForScreen(By.clazz("android.widget.EditText").focused(true), "no field to type in").text = "16"
        waitForScreen(By.textStartsWith("가상몬16"), "nothing is found")
        picture("search")
        device.pressBack()  // the keyboard, then the search
        Thread.sleep(700)
        if (main { program.searching }) device.pressBack()
        waitFor("the search to close", 10) { !program.searching }
    }

    /** What the app does with what it sees can be read in the app: a store asks for that. */
    @Test
    fun thePrivacyPolicy() {
        main { program.way = listOf(Program.Screen.Settings) }
        waitForScreen(By.text("스캔하는 동안"), "no settings")
        goTo(Program.Screen.Privacy, By.text("개인정보처리방침"))
        waitForScreen(By.text("박스 스캔 개인정보처리방침"), "no text")
        picture("privacy")
        lower(By.text("문의"))
        repeat(2) { device.pressBack() }
        waitFor("the first screen", 10) { program.way.isEmpty() }
    }

    /** Everybody whose work is in the app is named, and the long list can be read to its end. */
    @Test
    fun theLicences() {
        main { program.way = listOf(Program.Screen.Settings, Program.Screen.Licences) }
        waitForScreen(By.textStartsWith("- Python 3.12"), "no list")
        waitForScreen(By.text("게임 데이터"), "not where the data is from")
        lower(By.text("Python 3.12")).click()
        lower(By.textStartsWith("A. HISTORY OF THE SOFTWARE"))
        picture("licences")
        device.findObject(By.text("Python 3.12")).click()
        lower(By.text("구글 라이브러리 안에 든 오픈소스"))
        repeat(15) { swipe(5) }
        assertTrue("the app is gone", device.hasObject(By.text("오픈소스와 데이터 출처")))
        repeat(2) { device.pressBack() }
        waitFor("the first screen", 10) { program.way.isEmpty() }
    }

    /** A second profile has a box of its own, and goes again. Its pages begin at their top, wherever the others are. */
    @Test
    fun aSecondProfile() {
        val first = main { program.profile }
        val full = box()
        val count = main { program.profiles.size }
        val some = "document.querySelectorAll('#pokemon li').length > 50"
        val tab = open(Part.Box, "box", some)
        page(tab, "scrollTo(0, 2000)")
        main { program.choose(Part.Scan) }
        waitForPage(tab, "the box to be hidden", "document.hidden && scrollY > 1000")
        main { program.add("둘째") }
        waitFor("a second profile", 20) { program.profiles.size == count + 1 && program.profile != first }
        assertEquals(0, box())
        waitForPage(tab, "the other box", "location.pathname === '${program.home}box' && $WHOLE")
        picture("profiles")
        val second = main { program.profiles.first { it.id == program.profile } }
        main { program.rename(second, "부계정") }
        waitFor("its new name", 20) { program.profiles.any { it.id == second.id && it.name == "부계정" } }
        main { program.remove(second) }
        waitFor("its end", 20) { program.profiles.size == count && program.profile == first }
        assertEquals(null, main { program.problem })
        assertEquals(full, box())
        main { program.choose(Part.Box) }
        waitForPage(tab, "the first box", "location.pathname === '${program.home}box' && $some")
        Thread.sleep(500)
        assertEquals("0", page(tab, "scrollY"))
    }

    /** Every page of every tab opens without a problem in its script, and says something. */
    @Test
    fun everyPageOpens() {
        for (part in Part.entries - Part.Scan) for (page in part.pages) {
            val tab = open(part, page.path, "location.pathname === '${program.home}${page.path}'")
            val letters = settled(tab)
            assertEquals("in-app", page(tab, "document.documentElement.className"))
            assertEquals(page.path, emptyList<String>(), main { tab.problems.toList() })
            say("page ${page.path}: $letters letters")
            picture(page.path.ifEmpty { "start" })
        }
        say("memory ${DeviceWatch.memory()} MB with every tab open")
    }

    /** Waits until the page's words do not change any more, and counts their letters. */
    private fun settled(tab: WebTab): Int {
        var before = ""
        repeat(200) {
            val now = page(tab, "document.body?.innerText")
            if (now == before && now.length > 15 && "불러오는 중" !in now) return now.length
            before = now
            Thread.sleep(300)
        }
        throw AssertionError("${tab.address} does not come to rest: ${before.take(600)}")
    }

    /** Android takes the pages' process away when it needs the memory, for the game, say: they come back. */
    @Test
    fun aPageThatAndroidTookAwayComesBack() {
        val tab = open(Part.Box, "box", "document.querySelector('#box-count')")
        page(tab, "window.walk = 'before'")
        main { tab.crash() }
        waitForPage(tab, "the box again", "!!document.querySelector('#box-count') && !window.walk", 60)
        waitFor("the page to be seen", 20) { !tab.empty }
    }

    /**
     * Whoever was far down a page has the same rows on the screen when it was read again: after something was saved on
     * another tab, after Android took the pages' memory, and after both.
     */
    @Test
    fun aPageIsReadAgainWhereItWas() = withBosses {
        forget()
        val lost = mutableListOf<String>()
        for ((part, row, there) in listOf(
            Triple(Part.Box, "#pokemon li", "document.querySelector('#pokemon li')"),
            Triple(Part.Battle, ".boss-card", ALL_BOSSES),
        )) {
            val tab = open(part, part.pages[0].path, there, 240)
            for ((end, taken, saved) in listOf(
                Triple(true, false, true), Triple(false, false, true),
                Triple(false, true, false), Triple(false, true, true),
            )) {
                page(tab, "window.pushes = 0")
                // The box draws more of its rows when the end of those that are there comes near.
                val all = if (part == Part.Box) box() else 1
                val drawn = "document.querySelectorAll('$row').length >= $all"
                waitForPage(tab, "all the rows", "(scrollTo(0, document.body.scrollHeight), $drawn)")
                waitFor("the bar to go", 20) { tab.calculations.seen == null }
                // Not quite the end: without that bar, and while the scan tab is open, a page has a little more room,
                // and the browser moves one that ends there.
                val down = page(tab, "(scrollTo(0, scrollY ${if (end) "- 80" else "/ 2"}), Math.round(scrollY))")
                Thread.sleep(500)
                // Nobody touched the page since the last time, but it does not go back there.
                assertEquals("the page does not stay where it was moved", down, page(tab, "Math.round(scrollY)"))
                val before = onScreen(tab, row)
                assertTrue("no row is on the screen", before.isNotEmpty())
                page(tab, "window.before = true")
                main { program.choose(Part.Scan) }
                waitForPage(tab, "the page to be hidden", "document.hidden")
                if (taken) {
                    main { tab.crash() }
                    waitFor("the pages' process to end", 20) { tab.empty }  // it does not answer any more
                    waitForPage(tab, "the page, after it was taken away", "!window.before && $WHOLE")
                    page(tab, "window.before = $saved")
                }
                if (saved) saveElsewhere()
                main { program.choose(part) }
                waitForPage(tab, "a new page", "!window.before", 240)
                page(tab, PUSHED)
                waitForPage(tab, "the page, read again", there, 240)
                val after = onScreenAgain(tab, row, before)
                val words = "${tab.page} ${if (end) "end" else "middle"}, taken away: $taken, saved: $saved: " +
                    "${before.size} rows from ${before.first()}, now ${after.size} from ${after.firstOrNull()}"
                say(words)
                if (!same(before, after)) lost += words
            }
        }
        forget()
        assertEquals(emptyList<String>(), lost)
    }

    /** The rows on the screen, each with its height there. */
    private fun onScreen(tab: WebTab, row: String): List<Pair<String, Int>> = page(
        tab,
        """
        [...document.querySelectorAll('$row')].map(row => [row.id, row.getBoundingClientRect()])
            .filter(([, place]) => place.bottom > 0 && place.top < innerHeight)
            .map(([id, place]) => `${"$"}{id} ${"$"}{Math.round(place.top)}`).join('\n')
        """,
    ).lines().filter { it.isNotEmpty() }.map { it.substringBeforeLast(' ') to it.substringAfterLast(' ').toInt() }

    /** The rows on the screen after the page had some time to come to those before, and a second to stay there. */
    private fun onScreenAgain(tab: WebTab, row: String, before: List<Pair<String, Int>>): List<Pair<String, Int>> {
        val late = System.nanoTime() + 10_000_000_000
        while (System.nanoTime() < late && !same(before, onScreen(tab, row))) Thread.sleep(150)
        Thread.sleep(1000)
        return onScreen(tab, row)
    }

    private fun same(before: List<Pair<String, Int>>, after: List<Pair<String, Int>>) =
        before.map { it.first } == after.map { it.first } &&
            before.zip(after).all { (one, other) -> abs(one.second - other.second) <= 2 }

    /** A page on another tab saves a Pokémon, as a scan's does. `forget` takes it out of the box again. */
    private fun saveElsewhere() {
        val one = Made.all[0]
        val tab = open(Part.Growth, "growth", "document.querySelector('main')")
        val said = answer(
            tab,
            "'api/pokemon', { method: 'POST', headers: { 'Content-Type': 'application/json' }, " +
                "body: JSON.stringify({ values: { species: '${one.name}', cp: ${one.cp} } }) }",
        )
        assertTrue(said, said.startsWith("201 "))
    }

    // Tools

    private fun say(words: String) = Log.i("BoxScan", "WalkTest: $words")

    private val Double.two: String get() = String.format(Locale.ROOT, "%.2f", this)

    private fun <T> main(work: () -> T): T {
        val done = CompletableFuture<Result<T>>()
        instrumentation.runOnMainSync { done.complete(runCatching(work)) }
        return done.get().getOrThrow()
    }

    private fun waitFor(what: String, seconds: Int, done: () -> Boolean) {
        val end = System.nanoTime() + seconds * 1_000_000_000L
        while (System.nanoTime() < end) {
            if (main(done)) return
            Thread.sleep(100)
        }
        picture("late")
        val here = "${program.part} ${program.way}, ${program.problem}, ${model.message}"
        throw AssertionError("waited $seconds s for $what: $here")
    }

    /**
     * Opens a page as a link does, and waits until its scripts have run and `there` is true on it. Until it comes, the
     * page before it in the tab still answers, and may be the same one: what a test does on that is lost.
     */
    private fun open(part: Part, address: String, there: String, seconds: Int = 60): WebTab {
        val tab = program.tab(part)
        // One may be on its way already: the box begins with the app.
        if (main { tab.address } != null) waitForPage(tab, "the page before", "$WHOLE && location.host")
        page(tab, "window.before = true")
        main { program.open(address) }
        waitForPage(tab, address, "!window.before && $WHOLE && $there", seconds)
        return tab
    }

    private fun waitForPage(tab: WebTab, what: String, script: String, seconds: Int = 60) {
        val end = System.nanoTime() + seconds * 1_000_000_000L
        while (System.nanoTime() < end) {
            if (page(tab, "String(!!($script))") == "true") return
            Thread.sleep(150)
        }
        picture("late")
        val words = page(tab, "document.body?.innerText.slice(0, 600)")
        throw AssertionError("waited $seconds s for $what on ${tab.address}: $words ${tab.problems}")
    }

    /** What a script on the page comes to; empty when there is no page or the script failed. */
    private fun page(tab: WebTab, script: String): String {
        val answer = CompletableFuture<String?>()
        main { tab.evaluate(script) { answer.complete(it) } }
        val said = runCatching { answer.get(30, TimeUnit.SECONDS) }.getOrNull() ?: return ""
        return (Json.parseToJsonElement(said) as? JsonPrimitive)?.contentOrNull.orEmpty()
    }

    @Serializable
    private class Box(val pokemon: List<One>) {
        @Serializable
        class One(val id: String, val revision: Int, val species: String, val cp: Int? = null)
    }

    private fun box(): Int = runBlocking { program.ask(Box.serializer(), program.home + "api/pokemon").pokemon.size }

    private fun found(text: String) = waitForScreen(By.text(text), "no “$text”", 15)

    /** Waits until this is on the screen. */
    private fun waitForScreen(what: BySelector, problem: String, seconds: Int = 10): UiObject2 =
        device.wait(Until.findObject(what), seconds * 1000L) ?: missing(problem)

    /** Fails with where the app says that it is, and with what the tools see: they can miss what the user has seen. */
    private fun missing(problem: String): Nothing {
        picture("late")
        val here = main { "${program.part} ${program.way}, searching: ${program.searching}" }
        throw AssertionError("$problem. The app is at $here. On the screen: ${device.words}")
    }

    /**
     * Presses what is on the screen only while something is calculated. To find it and to press it the tools wait each
     * time, for up to 10 s, until nothing has changed on the screen for half a second. A page that is being calculated
     * changes more often, and by then it may be ready.
     */
    private fun pressAtOnce(text: String) {
        val tools = Configurator.getInstance()
        val before = tools.waitForIdleTimeout
        tools.setWaitForIdleTimeout(0)
        try {
            found(text).click()
        } finally {
            tools.setWaitForIdleTimeout(before)
        }
    }

    /** One swipe up over the list on the screen, in steps of 5 ms: with few of them the list runs on by itself. */
    private fun swipe(steps: Int) {
        val (across, high) = device.displayWidth / 2 to device.displayHeight
        device.swipe(across, high * 3 / 4, across, high / 4, steps)
        device.waitForIdle()
    }

    /**
     * Swipes until this is on the screen and rests there. The tools take a screen that the app draws itself for resting
     * at once: Compose does not tell them of its changes. A touch only stops a list that still runs on.
     */
    private fun lower(what: BySelector): UiObject2 {
        var before: Rect? = null
        repeat(40) {
            val there: UiObject2? = device.wait(Until.findObject(what), 1_000)
            val place = there?.let { runCatching { it.visibleBounds }.getOrNull() }  // null when it is gone again
            if (there != null && place != null && place == before) return there
            before = place
            if (there == null) swipe(150) else Thread.sleep(300)
        }
        missing("$what does not come to rest on the screen")
    }

    /** Presses this, further down, until the app is on that screen. It says how many touches that took. */
    private fun goTo(screen: Program.Screen, what: BySelector) {
        for (time in 1..3) {
            lower(what).click()
            val late = System.nanoTime() + 3_000_000_000
            while (System.nanoTime() < late) {
                if (main { program.way.lastOrNull() } == screen) {
                    say("$screen after touch $time")
                    return
                }
                Thread.sleep(100)
            }
        }
        missing("$what does not lead to $screen")
    }

    private fun picture(name: String) {
        Thread.sleep(700)  // what moves on the screen has come to rest
        val shot = instrumentation.uiAutomation.takeScreenshot() ?: return
        File(shots, "$name.png").outputStream().use { shot.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private companion object {
        val SHARING: Pattern = Pattern.compile("(com\\.(google\\.)?android\\.intentresolver)|android")
        const val WHOLE = "document.readyState === 'complete'"
        const val VALUES = "3818 187 15 14 13 물기 | 3104 158 1 12 0 애교부리기"

        /** Every boss of the list has its party, or the word that nobody in the box is for it. */
        const val ALL_BOSSES = "document.querySelector('.boss-card') && ![...document.querySelectorAll(" +
            "'.boss-card .boss-outcome')].some(it => /계산 중|계산하지 못함/.test(it.textContent))"

        /**
         * Three times something above the user's place grows just when the page hears that it was moved, as the line
         * does that says how many bosses are calculated. The browser moves the page by itself then.
         */
        const val PUSHED = """
            window.pushes = 3;
            addEventListener("scroll", () => {
                if (pushes-- > 0) document.querySelector("main").insertAdjacentHTML("afterbegin", "<p>…</p>");
            }, true);
        """

        /** Which page with bosses that is, what the user has chosen on it, and whether it is still the same one. */
        const val ASKED = "[location.pathname.split('/').at(-1), " +
            "...['weather', 'trainers'].map(it => document.querySelector('#raids-form').elements[it].value), " +
            "window.before].join(' ')"

        const val BOSSES = """
import json, pathlib
from boxscan.battle import bosses
def made(*numbers):
    return [{"id": f"MADE{number}", "names": {"Korean": f"가상몬{number}"}} for number in numbers]
lists = {"raidboss.json": {"lvl5": made(150, 147, 144), "lvl3": made(149, 146, 143), "lvl1": made(148, 145, 142)},
         "maxbattles.json": {"tier_5": made(141), "tier_3": made(140)}}
bosses.update(pathlib.Path(data), fetch=lambda url: json.dumps({"currentList": lists[url.rsplit("/", 1)[1]]}).encode())
"""
    }
}
