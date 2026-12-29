# What R8 has to leave alone in a release, beyond the rules that the libraries and Python's plugin bring along.

# A trace of a mistake names files and lines of the source, so that it can be looked into without this build's map.
-keepattributes SourceFile,LineNumberTable

# ML Kit's parts are named in the manifest, and made by those names without arguments. The library's own rule keeps the
# classes only, and since AGP 9 that no longer keeps their constructors: no scan could begin in a release.
-keep class * implements com.google.firebase.components.ComponentRegistrar { <init>(); }
