#!/usr/bin/env bash
set -euo pipefail

APP_VERSION="2.4.0"
APP_NAME="AntigravityMigrator"
OUT_BASE="AntigravityMigrator_v${APP_VERSION}_macOS_AppleSilicon"
EMBED_SECRETS=0

if [ "${1:-}" = "--embed-secrets" ]; then
    EMBED_SECRETS=1
fi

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
mkdir -p build/AppIcon.iconset release

python3 - <<'PY'
from PIL import Image, ImageDraw

base = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
draw = ImageDraw.Draw(base)
draw.rounded_rectangle([40, 40, 984, 984], radius=220, fill=(15, 23, 42, 255))
draw.rounded_rectangle([96, 96, 928, 928], radius=176, fill=(30, 64, 175, 255), outline=(96, 165, 250, 255), width=20)
draw.polygon(
    [(512, 210), (264, 770), (402, 770), (512, 492), (622, 770), (760, 770)],
    fill=(255, 255, 255, 255),
)
draw.polygon(
    [(370, 610), (595, 610), (595, 560), (710, 648), (595, 736), (595, 686), (370, 686)],
    fill=(56, 189, 248, 255),
)

for sz in (16, 32, 128, 256, 512):
    base.resize((sz, sz), Image.LANCZOS).save(f"build/AppIcon.iconset/icon_{sz}x{sz}.png")
    base.resize((sz * 2, sz * 2), Image.LANCZOS).save(f"build/AppIcon.iconset/icon_{sz}x{sz}@2x.png")
PY

iconutil -c icns build/AppIcon.iconset -o build/AppIcon.icns

echo "[4/5] PyInstaller ile macOS .app paketi derleniyor..."
ADD_DATA_ARGS=()
if [ -f "assets/app_icon.ico" ]; then
    ADD_DATA_ARGS+=(--add-data "${PWD}/assets/app_icon.ico:assets")
fi

if [ "${EMBED_SECRETS}" -eq 1 ]; then
    if [ -f "client_secrets.json" ]; then
        echo "[UYARI] --embed-secrets aktif: client_secrets.json pakete gömülecek!"
        echo "        Bu paketi herkese açık GitHub Release'te PAYLAŞMAYIN."
        ADD_DATA_ARGS+=(--add-data "${PWD}/client_secrets.json:.")
    else
        echo "[HATA] --embed-secrets verildi ancak client_secrets.json bulunamadı!"
        exit 1
    fi
else
    echo "[BİLGİ] Temiz genel derleme: client_secrets.json gömülmeyecek."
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

echo "[5/5] İmzalama ve DMG/ZIP paketleme (release/)..."
codesign --force --deep --sign - "dist/${APP_NAME}.app"

rm -f release/AntigravityMigrator_v*_macOS_AppleSilicon.dmg release/AntigravityMigrator_v*_macOS_AppleSilicon.zip
mkdir -p dmg_stage
cp -R "dist/${APP_NAME}.app" "dmg_stage/${APP_NAME}.app"
ln -s /Applications dmg_stage/Applications

hdiutil create \
    -volname "Antigravity Migrator v${APP_VERSION}" \
    -srcfolder dmg_stage \
    -ov \
    -format UDZO \
    "release/${OUT_BASE}.dmg"

ditto -c -k --sequesterRsrc --keepParent "dist/${APP_NAME}.app" "release/${OUT_BASE}.zip"
rm -rf dmg_stage

echo ""
echo "========================================================"
echo "[BAŞARILI] Oluşturulan paketler:"
echo "  - release/${OUT_BASE}.dmg"
echo "  - release/${OUT_BASE}.zip"
echo "  - dist/${APP_NAME}.app"
echo "========================================================"
echo "Not: İlk açılışta Gatekeeper uyarısı görürseniz:"
echo "  xattr -cr /Applications/${APP_NAME}.app"
