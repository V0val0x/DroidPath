#!/bin/sh
# Rebuilds ../gate-test.apk with the Android SDK tools alone (no Gradle, no downloads).
# Needs a JDK (11 or later), build-tools and platforms/android-34. Signs with a throwaway key.
set -eu
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-$HOME/Library/Android/sdk}
TOOLS=${BUILD_TOOLS:-$SDK/build-tools/$(ls "$SDK/build-tools" | sort -V | tail -1)}
JAR=$SDK/platforms/android-34/android.jar
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
mkdir "$OUT/classes"
"$TOOLS/aapt2" compile --dir res -o "$OUT/res.zip"
"$TOOLS/aapt2" link -I "$JAR" --manifest AndroidManifest.xml --java "$OUT/gen" -o "$OUT/base.apk" "$OUT/res.zip"
javac -encoding UTF-8 -source 11 -target 11 -Xlint:-options -cp "$JAR" -d "$OUT/classes" \
  src/dev/droidpath/gatetest/MainActivity.java "$OUT/gen/dev/droidpath/gatetest/R.java"
"$TOOLS/d8" --release --min-api 26 --lib "$JAR" --output "$OUT" $(find "$OUT/classes" -name '*.class')
(cd "$OUT" && zip -q base.apk classes.dex)
"$TOOLS/zipalign" -f 4 "$OUT/base.apk" "$OUT/aligned.apk"
keytool -genkeypair -keystore "$OUT/key.jks" -storepass gatetest -keypass gatetest -alias k -keyalg RSA \
  -validity 10000 -dname "CN=gate test" 2>/dev/null
"$TOOLS/apksigner" sign --ks "$OUT/key.jks" --ks-pass pass:gatetest --v4-signing-enabled false \
  --out ../gate-test.apk "$OUT/aligned.apk"
ls -l ../gate-test.apk
