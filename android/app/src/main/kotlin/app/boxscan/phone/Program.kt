package app.boxscan.phone

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import app.boxscan.core.Part
import app.boxscan.core.Place
import app.boxscan.core.described
import app.boxscan.core.quietly
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.io.IOException
import java.time.Instant
import java.util.UUID

/** What only the activity can do: it opens the phone's own windows. */
interface Doors {
    /** Begins a scan with the window for choosing what to share. */
    fun startScan()

    /** The phone's settings for the window over the game. */
    fun allowWindow()

    /** The phone's pictures, to choose a recording that is to be read. */
    fun chooseRecording()

    /** The phone's file picker. Null when the user closed it. */
    fun chooseFile(chosen: (Uri?) -> Unit)

    /** Hands a file to another app, or puts it where the user says. */
    fun send(file: File)
    fun save(file: File)
    fun openOutside(address: Uri)
}

/** Something that a page asks the user (alert, confirm, prompt). `answered` is called once: null is a no. */
class Question(
    val message: String,
    /** What a text field begins with; null when there is none. */
    val text: String? = null,
    val cancel: Boolean = true,
    private val answered: (String?) -> Unit,
) {
    private var open = true

    fun answer(text: String?) {
        if (open) answered(text)
        open = false
    }
}

/**
 * The program inside the app as the screens see it: whether it is ready, whose box is shown, what it has read of the
 * scans, and which screen is open. Its pages are the web app's, one web view per tab (WebTab.kt). Everything here
 * happens on the main thread; the values that the screens show are Compose state.
 */
class Program(private val context: Context, val engine: Engine, val model: ScanModel) {
    sealed interface State {
        data object Off : State
        data object Starting : State
        class On(val started: Engine.Started) : State
        class Failed(val why: String) : State
    }

    /** Whose box it is: a game account's (boxscan/box/profiles.py). A name on this phone, not a login. */
    @Serializable
    data class Profile(val id: String, val name: String, val color: String)

    @Serializable
    private class Profiles(val profiles: List<Profile>)

    /** A scan that the program has taken in (api/scans). */
    @Serializable
    data class Scan(
        val id: String,
        /** The scan file's name. */
        val filename: String,
        @SerialName("created_at") val createdAt: Double,
        val status: String,
        @SerialName("analysis_status") val analysisStatus: String? = null,
        /** How many Pokémon were read, and how many of them are saved to the box. */
        val individuals: Int? = null,
        val saved: Int,
        val busy: Boolean,
    ) {
        val failed: Boolean get() = status == "failed" || analysisStatus == "failed"
    }

    @Serializable
    private class Scans(val scans: List<Scan>)

    /** A screen over the first one of the scan tab. A scan goes by the name of its file. */
    sealed interface Screen {
        data class Review(val name: String) : Screen
        data class Record(val name: String) : Screen
        data object Settings : Screen
        data object Trial : Screen
        data object Licences : Screen
        data object Privacy : Screen
    }

    private val settings = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    var state by mutableStateOf<State>(State.Off)
        private set
    var profiles by mutableStateOf<List<Profile>>(emptyList())
        private set
    private var chosenProfile by mutableStateOf(settings.getString("profile", null).orEmpty())

    /** The id of the profile whose box is shown. Until the program has started, of the one that was shown last. */
    var profile: String
        get() = chosenProfile
        private set(value) {
            chosenProfile = value
            settings.edit().putString("profile", value).apply()
        }

    /** What the program said last of each profile's scans, when it was reading none of them. */
    private var said = runCatching { Json.decodeFromString(SCANS, settings.getString("listed", null).orEmpty()) }
        .getOrDefault(emptyMap())

    /** The scans that the program has taken in for the shown profile. Until it says so, what it said last. */
    var scans by mutableStateOf(said[profile].orEmpty())
        private set
    var part by mutableStateOf(Part.Scan)
        private set

    /** The screens over the first one of the scan tab; the last one is seen. */
    var way by mutableStateOf<List<Screen>>(emptyList())
    var searching by mutableStateOf(false)

    /** A picture that a scan was read from, shown over everything. */
    var picture by mutableStateOf<Bitmap?>(null)

    /** How far a file is that a page offers and that takes a while: one with a party against every boss, say. */
    var making by mutableStateOf<Engine.Progress?>(null)
        private set

    /** The file is made: the user says where it goes. */
    var made by mutableStateOf<File?>(null)

    /** What did not work, for the user to read, and what did: a word that goes away by itself. */
    var problem by mutableStateOf<String?>(null)
    var told by mutableStateOf<String?>(null)

    /** What a page asks the user. */
    var question by mutableStateOf<Question?>(null)
        private set

    /** The scan whose page is in the web view for it, and whether the program refused the one that is open. */
    var reviewed by mutableStateOf<String?>(null)
        private set
    var refused by mutableStateOf(false)
        private set

    /** The activity, while there is one. */
    var doors: Doors? = null

    /** The times of the settings' trial, which stay when its screen is left. */
    val trial by lazy { Trial(context, this) }

    internal val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    /** The web views of the tabs and, under Scan, the one where a scan is looked at and saved. */
    private val tabs = Part.entries.associateWith { WebTab(it, this) }

    /** The tabs that links led away from, for the phone's way back. */
    private var trail = emptyList<Part>()

    private var looking = false
    private var lookAgain = false

    /** Whether Python may do something by itself now, as it said last. For the app's tests. */
    internal var atWork: Boolean? = null
        private set

    /** The names of the scans that are just being deleted. */
    private val leaving = mutableSetOf<String>()

    /** The file that the user waits for, and the name of the request for it. */
    private var wanted: Job? = null
    private var asked = ""

    init {
        model.ended = ::scanEnded
        model.loaded = ::look
    }

    val started: Engine.Started? get() = (state as? State.On)?.started

    // Starting

    /** Starts Python, once. It takes a second or a few, away from the screen. `part` is the tab to begin with. */
    fun start(part: Part = Part.Scan) {
        if (state != State.Off) return
        state = State.Starting
        this.part = part
        scope.launch {
            val started = withContext(Dispatchers.IO) { engine.started }.getOrElse {
                state = State.Failed(it.stackTraceToString())
                return@launch
            }
            loadProfiles()
            state = State.On(started)
            launch { attend() }
            show(this@Program.part)
            // The first web view takes a second or so to begin. The box is what is opened most: it is ready then.
            if (this@Program.part == Part.Scan && model.phase == ScanModel.Phase.Home) tab(Part.Box).begin()
        }
    }

    /**
     * Python fetches new lists and calculates recommendations ahead by itself, but only while the user has the app
     * before them and no screens are read: the game and the battery come first. It is told each time that this changes.
     */
    private suspend fun attend() {
        snapshotFlow { model.front to (model.phase != ScanModel.Phase.Home) }.collect { (front, reading) ->
            atWork = withContext(Dispatchers.IO) { runCatching { engine.attend(front, reading) }.getOrNull() }
        }
    }

    /** Asks the program something, away from the screen. What it refuses comes as an error with its words. */
    suspend fun <T> ask(
        kind: DeserializationStrategy<T>, target: String, method: String = "GET", sending: JsonObject? = null,
    ): T = withContext(Dispatchers.IO) { engine.ask(kind, target, method, sending) }

    // Whose box

    /** Where the pages of the shown profile are: "/p/p-12ab34/". */
    val home: String get() = "/p/$profile/"

    private suspend fun loadProfiles() {
        var list = runCatching { ask(Profiles.serializer(), "/api/profiles").profiles }.getOrNull() ?: return
        if (list.isEmpty()) {  // an app that came without a box: it begins with an empty one
            val first = runCatching { ask(Profile.serializer(), "/api/profiles", "POST", named("내 박스")) }
            list = listOfNotNull(first.getOrNull())
        }
        profiles = list
        if (list.none { it.id == profile }) profile = list.firstOrNull()?.id.orEmpty()
    }

    /** Shows another account's box, in every tab. */
    fun use(id: String) {
        if (id == profile || profiles.none { it.id == id }) return
        profile = id
        way = way.filter { it is Screen.Settings || it is Screen.Trial }  // an open scan is of the other box
        anew()
    }

    private fun anew() {
        scans = said[profile].orEmpty()
        reviewed = null
        trail = emptyList()
        pages.filter { it.address != null }.forEach { it.home() }
        look()
    }

    /** The tabs whose pages are the box's own. The scan's web view shows a page for a scan only. */
    private val pages get() = tabs.values.filter { it.part != Part.Scan }

    fun add(name: String) = change { ask(Profile.serializer(), "/api/profiles", "POST", named(name)).id }

    fun rename(profile: Profile, name: String) = change {
        ask(Profile.serializer(), "/api/profiles/" + profile.id, "PATCH", named(name))
        null
    }

    fun remove(profile: Profile) = change {
        ask(Removed.serializer(), "/api/profiles/" + profile.id, "DELETE")
        null
    }

    @Serializable
    private class Removed(val removed: String)

    private fun named(name: String) = buildJsonObject { put("name", name) }

    /** Changes the profiles and reads them again; the one that comes back is shown from now on. */
    private fun change(work: suspend () -> String?) {
        scope.launch {
            try {
                val before = profile
                val new = work()
                loadProfiles()
                if (new != null) use(new) else if (profile != before) anew()  // the one that was shown is gone
            } catch (error: IOException) {
                problem = error.message
            }
        }
    }

    // Going somewhere

    fun tab(part: Part): WebTab = tabs.getValue(part)

    /** Where a scan is looked at and saved. */
    val review: WebTab get() = tab(Part.Scan)

    /** The web view that is on the screen now; null where the app draws the screen itself. */
    val shown: WebTab?
        get() = when {
            started == null -> null
            part != Part.Scan -> tab(part)
            way.lastOrNull() is Screen.Review && !refused -> review
            else -> null
        }

    /** A press on the tab bar; on the tab that is open already it goes back to the beginning of that one. */
    fun choose(chosen: Part) {
        trail = emptyList()
        if (chosen == part) {
            if (chosen == Part.Scan) way = emptyList() else tab(chosen).backToTheStart()
        }
        show(chosen)
    }

    private fun show(shown: Part) {
        part = shown
        if (started == null) return  // it is opened when the program is ready
        if (shown == Part.Scan) {
            look()
        } else {
            tab(shown).begin()
            tab(shown).freshen()
        }
    }

    /** The phone's way back leads somewhere inside the app; on the app's first screen it leaves the app. */
    val inside: Boolean get() = part != Part.Scan || way.isNotEmpty()

    /** The phone's way back: out of a sheet, to the tab before a link, to a tab's first page, to the first tab. */
    fun back() {
        val shown = shown ?: return step()
        shown.back(::step)
    }

    private fun step() {
        val before = trail.lastOrNull()
        when {
            part == Part.Scan && way.isNotEmpty() -> way = way.dropLast(1)
            before != null -> {
                trail = trail.dropLast(1)
                show(before)
            }
            part != Part.Scan && tab(part).page !in setOf("", part.pages[0].path) -> tab(part).home()
            else -> show(Part.Scan)
        }
    }

    /** Opens a page of the program where it belongs: "raid?species=…", "box#0b3d915d-…". */
    fun open(address: String) {
        follow(Engine.ORIGIN + home + address, null)
    }

    /** Where a link on a page leads. False when it stays in the tab that it was tapped in. */
    fun follow(address: String, from: WebTab?): Boolean {
        val place = Place.of(address)
        when (val kind = place.kind) {
            is Place.Kind.Page -> {
                if (from?.part == kind.part) return false
                val before = part
                place.profile?.let(::use)
                tab(kind.part).load(address)
                if (before != kind.part) trail = trail + before
                show(kind.part)
            }
            is Place.Kind.Scan -> {
                if (from?.part == Part.Scan) return false
                val scan = scans.firstOrNull { it.id == kind.id } ?: return false
                way = listOf(Screen.Review(scan.filename))
                show(Part.Scan)
            }
            Place.Kind.Start -> {
                way = emptyList()
                show(Part.Scan)
            }
            Place.Kind.Picture -> look(address)
            Place.Kind.Other -> return false
        }
        return true
    }

    private fun look(address: String) {
        scope.launch {
            val answer = withContext(Dispatchers.IO) { engine.request("GET", Place.target(address)) }
            if (!answer.good) return@launch run { problem = answer.refusal }
            picture = withContext(Dispatchers.IO) { BitmapFactory.decodeByteArray(answer.body, 0, answer.body.size) }
        }
    }

    /**
     * Makes something that a page offers as a file; then the user says where it goes. One at a time, since the next one
     * would take the place of the file that is just being sent.
     */
    fun offer(address: String) {
        if (wanted != null) return
        val id = UUID.randomUUID().toString()
        asked = id
        wanted = scope.launch {
            val watching = launch {
                while (true) {
                    delay(400)
                    making = withContext(Dispatchers.IO) { engine.progress(id) }
                }
            }
            val answer = withContext(Dispatchers.IO) { engine.request("GET", Place.target(address), id = id) }
            watching.cancel()
            making = null
            wanted = null
            if (!answer.good) return@launch run { problem = answer.refusal }
            try {
                made = withContext(Dispatchers.IO) {
                    val folder = File(context.cacheDir, SHARED)
                    folder.deleteRecursively()  // the one before is not needed any more
                    folder.mkdirs()
                    File(folder, answer.name ?: "박스 스캔").apply { writeBytes(answer.body) }
                }
            } catch (error: IOException) {
                problem = "파일을 만들지 못했습니다: ${error.described}"
            }
        }
    }

    /** Nobody waits for the file any more. Python keeps the parties it has worked out for it. */
    fun giveUpFile() {
        wanted?.cancel()
        wanted = null
        making = null
        val id = asked
        scope.launch(Dispatchers.IO) { quietly { engine.giveUp(id) } }
    }

    /** Something was saved or changed on a page: the other tabs show it when they are opened next. */
    fun changed(on: WebTab?) {
        tabs.values.forEach { if (it !== on) it.stale = true }
        look()
    }

    /** Asks the user what a page wants to know. Android puts one at a time: the page waits for the answer. */
    fun ask(question: Question) {
        this.question?.answer(null)
        this.question = question
    }

    fun answer(text: String?) {
        question?.answer(text)
        question = null
    }

    /** The pages' process is gone, and with it what they asked. */
    fun lost() {
        answer(null)
    }

    /** The activity goes, and the web views with it. */
    fun leave() {
        answer(null)
        doors = null
        tabs.values.forEach(WebTab::leave)
    }

    // Scans

    /**
     * Looks at what the program has read, and again as long as it is reading. A scan of this profile that it does not
     * know yet is given to it: the app was ended before that, say.
     */
    fun look() {
        if (started == null) return
        lookAgain = true
        if (looking) return
        looking = true
        scope.launch {
            val asked = mutableSetOf<String>()
            while (lookAgain) {
                lookAgain = false
                val whose = profile
                val list = runCatching { ask(Scans.serializer(), home + "api/scans").scans }.getOrNull()
                if (whose != profile) {  // it is another box by now
                    lookAgain = true
                    continue
                }
                if (list == null) continue
                scans = list
                keep(whose, list)
                val new = model.saved.firstOrNull { file ->
                    model.notes[file.id]?.profile == whose && file.id !in asked && file.id !in leaving &&
                        file.manifest.pokemon.isNotEmpty() && list.none { it.filename == file.id }
                }
                if (new != null) {
                    asked += new.id
                    quietly { take(new) }  // why it is not taken is told when the user opens it
                    lookAgain = true
                } else if (list.any { it.busy }) {
                    delay(500)
                    lookAgain = true
                }
            }
            looking = false
        }
    }

    /** For the next start: Python takes a second or more to begin, and the list is on the screen before that. */
    private fun keep(profile: String, list: List<Scan>) {
        if (said[profile] == list || list.any { it.busy }) return
        said = said.filterKeys { id -> profiles.any { it.id == id } } + (profile to list)
        settings.edit().putString("listed", Json.encodeToString(SCANS, said)).apply()
    }

    /** Gives the file to the program, and gets the scan's id in it. */
    private suspend fun take(scan: SavedScan): String {
        val whose = model.notes[scan.id]?.profile?.takeIf { id -> profiles.any { it.id == id } } ?: profile
        val id = withContext(Dispatchers.IO) { engine.take(scan.file, whose) }
        model.note(scan.id) { it.copy(profile = whose) }
        return id
    }

    /**
     * The scan is saved: what was read of it opens, to be looked at and put into the box. A recording takes a while to
     * be read, and whoever does something else meanwhile stays there: the scan tab shows that one is waiting.
     */
    private fun scanEnded(scan: SavedScan) {
        if (scan.manifest.measured.recording != null && (part != Part.Scan || way.isNotEmpty())) return look()
        part = Part.Scan
        trail = emptyList()
        way = listOf(if (scan.manifest.pokemon.isEmpty()) Screen.Record(scan.id) else Screen.Review(scan.id))
        look()
    }

    /** Opens a scan from the list. One in which nothing was read has no page, only the record of how it went. */
    fun open(row: ScanRow) {
        val nothing = row.file?.manifest?.pokemon?.isEmpty() == true
        way = listOf(if (nothing) Screen.Record(row.id) else Screen.Review(row.id))
    }

    /**
     * Shows a scan's page in the web view for it, once the program has started. It may not know the scan yet. A page
     * that is there already stays as the user left it, with what was typed into it.
     */
    suspend fun openReview(name: String, again: Boolean = false) {
        if (reviewed == name && !again) return review.freshen()
        refused = false
        reviewed = null
        review.empty = true  // the page is of the scan before
        var id = scans.firstOrNull { it.filename == name && !it.failed }?.id
        val file = model.saved.firstOrNull { it.id == name }
        if (id == null && file != null) {
            try {
                id = take(file)
            } catch (error: IOException) {
                problem = error.message
            }
        }
        if (id == null) {
            refused = true
            return
        }
        reviewed = name
        review.load(Engine.ORIGIN + home + "?scan=" + id)
        look()
    }

    @Serializable
    private class Freed(val freed: Long)

    /** Takes a scan off this phone: the file and the pictures that were read. What was saved stays in the box. */
    fun delete(rows: List<ScanRow>, staying: Boolean = false) {
        scope.launch {
            // The program forgets a scan before its file is gone: meanwhile it must not be taken for a new one.
            val names = rows.map { it.id }
            leaving += names
            // It may still be starting. When it did not start, only the files go: the storage may be full.
            val ready = snapshotFlow { state }.first { it is State.On || it is State.Failed } is State.On
            for (name in names) {
                try {
                    // As it is now: the program may have read the scan since the row was drawn.
                    val known = if (ready) ask(Scans.serializer(), home + "api/scans").scans else emptyList()
                    known.firstOrNull { it.filename == name }?.let {
                        ask(Freed.serializer(), home + "api/scans/" + it.id, "DELETE")
                    }
                    model.saved.firstOrNull { it.id == name }?.let(model::delete)
                    scans = scans.filter { it.filename != name }
                } catch (error: IOException) {
                    problem = error.message
                    break
                }
            }
            leaving -= names
            if (!staying) way = emptyList()
            look()
        }
    }

    /** The scans of the shown profile, newest first. */
    val rows: List<ScanRow>
        get() {
            val files = model.saved.filter { file ->
                val whose = model.notes[file.id]?.profile
                // One whose profile is gone is listed in all. Which ones there are is known once the program runs.
                whose == null || whose == profile || profiles.isNotEmpty() && profiles.none { it.id == whose }
            }
            val known = scans.associateBy { it.filename }
            val names = model.saved.mapTo(mutableSetOf()) { it.id }
            val withFile = files.map { ScanRow(it, known[it.id], model.notes[it.id]?.done == true) }
            val without = scans.filter { it.filename !in names }
                .map { ScanRow(null, it, model.notes[it.filename]?.done == true) }
            return (withFile + without).sortedByDescending { it.created }
        }

    /** How many scans wait for the user, for the mark on the tab. */
    val waiting: Int get() = rows.count { it.waits }

    companion object {
        /** The folder, in the app's cache, of a file that is on its way to another app (res/xml/shared.xml). */
        const val SHARED = "shared"
        private val SCANS = MapSerializer(String.serializer(), ListSerializer(Scan.serializer()))
    }
}

/**
 * A scan as the scan tab lists it: the file that this app wrote, what the program has read of it, and whether the user
 * is done with it.
 */
data class ScanRow(val file: SavedScan?, val read: Program.Scan?, val done: Boolean) {
    val id: String get() = file?.id ?: read?.filename.orEmpty()

    val created: Instant
        get() = file?.created ?: Instant.ofEpochMilli(((read?.createdAt ?: 0.0) * 1000).toLong())

    val title: String get() = created.asTitle

    /** Something of it is not in the box yet, and the user has not said that this is all. */
    val waits: Boolean
        get() = when {
            done -> false
            read == null -> file?.manifest?.pokemon?.isNotEmpty() == true
            else -> read.busy || read.failed || (read.individuals ?: 0) > read.saved
        }

    val summary: String
        get() {
            if (read == null) {
                val count = file?.manifest?.pokemon?.size ?: 0
                return if (count == 0) "읽은 포켓몬 없음" else "${count}마리 · 아직 박스에 넣지 않음"
            }
            val all = read.individuals ?: 0
            return when {
                read.busy -> "읽은 것을 정리하는 중"
                read.failed -> "정리하지 못했습니다. 열면 다시 읽습니다"
                all == 0 -> "읽은 포켓몬 없음"
                read.saved == 0 -> "${all}마리 읽음"
                read.saved >= all -> "${all}마리 모두 저장"
                else -> "${all}마리 중 ${read.saved}마리 저장"
            }
        }
}
