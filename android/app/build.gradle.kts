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
        exclude("**/__pycache__/**", "boxscan/__main__.py", "boxscan/platforms/**/*.swift", "boxscan/platforms/**/*.ps1")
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

    /** A computer's data folder; without it a made-up box and made-up game data. */
    @get:Input
    @get:Optional
    abstract val data: Property<String>

    @get:Internal
    abstract val repository: DirectoryProperty

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val sources: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @TaskAction
    fun make() {
        val kind = if (data.isPresent) listOf("copy", data.get()) else listOf("made-up")
        processes.exec {
            workingDir = repository.get().asFile
            environment("PYTHONDONTWRITEBYTECODE", "1")
            commandLine(listOf(python.get(), "harness/phone_seed.py") + kind + out.get().dir("seed").asFile.path)
        }
    }
}

// -PseedData=DATA puts the boxes and the game data of that computer's folder into the app: for the owner's own phone
// only, never for anybody else.
val seed by tasks.registering(MakeSeed::class) {
    val from = providers.gradleProperty("seedData")
    this.python.set(providers.gradleProperty("python").orElse("python"))
    data.set(from)
    repository.set(rootDir.resolve(".."))
    sources.from(rootDir.resolve("../harness/phone_seed.py"), fileTree(rootDir.resolve("../boxscan")) { include("**/*.py") })
    outputs.upToDateWhen { !from.isPresent }  // a box changes without a word
}

androidComponents {
    onVariants { variant -> variant.sources.assets?.addGeneratedSourceDirectory(seed, MakeSeed::out) }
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
