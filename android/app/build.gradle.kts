import groovy.json.JsonOutput
import groovy.json.JsonSlurper
import java.util.Properties
import java.util.zip.ZipFile
import javax.inject.Inject
import org.gradle.process.ExecOperations

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("com.chaquo.python")
}

// The text engine: Google's ML Kit with its Korean model inside the app, so that nothing is fetched on the phone.
// Its version also goes into every scan file, where the computer shows which engine read it.
val textEngine = "16.0.1"

// The computer's program (boxscan/) runs inside the app in a Python of its own (docs/phone-apps.md 8). What prepares it
// on the build machine must be a Python of the same version: the one that "python" starts, or -Ppython=PATH.
val pythonVersion = "3.12"
val python = providers.gradleProperty("python").getOrElse("python")

// The key that a release is signed with stays outside the repository: -Psigning=FILE names a file with storeFile (from
// that file's own folder on), storePassword, keyAlias and keyPassword (docs/android-release.md). Without it a release
// build comes out unsigned: good for looking at, and no phone installs it.
val signing: File? = providers.gradleProperty("signing").orNull?.let(::file)

android {
    namespace = "app.boxscan.phone"
    // What the newest Compose asks for. This only chooses which Android the code is checked against.
    compileSdk {
        version = release(37) {
            minorApiLevel = 1
        }
    }

    defaultConfig {
        applicationId = "app.boxscan.phone"
        minSdk = 30  // Android 11: the window over the game and the screen's size are asked for in its way
        // The newest Android whose rules for apps the app was tried under. Newer ones run it by these rules.
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "RECOGNIZER", "\"mlkit-ko/$textEngine\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Python is there for processors of 64 bits only: phones, and the emulator (x86_64).
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    signingConfigs {
        if (signing != null) {
            create("release") {
                val key = Properties().apply { signing.reader().use(::load) }
                storeFile = signing.resolveSibling(key.getProperty("storeFile"))
                storePassword = key.getProperty("storePassword")
                keyAlias = key.getProperty("keyAlias")
                keyPassword = key.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // R8 leaves out what the app never calls, and Compose needs it to be quick. The libraries bring their own
            // rules about what has to stay, Python's plugin too.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "keep.pro")
            signingConfig = signingConfigs.findByName("release")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // The build check stops at an error, such as a call that Android 11 does not have, and prints the rest.
    lint {
        textReport = true
        explainIssues = false
        disable += "OldTargetApi"  // see targetSdk above
        disable += "MonochromeLauncherIcon"  // the icon is a drawn picture; a one-colour one is not made
        disable += "UseKtx"  // the phone's own calls, so that the app needs one library fewer
    }

    // The made-up cases that every copy of the reading rules answers, for the tests that run on a phone.
    sourceSets {
        getByName("androidTest") {
            assets.srcDir(rootDir.resolve("../phone"))
        }
    }
}

// The program as it is in the working folder, without what only a computer uses.
val program by tasks.registering(Sync::class) {
    from(rootDir.resolve("..")) {
        include("boxscan/**")
        exclude("**/__pycache__/**", "boxscan/__main__.py")
        exclude("boxscan/platforms/**/*.swift", "boxscan/platforms/**/*.ps1")
    }
    into(layout.buildDirectory.dir("program"))
}

chaquopy {
    defaultConfig {
        version = pythonVersion
        buildPython(python)
        pip {
            options("--no-deps")
            install("-r", "requirements.txt")
        }
        // Compiled here, so that the phone need not do it. A failure ends the build.
        pyc {
            src = true
            pip = true
            stdlib = true
        }
    }
    sourceSets {
        getByName("main") { srcDir(layout.buildDirectory.dir("program")) }
    }
}

// The plugin takes the folder's place from the line above, but not that a task fills it.
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach { dependsOn(program) }

/** Writes what the app's data folder begins with (harness/phone_seed.py) as the app's files seed/…. */
abstract class MakeSeed @Inject constructor(private val processes: ExecOperations) : DefaultTask() {
    @get:Input
    abstract val python: Property<String>

    /** What phone_seed.py is asked for: "made-up", or "copy" or "game" and a computer's data folder. */
    @get:Input
    abstract val kind: ListProperty<String>

    @get:Internal
    abstract val repository: DirectoryProperty

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val sources: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @TaskAction
    fun make() {
        val seed = out.get().dir("seed").asFile
        // phone_seed.py leaves a folder alone that is not a whole seed, as one is that was stopped half way.
        seed.deleteRecursively()
        processes.exec {
            workingDir = repository.get().asFile
            environment("PYTHONDONTWRITEBYTECODE", "1")
            commandLine(listOf(python.get(), "harness/phone_seed.py") + kind.get() + seed.path)
        }
    }
}

// What the app begins with. Nothing named: a made-up box and made-up game data, for trying the app.
//   -PgameData=DATA   the game data of that computer's folder and nobody's box: for a release.
//   -PseedData=DATA   its boxes too: for the owner's own phone only, never for anybody else.
val seed by tasks.registering(MakeSeed::class) {
    val named = listOf("game" to "gameData", "copy" to "seedData").mapNotNull { (kind, property) ->
        providers.gradleProperty(property).orNull?.let { listOf(kind, it) }
    }
    if (named.size > 1) throw GradleException("-PgameData와 -PseedData 가운데 하나만 주세요.")
    this.python.set(providers.gradleProperty("python").orElse("python"))
    kind.set(named.firstOrNull() ?: listOf("made-up"))
    repository.set(rootDir.resolve(".."))
    sources.from(rootDir.resolve("../harness/phone_seed.py"))
    sources.from(fileTree(rootDir.resolve("../boxscan")) { include("**/*.py") })
    outputs.upToDateWhen { named.isEmpty() }  // a computer's data changes without a word
}

/**
 * Google's libraries bring the licences of what they are built from: names, and where each one's is in one long text.
 * The app shows them behind its own list (LicencesScreen).
 */
abstract class CollectLicences : DefaultTask() {
    @get:InputFiles
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val libraries: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @TaskAction
    fun collect() {
        val names = mutableMapOf<String, MutableSet<String>>()  // of everything that has the same text
        for (library in libraries) {
            ZipFile(library).use { zip ->
                val (places, texts) = listOf("json", "txt").map { kind ->
                    zip.getEntry("third_party_licenses.$kind")?.let { zip.getInputStream(it).readBytes() }
                }
                if (places == null || texts == null || places.isEmpty()) return@use
                for ((name, place) in JsonSlurper().parse(places) as Map<*, *>) {
                    val (start, length) = listOf("start", "length").map { ((place as Map<*, *>)[it] as Number).toInt() }
                    names.getOrPut(String(texts, start, length).trim()) { sortedSetOf() } += name as String
                }
            }
        }
        check(names.isNotEmpty()) { "구글 라이브러리에서 사용권을 찾지 못했습니다." }
        val listed = names.map { (text, of) -> mapOf("names" to of, "text" to text) }
            .sortedBy { (it.getValue("names") as Set<*>).first().toString().lowercase() }
        out.file("licences-google.json").get().asFile.writeText(JsonOutput.toJson(listed))
    }
}

androidComponents {
    onVariants { variant ->
        val libraries = variant.runtimeConfiguration.incoming.artifactView {
            attributes { attribute(ArtifactTypeDefinition.ARTIFACT_TYPE_ATTRIBUTE, "aar") }
            componentFilter { it is ModuleComponentIdentifier }
        }.files
        val licences = tasks.register<CollectLicences>("${variant.name}Licences") { this.libraries.from(libraries) }
        variant.sources.assets?.addGeneratedSourceDirectory(seed, MakeSeed::out)
        variant.sources.assets?.addGeneratedSourceDirectory(licences, CollectLicences::out)
    }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.webkit:webkit:1.18.0")
    implementation("com.google.mlkit:text-recognition-korean:$textEngine")

    androidTestImplementation(project(":fixtures"))
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.4.1")
}
