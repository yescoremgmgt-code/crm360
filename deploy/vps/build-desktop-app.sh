#!/usr/bin/env bash
# v2.103 (Boss, 29 Dec 2026): builds the CRM 360 Windows app (desktop-app/CRM360) into desktop-build/CRM360.exe.
# Runs on the VPS as the 'crm' user (update.sh calls it). Free tools only: the .NET 8 SDK is installed into
# ~/.dotnet the first time (about 2-4 minutes); the app targets .NET Framework 4.8, which every Windows 10/11 PC has.
# Two passes: pass 1 gets the WebView2 DLLs, pass 2 builds them INTO the .exe so the app is one file.
set -uo pipefail
APP="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$APP/desktop-app/CRM360"
OUT="$APP/desktop-build"
VER="$(tr -d '[:space:]' < "$APP/desktop-app/VERSION")"
export DOTNET_ROOT="$HOME/.dotnet"
export PATH="$DOTNET_ROOT:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1

if ! dotnet --list-sdks 2>/dev/null | grep -q '^8\.'; then
    echo "Installing the .NET 8 SDK into $DOTNET_ROOT (first time only)..."
    curl -fsSL https://dot.net/v1/dotnet-install.sh -o /tmp/dotnet-install.sh || { echo "download of dotnet-install.sh failed"; exit 1; }
    bash /tmp/dotnet-install.sh --channel 8.0 --install-dir "$DOTNET_ROOT" || { echo ".NET SDK install failed"; exit 1; }
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cp -r "$SRC" "$WORK/CRM360"
cd "$WORK/CRM360"
rm -rf bin obj embed
mkdir -p embed

echo "Pass 1: getting the WebView2 files..."
dotnet build -c Release -p:Version="$VER" -o "$WORK/pass1" -nologo -v q || { echo "build pass 1 failed"; exit 1; }
cp "$WORK/pass1/Microsoft.Web.WebView2.Core.dll" embed/wv2.core.dll || exit 1
cp "$WORK/pass1/Microsoft.Web.WebView2.WinForms.dll" embed/wv2.winforms.dll || exit 1
for a in x64 x86 arm64; do
    f="$(find "$WORK/pass1" "$HOME/.nuget/packages/microsoft.web.webview2" -path "*$a*" -name WebView2Loader.dll 2>/dev/null | head -1)"
    [ -n "$f" ] && cp "$f" "embed/wv2.loader.$a.dll"
done
[ -f embed/wv2.loader.x64.dll ] || { echo "WebView2Loader.dll (x64) not found"; exit 1; }

echo "Pass 2: one-file CRM360.exe v$VER..."
rm -rf bin obj
dotnet build -c Release -p:Version="$VER" -o "$WORK/pass2" -nologo -v q || { echo "build pass 2 failed"; exit 1; }
[ -f "$WORK/pass2/CRM360.exe" ] || { echo "CRM360.exe was not produced"; exit 1; }

mkdir -p "$OUT"
cp "$WORK/pass2/CRM360.exe" "$OUT/CRM360.exe.tmp" && mv -f "$OUT/CRM360.exe.tmp" "$OUT/CRM360.exe"
echo "$VER" > "$OUT/version.txt"
echo "Built $OUT/CRM360.exe (v$VER, $(du -h "$OUT/CRM360.exe" | cut -f1))"
