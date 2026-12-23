pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "BoxScan"

// core: the reading rules and the scan file, without anything of Android, so that they are tested on any computer.
// app: what only a phone can do (capturing the screen, reading text, the window over the game) and the screens.
// fixtures: the made-up screens that the tests of both draw.
include(":core", ":app", ":fixtures")
