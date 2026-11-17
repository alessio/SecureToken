#!/usr/bin/env bash
# Builds the Kotlin core and runs the shared vector checks, using the libraries installed on this machine.
# Tested with kotlinc 1.3 (Ubuntu package "kotlin"), Bouncy Castle 1.77, and json-lib 2.4 (Debian names).
# Override the paths below for another machine.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BC="${BC_JAR:-/usr/share/java/bcprov.jar}"
JSONLIB="${JSON_JAR:-/usr/share/java/json-lib.jar}"
LANG_JARS="${LANG_JARS:-/usr/share/java/commons-beanutils.jar:/usr/share/java/commons-logging.jar:/usr/share/java/commons-collections3.jar:/usr/share/java/ezmorph.jar:/usr/share/maven-repo/commons-lang/commons-lang/2.6/commons-lang-2.6.jar}"
STDLIB="${KOTLIN_STDLIB:-/usr/share/kotlin/kotlinc/lib/kotlin-stdlib.jar}"
OUT="$HERE/build"
VECTORS="$HERE/../../packages/authenticator-core/vectors/vectors.json"
rm -rf "$OUT" && mkdir -p "$OUT"
kotlinc "$HERE"/src/main/kotlin/com/twofa/authenticator/*.kt "$HERE"/src/test/kotlin/com/twofa/authenticator/*.kt \
  -cp "$BC:$JSONLIB:$LANG_JARS:$STDLIB" -d "$OUT"
java -cp "$OUT:$BC:$JSONLIB:$LANG_JARS:$STDLIB" com.twofa.authenticator.VectorCheckKt "$VECTORS"
