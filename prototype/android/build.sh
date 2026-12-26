#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build a sideloadable Android app for Onsaemiro: a thin WebView shell around the
# existing phone web app served by the Base. No Gradle, no Android Studio: just
# aapt2, javac, d8, zipalign and apksigner from the Android SDK build-tools.
#
# Usage:
#   sh build.sh [--base https://<Mac address>:8765/app/] [--install]
#
# Without --base, the Base URL is built from the Mac's current Wi-Fi address
# (ipconfig getifaddr en0). The home CA from ../certs/onsaemiro-ca.pem is copied
# into the APK so the WebView trusts the home certificate without installing it
# system-wide on the phone. The CA private key never leaves the Mac.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PROTOTYPE="$(cd "$HERE/.." && pwd)"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
BUILD="$HERE/build"
OUT="$HERE/dist/onsaemiro-android.apk"
KEYSTORE="$HERE/.debug.keystore"
CA_CERT="$PROTOTYPE/certs/onsaemiro-ca.pem"
BASE_CERT="$PROTOTYPE/certs/base.pem"

BASE_URL=""
INSTALL=0
while [ $# -gt 0 ]; do
    case "$1" in
        --base)
            [ $# -ge 2 ] || { echo "--base needs a URL" >&2; exit 2; }
            BASE_URL="$2"; shift 2 ;;
        --install) INSTALL=1; shift ;;
        -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
    esac
done

# --- Find the JDK (Homebrew openjdk@17 is keg-only, not on PATH by default) --------
JDK=""
for candidate in "${JAVA_HOME:-}" "/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home" \
        "/opt/homebrew/opt/openjdk/libexec/openjdk.jdk/Contents/Home" \
        "/Library/Java/JavaVirtualMachines/temurin-17.jdk/Contents/Home"; do
    if [ -n "$candidate" ] && [ -x "$candidate/bin/javac" ]; then JDK="$candidate"; break; fi
done
if [ -z "$JDK" ]; then
    JDK="$(/usr/libexec/java_home -v 17 2>/dev/null || true)"
fi
if [ -z "$JDK" ] || [ ! -x "$JDK/bin/javac" ]; then
    echo "No JDK 17 found. Install one with: brew install openjdk@17" >&2
    exit 1
fi
export JAVA_HOME="$JDK"
export PATH="$JDK/bin:$PATH"

# --- Find the Android SDK tools ----------------------------------------------------
if [ ! -d "$SDK" ]; then
    echo "Android SDK not found at $SDK. Install command-line tools (see README.md)." >&2
    exit 1
fi

BUILD_TOOLS="${BUILD_TOOLS:-}"
if [ -z "$BUILD_TOOLS" ]; then
    latest_bt="$(ls "$SDK/build-tools" 2>/dev/null | grep -E '^[0-9]' | sort -t. -k1,1n -k2,2n -k3,3n | tail -1 || true)"
    [ -n "$latest_bt" ] && BUILD_TOOLS="$SDK/build-tools/$latest_bt"
fi
ANDROID_JAR="${ANDROID_JAR:-}"
if [ -z "$ANDROID_JAR" ]; then
    latest_platform="$(ls "$SDK/platforms" 2>/dev/null | sed -n 's/^android-\([0-9][0-9]*\)$/\1/p' | sort -n | tail -1 || true)"
    [ -n "$latest_platform" ] && ANDROID_JAR="$SDK/platforms/android-$latest_platform/android.jar"
fi

for tool in aapt2 d8 zipalign apksigner; do
    if [ ! -x "$BUILD_TOOLS/$tool" ]; then
        echo "Missing build-tool: $BUILD_TOOLS/$tool" >&2
        echo "Install with: sdkmanager \"build-tools;35.0.0\" \"platforms;android-35\" \"platform-tools\"" >&2
        exit 1
    fi
done
if [ ! -f "$ANDROID_JAR" ]; then
    echo "Missing Android platform: $ANDROID_JAR" >&2
    echo "Install with: sdkmanager \"platforms;android-35\"" >&2
    exit 1
fi

# --- Base URL and certificate --------------------------------------------------------
MAC_IP="$(ipconfig getifaddr en0 2>/dev/null || true)"
if [ -z "$BASE_URL" ]; then
    if [ -z "$MAC_IP" ]; then
        echo "Not on Wi-Fi (ipconfig getifaddr en0 is empty); pass --base https://<address>:8765/app/." >&2
        exit 1
    fi
    BASE_URL="https://$MAC_IP:8765/app/"
fi
case "$BASE_URL" in
    https://*) ;;
    *) echo "The Base URL must start with https:// (got: $BASE_URL)" >&2; exit 1 ;;
esac
case "$BASE_URL" in
    */app/) ;;
    */) BASE_URL="${BASE_URL}app/" ;;
    *) BASE_URL="${BASE_URL}/app/" ;;
esac

if [ ! -f "$CA_CERT" ]; then
    echo "Missing $CA_CERT. On the Mac, run from prototype/:" >&2
    echo "  .venv/bin/python scripts/make_certs.py ${MAC_IP:-<Mac address>}" >&2
    exit 1
fi
if [ -f "$BASE_CERT" ] && [ -n "$MAC_IP" ]; then
    host="$(echo "$BASE_URL" | sed -E 's#^https://([^/:]+).*#\1#')"
    if ! openssl x509 -in "$BASE_CERT" -noout -ext subjectAltName 2>/dev/null | grep -q "IP Address:$host"; then
        echo "Warning: certs/base.pem is not valid for $host. Run:" >&2
        echo "  .venv/bin/python scripts/make_certs.py $host   # then restart the service" >&2
    fi
fi

echo "Base URL in APK: $BASE_URL"
echo "JDK:             $JDK"
echo "Build tools:     $BUILD_TOOLS"
echo "Platform:        $ANDROID_JAR"

# --- Resources ------------------------------------------------------------------------
rm -rf "$BUILD"
mkdir -p "$BUILD/res/raw" "$BUILD/gen" "$BUILD/classes" "$BUILD/dex" "$HERE/dist"
cp -R "$HERE/res/." "$BUILD/res/"
cp "$CA_CERT" "$BUILD/res/raw/onsaemiro_ca.pem"
cat > "$BUILD/res/values/base_url.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="default_base_url" translatable="false">$BASE_URL</string>
</resources>
EOF

"$BUILD_TOOLS/aapt2" compile --dir "$BUILD/res" -o "$BUILD/res.zip"
"$BUILD_TOOLS/aapt2" link \
    -o "$BUILD/unsigned.apk" \
    -I "$ANDROID_JAR" \
    --manifest "$HERE/AndroidManifest.xml" \
    --java "$BUILD/gen" \
    "$BUILD/res.zip"

# --- Java -> classes.dex ---------------------------------------------------------------
# shellcheck disable=SC2046
"$JDK/bin/javac" -source 8 -target 8 -Xlint:-options \
    -bootclasspath "$ANDROID_JAR" -classpath "$ANDROID_JAR" \
    -d "$BUILD/classes" \
    "$BUILD/gen/com/onsaemiro/app/R.java" $(find "$HERE/src" -name '*.java')
# shellcheck disable=SC2046
"$BUILD_TOOLS/d8" --lib "$ANDROID_JAR" --min-api 26 --output "$BUILD/dex" \
    $(find "$BUILD/classes" -name '*.class')
(cd "$BUILD/dex" && zip -q "$BUILD/unsigned.apk" classes.dex)
"$BUILD_TOOLS/zipalign" -f -p 4 "$BUILD/unsigned.apk" "$BUILD/aligned.apk"

# --- Sign (debug key, sideload only; kept between builds so updates install over) ------
if [ ! -f "$KEYSTORE" ]; then
    "$JDK/bin/keytool" -genkeypair -keystore "$KEYSTORE" -alias androiddebugkey \
        -storepass android -keypass android -keyalg RSA -keysize 2048 -validity 10000 \
        -dname "CN=Onsaemiro Debug, O=Onsaemiro, C=DE" >/dev/null 2>&1
fi
"$BUILD_TOOLS/apksigner" sign \
    --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android \
    --ks-key-alias androiddebugkey --out "$OUT" "$BUILD/aligned.apk"
"$BUILD_TOOLS/apksigner" verify "$OUT" >/dev/null

echo "Built: $OUT ($(du -h "$OUT" | cut -f1 | tr -d ' '))"

if [ "$INSTALL" = 1 ]; then
    ADB="$SDK/platform-tools/adb"
    if [ ! -x "$ADB" ]; then
        echo "adb not found at $ADB. Install with: sdkmanager \"platform-tools\"" >&2
        exit 1
    fi
    "$ADB" install -r "$OUT"
fi
