#!/usr/bin/env bash
set -euo pipefail

APP_VERSION="2.3.1"
APP_NAME="AntigravityMigrator"
OUT_BASE="AntigravityMigrator_v${APP_VERSION}_macOS_AppleSilicon"

echo "========================================================"
echo "  Antigravity Migrator v${APP_VERSION} - macOS Derleme Aracı"
echo "========================================================"
echo ""

if ! command -v python3 >/dev/null 2>&1; then
    echo "[HATA] python3 bulunamadı! Homebrew veya python.org üzerinden kurun."
    exit 1
fi

echo "[1/5] Tkinter kontrol ediliyor..."
if ! python3 -c "import tkinter" >/dev/null 2>&1; then
    echo "[HATA] Python tkinter modülü bulunamadı."
    echo "       python.org'dan resmi Python kurulumunu yapın veya 'brew install python-tk' çalıştırın."
    exit 1
fi

echo "[2/5] Bağımlılıklar yükleniyor..."
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

echo "[3/5] Uygulama ikonu (AppIcon.icns) oluşturuluyor..."
rm -rf build dist dmg_stage
mkdir -p build/AppIcon.iconset

python3 - <<'PY'
import os
from PIL import Image, ImageDraw

base = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
draw = ImageDraw.Draw(base)
draw.rounded_rectangle([64, 64, 960, 960], radius=220, fill=(15, 23, 42, 255))
draw.rounded_rectangle([120, 120, 904, 904], radius=180, fill=(30, 64, 175, 255))
draw.polygon(
    [(512, 224), (288, 768), (416, 768), (512, 500), (608, 768), (736, 768)],
    fill=(255, 255, 255, 255),
)

sizes = [16, 32, 128, 256, 512]
for sz in sizes:
    base.resize((sz, sz), Image.LANCZOS).save(f"build/AppIcon.iconset/icon_{sz}x{sz}.png")
    base.resize((sz * 2, sz * 2), Image.LANCZOS).save(f"build/AppIcon.iconset/icon_{sz}x{sz}@2x.png")
PY

iconutil -c icns build/AppIcon.iconset -o build/AppIcon.icns

echo "[4/5] PyInstaller ile macOS .app paketi derleniyor..."
ADD_DATA_ARGS=()
if [ -f "client_secrets.json" ]; then
    echo "      (Yerel client_secrets.json algılandı ve pakete eklenecek)"
    ADD_DATA_ARGS+=(--add-data "client_secrets.json:.")
fi

python3 -m PyInstaller \
    --windowed \
    --onedir \
    --noconfirm \
    --name "${APP_NAME}" \
    --icon "${PWD}/build/AppIcon.icns" \
    --osx-bundle-identifier "com.sawgent.antigravitymigrator" \
    --workpath "build/pyi" \
    --specpath "build/pyi" \
    --distpath "dist" \
    "${ADD_DATA_ARGS[@]}" \
    migrator.py

echo "[5/5] İmzalama ve DMG/ZIP paketleme..."
codesign --force --deep --sign - "dist/${APP_NAME}.app"

mkdir -p dmg_stage
cp -R "dist/${APP_NAME}.app" "dmg_stage/${APP_NAME}.app"
ln -s /Applications dmg_stage/Applications

hdiutil create \
    -volname "Antigravity Migrator v${APP_VERSION}" \
    -srcfolder dmg_stage \
    -ov \
    -format UDZO \
    "${OUT_BASE}.dmg"

ditto -c -k --sequesterRsrc --keepParent "dist/${APP_NAME}.app" "${OUT_BASE}.zip"
rm -rf dmg_stage

echo ""
echo "========================================================"
echo "[BAŞARILI] Oluşturulan paketler:"
echo "  - ${OUT_BASE}.dmg"
echo "  - ${OUT_BASE}.zip"
echo "  - dist/${APP_NAME}.app"
echo "========================================================"
echo "Not: İlk açılışta Gatekeeper uyarısı görürseniz:"
echo "  xattr -cr /Applications/${APP_NAME}.app"
