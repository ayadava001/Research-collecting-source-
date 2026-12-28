#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-/opt/android-sdk}"
BUILD_TOOLS="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-35/android.jar"
OUT="build"

rm -rf "$OUT"
mkdir -p "$OUT/gen" "$OUT/classes" "$OUT/dex"

echo "==> 1/5 Linking resources & manifest with aapt2"
"$BUILD_TOOLS/aapt2" link \
  -o "$OUT/unsigned.apk" \
  -I "$PLATFORM" \
  --manifest src/main/AndroidManifest.xml \
  --java "$OUT/gen" \
  --auto-add-overlay

echo "==> 2/5 Compiling Java sources (API 35, minSdk 26)"
javac --release 11 -cp "$PLATFORM" -d "$OUT/classes" \
  src/main/java/dev/airdeck/controller/*.java \
  $(find "$OUT/gen" -name "*.java" 2>/dev/null || true)

echo "==> 3/5 Converting bytecode to DEX with d8"
"$BUILD_TOOLS/d8" --lib "$PLATFORM" --output "$OUT/dex" \
  $(find "$OUT/classes" -name "*.class")

echo "==> 4/5 Packaging & zipaligning APK"
(cd "$OUT/dex" && zip -q ../unsigned.apk classes.dex)
"$BUILD_TOOLS/zipalign" -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"

echo "==> 5/5 Signing APK with local debug keystore"
KEYSTORE="$OUT/debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -v -keystore "$KEYSTORE" \
    -storepass android -alias airdeckdebug -keypass android \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=AirDeck,O=Local,C=IN" >/dev/null 2>&1
fi
"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android \
  --out "AirDeck.apk" "$OUT/aligned.apk"

echo "[OK] Built signed APK: $(pwd)/AirDeck.apk"
ls -lh AirDeck.apk
