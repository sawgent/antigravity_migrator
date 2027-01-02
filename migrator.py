# -*- coding: utf-8 -*-
"""
Antigravity Taşıyıcı (Antigravity Migrator) v2.4.1
Antigravity projelerini, eklentilerini (plugins), becerilerini (skills),
kurallarını (rules), tekil konuşmaları (conversations & conversation_summaries.db),
bilgi tabanını (knowledge), notları (annotations), medyaları (media_cas),
kök dokümanları (AGENTS.md / GEMINI.md) ve artifact'ları (brain):
- Windows ve macOS (Apple Silicon) üzerinde yerel olarak çalışır,
- Proje <-> Konuşma eşleştirmesiyle gösterir ve tekil konuşma seçimi sunar,
- Yerel klasöre, çoklu çekirdekli hızlı ZIP arşivine veya Google Drive'a yedekler,
- Mevcut config/ geri yüklemesinde birleştirme veya otomatik güvenlik yedeği sunar,
- Geri yükleme sonrası config/projects/*.json çalışma alanı (Git dahil) yollarını doğrular,
- Gerçek %0-%100 ilerleme, canlı işlem günlüğü (log), arama/filtreleme ve arka plan
  zamanlanmış bulut yedekleme desteği sunar.
"""

import os
import sys
import json
import time
import shutil
import getpass
import zlib
import zipfile
import tempfile
import datetime
import threading
import subprocess
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.parse import urlparse, unquote
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

IS_MAC = (sys.platform == "darwin")
IS_WIN = (sys.platform == "win32")
UI_FONT = "SF Pro Text" if IS_MAC else "Segoe UI"
MONO_FONT = "Menlo" if IS_MAC else "Consolas"

try:
    if not IS_MAC:
        import pystray
    else:
        pystray = None
except Exception:
    pystray = None

from PIL import Image, ImageDraw, ImageTk

from gdrive_sync import (
    GoogleDriveManager,
    get_embedded_client_secrets_path,
    get_app_base_dir,
    get_macos_app_bundle_path
)
from db_helpers import (
    backup_sqlite_db,
    scan_conversations_metadata,
    export_filtered_conversations_db,
    merge_conversation_summaries_db
)

APP_VERSION = "2.4.1"

ZIP_STORE_EXTENSIONS = {
    ".zip", ".apk", ".aab", ".jar", ".war", ".whl", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".zst",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".avif", ".ico",
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".flv", ".wmv",
    ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac",
    ".pdf", ".woff", ".woff2", ".ttf", ".otf",
    ".3mf", ".dmg", ".exe", ".dll", ".pyd", ".so", ".dylib",
}
ZIP_LARGE_STREAM_THRESHOLD = 8 * 1024 * 1024   # 8 MB üstü doğrudan akışla (düşük RAM)
ZIP_MAX_INFLIGHT_BYTES = 128 * 1024 * 1024     # Paralel bellek sınırı: 128 MB

PROJECT_EXCLUDE_DIRS = {
    "__pycache__", ".pytest_cache"
}
SYSTEM_EXCLUDE_DIRS = {
    "cache", "__pycache__", ".pytest_cache"
}
HEAVY_DEV_EXCLUDE_DIRS = {
    "node_modules", ".venv", "venv", "env", ".git",
    "build", "dist", ".next", "target"
}
SYSTEM_EXCLUDE_FILES = {
    "installation_id", "knowledge.lock",
    "conversation_summaries.db-wal", "conversation_summaries.db-shm"
}


def is_excluded_file(filename, exclude_system=True):
    low = filename.lower()
    if low == ".ds_store" or filename.startswith("._"):
        return True
    if not exclude_system:
        return False
    if low in SYSTEM_EXCLUDE_FILES:
        return True
    if low.endswith(".db-wal") or low.endswith(".db-shm") or low.endswith(".lock"):
        return True
    return False


def file_uri_to_local_path(uri):
    """file:// URI değerini işletim sistemine uygun yerel yola dönüştürür."""
    if not uri or not isinstance(uri, str):
        return ""
    if not uri.lower().startswith("file://"):
        return uri
    parsed = urlparse(uri)
    raw_path = unquote(parsed.path or "")
    netloc = unquote(parsed.netloc or "")
    if netloc and netloc.lower() != "localhost":
        unc = f"//{netloc}{raw_path}"
        return unc.replace("/", "\\") if IS_WIN else unc
    # Windows sürücü harfi (ör. /c:/Dev -> C:\Dev veya c:/Dev)
    if len(raw_path) >= 3 and raw_path[0] == "/" and raw_path[2] == ":":
        win_path = raw_path[1:]
        if IS_WIN:
            return os.path.normpath(win_path[0].upper() + win_path[1:])
        return win_path
    return os.path.normpath(raw_path) if IS_WIN else raw_path


def get_app_icon_path():
    """Bundled veya yerel assets/app_icon.ico yolunu döndürür."""
    candidates = []
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            candidates.append(os.path.join(sys._MEIPASS, "assets", "app_icon.ico"))
        candidates.append(os.path.join(get_app_base_dir(), "assets", "app_icon.ico"))
    src_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(src_dir, "assets", "app_icon.ico"))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return ""


def validate_restored_project_paths(dest_gemini):
    """
    config/projects/*.json dosyalarındaki projectResources.resources[]
    altında hem folderUri hem de gitFolder.folderUri yollarını kontrol eder.
    Dönüş: [(proje_adı, yerel_yol, var_mı_bool), ...]
    Eksik olanlar önce, ardından proje adına göre alfabetik sıralanır.
    """
    projects_dir = os.path.join(dest_gemini, "config", "projects")
    if not os.path.isdir(projects_dir):
        return []
    seen = set()
    results = []
    for entry in sorted(os.listdir(projects_dir)):
        if not entry.lower().endswith(".json"):
            continue
        fp = os.path.join(projects_dir, entry)
        try:
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        proj_name = (data.get("name") or os.path.splitext(entry)[0]).strip()
        resources = (data.get("projectResources") or {}).get("resources") or []
        for res in resources:
            if not isinstance(res, dict):
                continue
            uri = res.get("folderUri") or ""
            if not uri and isinstance(res.get("gitFolder"), dict):
                uri = res["gitFolder"].get("folderUri") or ""
            if not uri:
                continue
            local_path = file_uri_to_local_path(uri)
            if not local_path:
                continue
            key = (proj_name, local_path.lower() if IS_WIN else local_path)
            if key in seen:
                continue
            seen.add(key)
            results.append((proj_name, local_path, os.path.exists(local_path)))
    results.sort(key=lambda x: (x[2], x[0].lower(), x[1].lower()))
    return results


def backup_existing_path(target_path, ts=None):
    """Mevcut dosya veya klasörün tarih damgalı güvenlik yedeğini oluşturur."""
    if not os.path.exists(target_path):
        return ""
    stamp = ts or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_path = f"{target_path}.bak_{stamp}"
    counter = 1
    while os.path.exists(bak_path):
        bak_path = f"{target_path}.bak_{stamp}_{counter}"
        counter += 1
    if os.path.isdir(target_path):
        shutil.copytree(target_path, bak_path, symlinks=True)
    else:
        shutil.copy2(target_path, bak_path)
    return bak_path


def format_size(size_bytes):
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def format_timestamp(ts):
    if not ts or ts <= 0:
        return "Bilinmiyor"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return "Bilinmiyor"


def get_dir_stats(path, exclude_system=True, skip_heavy=False):
    total = 0
    latest_mtime = 0.0
    excl_dirs = SYSTEM_EXCLUDE_DIRS if exclude_system else PROJECT_EXCLUDE_DIRS
    try:
        if os.path.exists(path):
            latest_mtime = os.path.getmtime(path)
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d.lower() not in excl_dirs]
            if skip_heavy:
                dirs[:] = [d for d in dirs if d.lower() not in HEAVY_DEV_EXCLUDE_DIRS]
            for f in files:
                if is_excluded_file(f, exclude_system=exclude_system):
                    continue
                fp = os.path.join(root, f)
                try:
                    st = os.stat(fp)
                    total += st.st_size
                    if st.st_mtime > latest_mtime:
                        latest_mtime = st.st_mtime
                except Exception:
                    pass
    except Exception:
        pass
    return total, latest_mtime


def get_dir_size(path, exclude_system=True, skip_heavy=False):
    size, _ = get_dir_stats(path, exclude_system=exclude_system, skip_heavy=skip_heavy)
    return size


def count_copy_files(src, exclude_system=True, skip_heavy=False):
    cnt = 0
    if not os.path.exists(src):
        return 0
    excl_dirs = SYSTEM_EXCLUDE_DIRS if exclude_system else PROJECT_EXCLUDE_DIRS
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d.lower() not in excl_dirs]
        if skip_heavy:
            dirs[:] = [d for d in dirs if d.lower() not in HEAVY_DEV_EXCLUDE_DIRS]
        for f in files:
            if is_excluded_file(f, exclude_system=exclude_system):
                continue
            cnt += 1
    return cnt


def safe_copy_tree(src, dst, log_cb=None, progress_cb=None, exclude_system=True, skip_existing=False, skip_heavy=False, stats_out=None):
    os.makedirs(dst, exist_ok=True)
    excl_dirs = SYSTEM_EXCLUDE_DIRS if exclude_system else PROJECT_EXCLUDE_DIRS
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d.lower() not in excl_dirs]
        if skip_heavy:
            dirs[:] = [d for d in dirs if d.lower() not in HEAVY_DEV_EXCLUDE_DIRS]
        rel_root = os.path.relpath(root, src)
        dest_root = dst if rel_root == "." else os.path.join(dst, rel_root)
        os.makedirs(dest_root, exist_ok=True)

        for f in files:
            if is_excluded_file(f, exclude_system=exclude_system):
                continue
            src_file = os.path.join(root, f)
            dest_file = os.path.join(dest_root, f)
            if skip_existing and os.path.exists(dest_file):
                if stats_out is not None:
                    stats_out["skipped"] = stats_out.get("skipped", 0) + 1
                if progress_cb:
                    progress_cb()
                continue
            try:
                if f.lower().endswith(".db"):
                    backup_sqlite_db(src_file, dest_file)
                else:
                    shutil.copy2(src_file, dest_file)
                if stats_out is not None:
                    stats_out["copied"] = stats_out.get("copied", 0) + 1
                if progress_cb:
                    progress_cb()
            except Exception as e:
                if log_cb:
                    log_cb(f"Uyarı: {f} kopyalanamadı ({e})")


def _write_zip_entry_raw(zf, zinfo, comp_bytes, crc, file_size, comp_type):
    """Önceden sıkıştırılmış (veya ham) veriyi standart ZipFile içine doğrudan yazar."""
    zinfo.compress_type = comp_type
    zinfo.CRC = crc & 0xFFFFFFFF
    zinfo.file_size = file_size
    zinfo.compress_size = len(comp_bytes)
    zinfo.header_offset = zf.fp.tell()
    zinfo._compresslevel = None if comp_type == zipfile.ZIP_STORED else 1
    force_zip64 = (
        file_size >= zipfile.ZIP64_LIMIT
        or len(comp_bytes) >= zipfile.ZIP64_LIMIT
        or zinfo.header_offset >= zipfile.ZIP64_LIMIT
    )
    zf.fp.write(zinfo.FileHeader(zip64=force_zip64))
    zf.fp.write(comp_bytes)
    zf.filelist.append(zinfo)
    zf.NameToInfo[zinfo.filename] = zinfo
    zf._didModify = True
    zf.start_dir = zf.fp.tell()


def _compress_file_for_zip(abs_f, rel_f, fsize):
    """
    Tek dosyayı zlib raw-deflate (GIL serbest) ile sıkıştırır.
    Zaten sıkıştırılmış uzantılarda veya sıkıştırma kazanç sağlamazsa ZIP_STORED kullanır.
    """
    ext = os.path.splitext(abs_f)[1].lower()
    use_store = (ext in ZIP_STORE_EXTENSIONS) or (fsize < 128)
    with open(abs_f, "rb") as f:
        data = f.read()
    crc = zlib.crc32(data) & 0xFFFFFFFF
    if use_store:
        return (abs_f, rel_f, data, crc, len(data), zipfile.ZIP_STORED)
    co = zlib.compressobj(level=1, method=zlib.DEFLATED, wbits=-15)
    comp = co.compress(data) + co.flush()
    if len(comp) >= len(data):
        return (abs_f, rel_f, data, crc, len(data), zipfile.ZIP_STORED)
    return (abs_f, rel_f, comp, crc, len(data), zipfile.ZIP_DEFLATED)


def zip_directory(src_dir, zip_path, progress_cb=None, log_cb=None):
    """
    Çoklu çekirdekli paralel zlib sıkıştırması + zaten sıkıştırılmış dosyalar için
    akıllı ZIP_STORED kullanarak hızlı, standart uyumlu (ZIP64) arşiv oluşturur.
    CPython zlib/crc32 GIL'i serbest bıraktığı için ek süreç/bağımlılık gerekmez.
    """
    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    items = []
    total_bytes = 0
    for root, _, files in os.walk(src_dir):
        for fn in files:
            abs_f = os.path.join(root, fn)
            rel_f = os.path.relpath(abs_f, src_dir).replace(os.sep, "/")
            try:
                fsize = os.path.getsize(abs_f)
            except Exception:
                continue
            items.append((abs_f, rel_f, fsize))
            total_bytes += fsize

    total_files = len(items)
    if total_files == 0:
        with zipfile.ZipFile(zip_path, "w", allowZip64=True):
            pass
        return

    workers = max(2, min(os.cpu_count() or 4, 16))
    max_inflight = workers * 2
    t0 = time.perf_counter()

    # Küçük/orta dosyaları paralel sıkıştır; büyük dosyaları (>8 MB) düşük RAM için akışla yaz
    parallel_items = []
    stream_items = []
    for it in items:
        if it[2] > ZIP_LARGE_STREAM_THRESHOLD:
            stream_items.append(it)
        else:
            parallel_items.append(it)

    done_bytes = 0
    done_files = 0
    last_cb_time = 0.0

    def _emit_progress(force=False):
        nonlocal last_cb_time
        if not progress_cb:
            return
        now = time.perf_counter()
        if force or (now - last_cb_time) >= 0.08 or done_files == total_files:
            last_cb_time = now
            progress_cb(done_bytes, max(total_bytes, 1), done_files, total_files)

    _emit_progress(force=True)

    with zipfile.ZipFile(zip_path, "w", allowZip64=True) as zf:
        if parallel_items:
            inflight = {}
            inflight_bytes = 0
            idx = 0
            total_p = len(parallel_items)
            with ThreadPoolExecutor(max_workers=workers) as executor:
                while idx < total_p or inflight:
                    while (
                        idx < total_p
                        and len(inflight) < max_inflight
                        and (not inflight or inflight_bytes < ZIP_MAX_INFLIGHT_BYTES)
                    ):
                        af, rf, fsz = parallel_items[idx]
                        idx += 1
                        fut = executor.submit(_compress_file_for_zip, af, rf, fsz)
                        inflight[fut] = fsz
                        inflight_bytes += fsz

                    if not inflight:
                        break

                    done_futs, _ = wait(inflight.keys(), return_when=FIRST_COMPLETED)
                    for fut in done_futs:
                        fsz = inflight.pop(fut)
                        inflight_bytes -= fsz
                        af, rf, comp_bytes, crc, real_sz, ctype = fut.result()
                        zinfo = zipfile.ZipInfo.from_file(af, arcname=rf)
                        _write_zip_entry_raw(zf, zinfo, comp_bytes, crc, real_sz, ctype)
                        done_bytes += real_sz
                        done_files += 1
                        _emit_progress()

        for af, rf, fsz in stream_items:
            ext = os.path.splitext(af)[1].lower()
            ctype = zipfile.ZIP_STORED if ext in ZIP_STORE_EXTENSIONS else zipfile.ZIP_DEFLATED
            zinfo = zipfile.ZipInfo.from_file(af, arcname=rf)
            zinfo.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zf.write(af, arcname=rf, compress_type=zipfile.ZIP_DEFLATED, compresslevel=1)
            else:
                zf.write(af, arcname=rf, compress_type=zipfile.ZIP_STORED)
            done_bytes += fsz
            done_files += 1
            _emit_progress()

    _emit_progress(force=True)
    if log_cb:
        elapsed = max(time.perf_counter() - t0, 0.001)
        out_mb = os.path.getsize(zip_path) / (1024 * 1024)
        in_mb = total_bytes / (1024 * 1024)
        ratio = (1.0 - (out_mb / in_mb)) * 100.0 if in_mb > 0 else 0.0
        log_cb(
            f"Paralel ZIP ({workers} iş parçacığı): {in_mb:.1f} MB -> {out_mb:.1f} MB "
            f"(%{ratio:.1f} küçülme, {elapsed:.2f} sn, {in_mb / elapsed:.0f} MB/sn)"
        )


def get_current_username():
    try:
        return getpass.getuser() or os.getenv("USERNAME") or os.getenv("USER") or "unknown"
    except Exception:
        return os.getenv("USERNAME") or os.getenv("USER") or "unknown"


def open_in_file_manager(path):
    if IS_WIN:
        os.startfile(path)
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def is_antigravity_running():
    try:
        if IS_WIN:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            out = subprocess.check_output(
                ["tasklist", "/FI", "IMAGENAME eq Antigravity.exe"],
                startupinfo=si,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
                text=True,
                errors="ignore"
            )
            return "antigravity.exe" in out.lower()
        else:
            out = subprocess.check_output(["ps", "-axo", "comm"], text=True, errors="ignore")
            for line in out.splitlines():
                base = os.path.basename(line.strip()).lower()
                if "migrator" in base:
                    continue
                if base in ("antigravity", "antigravity helper", "agy") or base.startswith("antigravity "):
                    return True
            return False
    except Exception:
        return False


def create_tray_icon_image():
    ico_path = get_app_icon_path()
    if ico_path:
        try:
            with Image.open(ico_path) as im:
                return im.convert("RGBA").resize((64, 64), Image.LANCZOS)
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([4, 4, 60, 60], radius=12, fill=(30, 64, 175, 255), outline=(96, 165, 250, 255), width=2)
    draw.polygon([(32, 14), (18, 46), (26, 46), (32, 30), (38, 46), (46, 46)], fill=(255, 255, 255, 255))
    draw.polygon([(23, 38), (37, 38), (37, 34), (44, 40), (37, 46), (37, 42), (23, 42)], fill=(56, 189, 248, 255))
    return img


class AntigravityMigratorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Antigravity Proje ve Veri Taşıyıcı v{APP_VERSION}")
        self.geometry("980x800")
        self.minsize(860, 660)
        self._apply_window_icon()

        self.default_user_home = os.path.expanduser("~")
        self.default_gemini_path = os.path.join(self.default_user_home, ".gemini")
        self.settings_file = os.path.join(self.default_gemini_path, "antigravity_migrator_settings.json")
        self.gdrive_token_file = os.path.join(self.default_gemini_path, "antigravity_migrator_gdrive_token.json")

        self.settings = self._load_settings()
        self.gdrive = GoogleDriveManager(
            token_path=self.gdrive_token_file,
            client_secrets_path=self.settings.get("gdrive_client_secrets", "")
        )
        self.gdrive.try_load_existing_token()

        self._init_theme_palette()
        self._set_style()
        self._setup_context_menu()

        self.export_items = []
        self.export_project_items = []
        self.export_conv_items = []
        self.export_system_items = []

        self.import_items = []
        self.import_project_items = []
        self.import_conv_items = []
        self.import_system_items = []

        self.import_mode = "local"
        self.cloud_folder_id = None
        self.cloud_manifest_cache = None
        self.custom_project_folders = self.settings.get("custom_project_folders", [])
        self.log_visible = False

        # System Tray & Scheduler
        self.tray_icon = None
        self._stop_scheduler = threading.Event()
        self._scheduler_thread = None

        self._build_ui()
        self._refresh_gdrive_status_ui()

        self.protocol("WM_DELETE_WINDOW", self._on_window_close)
        self._start_auto_backup_scheduler()

        self.after(350, self.check_auto_detect_backup)

    def _apply_window_icon(self):
        self._icon_photo = None
        ico_path = get_app_icon_path()
        if IS_WIN and ico_path:
            try:
                self.iconbitmap(default=ico_path)
            except Exception:
                pass
        try:
            tray_img = create_tray_icon_image()
            self._icon_photo = ImageTk.PhotoImage(tray_img)
            self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    # =========================================================================
    # AYARLAR YÖNETİMİ
    # =========================================================================
    def _load_settings(self):
        defaults = {
            "gemini_path": self.default_gemini_path,
            "backup_dest": os.path.join(self.default_user_home, "Desktop", f"Antigravity_Yedek_{datetime.datetime.now().strftime('%Y%m%d')}"),
            "compress_zip": False,
            "skip_heavy_dev": True,
            "gdrive_client_secrets": "",
            "gdrive_folder_name": "Antigravity_Cloud_Backup",
            "auto_cloud_tray": False,
            "auto_cloud_hours": 24,
            "custom_project_folders": []
        }
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                defaults.update(loaded)
            except Exception:
                pass
        return defaults

    def _save_settings(self):
        self.settings["gemini_path"] = self.exp_gemini_var.get().strip()
        self.settings["backup_dest"] = self.exp_dest_var.get().strip()
        self.settings["compress_zip"] = self.exp_zip_var.get()
        self.settings["skip_heavy_dev"] = self.exp_skip_heavy_var.get()
        self.settings["gdrive_folder_name"] = self.set_drive_folder_var.get().strip() or "Antigravity_Cloud_Backup"
        if hasattr(self, "set_secrets_var"):
            self.settings["gdrive_client_secrets"] = self.set_secrets_var.get().strip()
        self.settings["auto_cloud_tray"] = self.set_auto_tray_var.get()
        try:
            self.settings["auto_cloud_hours"] = int(self.set_auto_hours_var.get())
        except Exception:
            self.settings["auto_cloud_hours"] = 24
        self.settings["custom_project_folders"] = self.custom_project_folders
        try:
            os.makedirs(os.path.dirname(self.settings_file), exist_ok=True)
            with open(self.settings_file, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _init_theme_palette(self):
        is_dark = False
        native_bg = "#ffffff"

        if IS_MAC:
            try:
                r, g, b = self.winfo_rgb("systemWindowBackgroundColor")
                native_bg = f"#{r // 256:02x}{g // 256:02x}{b // 256:02x}"
                is_dark = ((r + g + b) / 3.0) < 32768
            except Exception:
                try:
                    out = subprocess.check_output(
                        ["defaults", "read", "-g", "AppleInterfaceStyle"],
                        stderr=subprocess.DEVNULL,
                        text=True,
                    ).strip().lower()
                    is_dark = (out == "dark")
                except Exception:
                    is_dark = False
                native_bg = "#1e1e1e" if is_dark else "#ececec"

        self.is_dark = is_dark
        if is_dark:
            self.palette = {
                "header_bg": "#111827",
                "header_fg": "#f8fafc",
                "header_sub": "#94a3b8",
                "canvas_bg": native_bg,
                "card_bg": native_bg,
                "row_even": native_bg,
                "row_odd": native_bg,
                "divider": "#3a3a3c",
                "group_hdr_bg": "#2c2c2e",
                "group_border": "#3f3f46",
                "group_hdr_fg": "#f1f5f9",
                "group_info_fg": "#a1a1aa",
                "text_primary": "#f8fafc",
                "text_secondary": "#a1a1aa",
                "text_meta": "#cbd5e1",
                "accent_blue": "#38bdf8",
                "accent_green": "#4ade80",
                "accent_red": "#f87171",
                "accent_muted": "#94a3b8",
                "log_bg": "#0d1117",
                "log_fg": "#e2e8f0",
            }
        elif IS_MAC:
            self.palette = {
                "header_bg": "#0f172a",
                "header_fg": "#ffffff",
                "header_sub": "#94a3b8",
                "canvas_bg": native_bg,
                "card_bg": native_bg,
                "row_even": native_bg,
                "row_odd": native_bg,
                "divider": "#d4d4d8",
                "group_hdr_bg": "#e5e7eb",
                "group_border": "#d1d5db",
                "group_hdr_fg": "#1e293b",
                "group_info_fg": "#475569",
                "text_primary": "#0f172a",
                "text_secondary": "#64748b",
                "text_meta": "#334155",
                "accent_blue": "#0369a1",
                "accent_green": "#16a34a",
                "accent_red": "#dc2626",
                "accent_muted": "#64748b",
                "log_bg": "#0f172a",
                "log_fg": "#e2e8f0",
            }
        else:
            self.palette = {
                "header_bg": "#0f172a",
                "header_fg": "#ffffff",
                "header_sub": "#94a3b8",
                "canvas_bg": "#f8fafc",
                "card_bg": "#ffffff",
                "row_even": "#ffffff",
                "row_odd": "#f8fafc",
                "divider": "#e2e8f0",
                "group_hdr_bg": "#e2e8f0",
                "group_border": "#cbd5e1",
                "group_hdr_fg": "#1e293b",
                "group_info_fg": "#475569",
                "text_primary": "#0f172a",
                "text_secondary": "#64748b",
                "text_meta": "#334155",
                "accent_blue": "#0369a1",
                "accent_green": "#16a34a",
                "accent_red": "#dc2626",
                "accent_muted": "#64748b",
                "log_bg": "#0f172a",
                "log_fg": "#e2e8f0",
            }

    def _set_style(self):
        style = ttk.Style(self)
        preferred = ("aqua", "clam") if IS_MAC else (("vista", "clam") if IS_WIN else ("clam",))
        for theme in preferred:
            try:
                style.theme_use(theme)
                break
            except Exception:
                continue
        style.configure("TNotebook.Tab", font=(UI_FONT, 10, "bold"), padding=[14, 6])
        style.configure("Header.TLabel", font=(UI_FONT, 11, "bold"))
        style.configure("Action.TButton", font=(UI_FONT, 10, "bold"), padding=7)
        style.configure("Small.TButton", font=(UI_FONT, 8), padding=[6, 2])
        style.configure("Status.TLabel", font=(UI_FONT, 9))

    # =========================================================================
    # CANLI İŞLEM GÜNLÜĞÜ (LOG)
    # =========================================================================
    def log(self, message):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}\n"

        def _append():
            self.log_text.config(state="normal")
            self.log_text.insert("end", line)
            self.log_text.see("end")
            self.log_text.config(state="disabled")

        self.after(0, _append)

    def _toggle_log_panel(self):
        if self.log_visible:
            self.log_frame.pack_forget()
            self.log_visible = False
            self.btn_toggle_log.config(text="📋 İşlem Günlüğünü Göster")
        else:
            self.log_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 6))
            self.log_visible = True
            self.btn_toggle_log.config(text="📋 İşlem Günlüğünü Gizle")

    # =========================================================================
    # SAĞ TUŞ MENÜSÜ
    # =========================================================================
    def _setup_context_menu(self):
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(label="Kes", command=self._ctx_cut)
        self.context_menu.add_command(label="Kopyala", command=self._ctx_copy)
        self.context_menu.add_command(label="Yapıştır", command=self._ctx_paste)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="Tümünü Seç", command=self._ctx_select_all)

        events = ("<Button-2>", "<Control-Button-1>") if IS_MAC else ("<Button-3>",)
        for cls_name in ("Entry", "TEntry", "Text"):
            for ev in events:
                self.bind_class(cls_name, ev, self._show_context_menu)

    def _show_context_menu(self, event):
        w = event.widget
        self.active_context_widget = w
        try:
            w.focus_set()
        except Exception:
            pass

        state = "normal"
        try:
            if str(w.cget("state")) in ("disabled", "readonly"):
                state = "disabled"
        except Exception:
            pass

        self.context_menu.entryconfigure("Kes", state=state)
        self.context_menu.entryconfigure("Yapıştır", state=state)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def _ctx_cut(self):
        if hasattr(self, "active_context_widget"):
            try:
                self.active_context_widget.event_generate("<<Cut>>")
            except Exception:
                pass

    def _ctx_copy(self):
        if hasattr(self, "active_context_widget"):
            try:
                self.active_context_widget.event_generate("<<Copy>>")
            except Exception:
                pass

    def _ctx_paste(self):
        if hasattr(self, "active_context_widget"):
            try:
                self.active_context_widget.event_generate("<<Paste>>")
            except Exception:
                pass

    def _ctx_select_all(self):
        if hasattr(self, "active_context_widget"):
            w = self.active_context_widget
            try:
                if isinstance(w, (tk.Entry, ttk.Entry)):
                    w.selection_range(0, "end")
                    w.icursor("end")
                elif isinstance(w, tk.Text):
                    w.tag_add("sel", "1.0", "end")
                else:
                    w.event_generate("<<SelectAll>>")
            except Exception:
                pass

    # =========================================================================
    # ANA ARAYÜZ
    # =========================================================================
    def _build_ui(self):
        p = self.palette
        header_frame = tk.Frame(self, bg=p["header_bg"], height=65)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        top_row = tk.Frame(header_frame, bg=p["header_bg"])
        top_row.pack(fill="x", padx=20, pady=(8, 1))

        title_lbl = tk.Label(top_row, text=f"Antigravity Taşıyıcı (Migrator)  v{APP_VERSION}",
                             font=(UI_FONT, 14, "bold"), fg=p["header_fg"], bg=p["header_bg"])
        title_lbl.pack(side="left")

        self.btn_toggle_log = ttk.Button(
            top_row, text="📋 İşlem Günlüğünü Göster", style="Small.TButton", command=self._toggle_log_panel
        )
        self.btn_toggle_log.pack(side="right")

        subtitle_lbl = tk.Label(header_frame,
                                text="Proje-konuşma eşleştirmeli yedekleme • Gerçek zamanlı ilerleme • Paralel Google Drive senkronizasyonu",
                                font=(UI_FONT, 9), fg=p["header_sub"], bg=p["header_bg"])
        subtitle_lbl.pack(anchor="w", padx=20)

        # Açılıp kapanabilen alt Log paneli (başlangıçta gizli)
        self.log_frame = ttk.LabelFrame(self, text=" 📋 Canlı İşlem Günlüğü (Log) ", padding=4)
        self.log_text = tk.Text(self.log_frame, height=7, font=(MONO_FONT, 8), bg=p["log_bg"], fg=p["log_fg"], state="disabled")
        log_sb = ttk.Scrollbar(self.log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_sb.pack(side="right", fill="y")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=8)

        self.export_tab = ttk.Frame(self.notebook)
        self.import_tab = ttk.Frame(self.notebook)
        self.settings_tab = ttk.Frame(self.notebook)

        self.notebook.add(self.export_tab, text=" 📤 Dışa Aktar (Yedekle) ")
        self.notebook.add(self.import_tab, text=" 📥 İçe Aktar (Geri Yükle) ")
        self.notebook.add(self.settings_tab, text=" ⚙️ Ayarlar & Bulut ")

        self._build_export_tab()
        self._build_import_tab()
        self._build_settings_tab()

    # =========================================================================
    # DIŞA AKTAR (EXPORT) SEKMESİ
    # =========================================================================
    def _build_export_tab(self):
        action_frame = ttk.Frame(self.export_tab, padding=8)
        action_frame.pack(side="bottom", fill="x", padx=10, pady=(2, 6))

        self.exp_progress = ttk.Progressbar(action_frame, mode="determinate", maximum=100)
        self.exp_progress.pack(fill="x", pady=(0, 6))

        bot_row = ttk.Frame(action_frame)
        bot_row.pack(fill="x")

        self.exp_status_lbl = ttk.Label(bot_row, text="Hazır. Tarama yaparak projelerinizi ve ilişkili konuşmalarını görebilirsiniz.", style="Status.TLabel")
        self.exp_status_lbl.pack(side="left", padx=2, fill="x", expand=True)

        self.btn_cloud_export = ttk.Button(bot_row, text="☁️ Buluta Yedekle (Drive)", style="Action.TButton", command=self.start_cloud_export_check)
        self.btn_cloud_export.pack(side="right", padx=(6, 2))

        self.btn_start_export = ttk.Button(bot_row, text="🚀 Yerele Yedekle", style="Action.TButton", command=self.start_export)
        self.btn_start_export.pack(side="right", padx=2)

        paths_group = ttk.LabelFrame(self.export_tab, text=" Kaynak ve Hedef Konumlar ", padding=8)
        paths_group.pack(side="top", fill="x", padx=10, pady=5)

        lbl1 = ttk.Label(paths_group, text="Antigravity Kök (.gemini):")
        lbl1.grid(row=0, column=0, sticky="w", pady=2)
        self.exp_gemini_var = tk.StringVar(value=self.settings.get("gemini_path", self.default_gemini_path))
        ent1 = ttk.Entry(paths_group, textvariable=self.exp_gemini_var, width=54)
        ent1.grid(row=0, column=1, padx=6, pady=2, sticky="we")
        ttk.Button(paths_group, text="Gözat...", command=self._browse_exp_gemini).grid(row=0, column=2, padx=2, pady=2)

        lbl2 = ttk.Label(paths_group, text="Hedef Yedek Klasörü:")
        lbl2.grid(row=1, column=0, sticky="w", pady=2)
        self.exp_dest_var = tk.StringVar(value=self.settings.get("backup_dest", ""))
        ent2 = ttk.Entry(paths_group, textvariable=self.exp_dest_var, width=54)
        ent2.grid(row=1, column=1, padx=6, pady=2, sticky="we")
        ttk.Button(paths_group, text="Gözat...", command=self._browse_exp_dest).grid(row=1, column=2, padx=2, pady=2)

        paths_group.columnconfigure(1, weight=1)

        btn_row = ttk.Frame(paths_group)
        btn_row.grid(row=2, column=1, columnspan=2, sticky="we", pady=(6, 2))

        ttk.Button(btn_row, text="🔍 Projeleri ve Konuşmaları Tara", command=self.scan_export_items).pack(side="left")
        ttk.Button(btn_row, text="➕ Ekstra Proje Klasörü Ekle...", command=self._add_custom_project).pack(side="left", padx=8)

        self.exp_zip_var = tk.BooleanVar(value=self.settings.get("compress_zip", False))
        ttk.Checkbutton(btn_row, text="📦 Tek bir ZIP dosyası olarak sıkıştır", variable=self.exp_zip_var, command=self._save_settings).pack(side="right")

        btn_row2 = ttk.Frame(paths_group)
        btn_row2.grid(row=3, column=1, columnspan=2, sticky="we", pady=(2, 0))
        self.exp_skip_heavy_var = tk.BooleanVar(value=self.settings.get("skip_heavy_dev", True))
        ttk.Checkbutton(
            btn_row2,
            text="⚡ Ağır geliştirici klasörlerini atla (.venv, node_modules, build, dist, .git)",
            variable=self.exp_skip_heavy_var,
            command=lambda: (self._save_settings(), self.scan_export_items())
        ).pack(side="left")

        items_group = ttk.LabelFrame(self.export_tab, text=" Aktarılacak Öğeler (Arama, Proje-Konuşma Eşleşmesi ve Seçim) ", padding=6)
        items_group.pack(side="top", fill="both", expand=True, padx=10, pady=4)

        sel_btn_frame = ttk.Frame(items_group)
        sel_btn_frame.pack(fill="x", pady=(0, 4))

        ttk.Button(sel_btn_frame, text="Tümünü Seç", command=lambda: self._set_all_export(True)).pack(side="left", padx=2)
        ttk.Button(sel_btn_frame, text="Tümünü Kaldır", command=lambda: self._set_all_export(False)).pack(side="left", padx=2)

        ttk.Label(sel_btn_frame, text="🔎 Ara:").pack(side="left", padx=(12, 3))
        self.exp_search_var = tk.StringVar()
        self.exp_search_var.trace_add("write", lambda *_: self._render_export_view())
        ttk.Entry(sel_btn_frame, textvariable=self.exp_search_var, width=22).pack(side="left", padx=2)

        self.exp_summary_lbl = ttk.Label(sel_btn_frame, text="Henüz tarama yapılmadı.", font=(UI_FONT, 9, "italic"))
        self.exp_summary_lbl.pack(side="right", padx=6)

        canvas_container = ttk.Frame(items_group)
        canvas_container.pack(fill="both", expand=True)

        self.exp_canvas = tk.Canvas(canvas_container, borderwidth=0, highlightthickness=0, bg=self.palette["canvas_bg"])
        scrollbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.exp_canvas.yview)
        self.exp_scroll_frame = tk.Frame(self.exp_canvas, bg=self.palette["canvas_bg"])

        self.exp_scroll_frame.bind(
            "<Configure>",
            lambda e: self.exp_canvas.configure(scrollregion=self.exp_canvas.bbox("all"))
        )

        self.exp_canvas_window = self.exp_canvas.create_window((0, 0), window=self.exp_scroll_frame, anchor="nw")
        self.exp_canvas.configure(yscrollcommand=scrollbar.set)

        self.exp_canvas.bind("<Configure>", lambda e: self.exp_canvas.itemconfig(self.exp_canvas_window, width=e.width))
        self._bind_mousewheel(self.exp_canvas, self.exp_scroll_frame)

        self.exp_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _bind_mousewheel(self, canvas, frame):
        def _on_wheel(event):
            if IS_MAC:
                canvas.yview_scroll(int(-1 * event.delta), "units")
            else:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _on_linux_up(_event):
            canvas.yview_scroll(-1, "units")

        def _on_linux_down(_event):
            canvas.yview_scroll(1, "units")

        def _bind(_event):
            canvas.bind_all("<MouseWheel>", _on_wheel)
            if not IS_MAC and not IS_WIN:
                canvas.bind_all("<Button-4>", _on_linux_up)
                canvas.bind_all("<Button-5>", _on_linux_down)

        def _unbind(_event):
            canvas.unbind_all("<MouseWheel>")
            if not IS_MAC and not IS_WIN:
                canvas.unbind_all("<Button-4>")
                canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind)
        canvas.bind("<Leave>", _unbind)

    def _browse_exp_gemini(self):
        d = filedialog.askdirectory(title="Antigravity .gemini Klasörünü Seçin", initialdir=self.exp_gemini_var.get())
        if d:
            self.exp_gemini_var.set(d)
            self._save_settings()
            self.scan_export_items()

    def _browse_exp_dest(self):
        d = filedialog.askdirectory(title="Hedef Yedek Klasörünü Seçin", initialdir=os.path.dirname(self.exp_dest_var.get()))
        if d:
            self.exp_dest_var.set(d)
            self._save_settings()

    def _add_custom_project(self):
        d = filedialog.askdirectory(title="Yedeklemek İstediğiniz Proje Klasörünü Seçin")
        if d and d not in self.custom_project_folders:
            self.custom_project_folders.append(d)
            self._save_settings()
            self.scan_export_items()

    def _set_all_export(self, val):
        for item in self.export_items:
            item["var"].set(val)
        self._update_export_summary()

    def _set_group_export(self, group_name, val):
        for item in self.export_items:
            if item.get("group") == group_name:
                item["var"].set(val)
        self._update_export_summary()

    def _select_convs_of_selected_projects(self):
        """Seçili projelerle eşleşen konuşmaları işaretler, diğerlerini kaldırır."""
        selected_proj_names = {
            i.get("folder_name") for i in self.export_project_items
            if i["var"].get() and i.get("folder_name")
        }
        matched_count = 0
        for citem in self.export_conv_items:
            m_projs = set(citem.get("matched_projects", []))
            is_match = bool(m_projs & selected_proj_names)
            citem["var"].set(is_match)
            if is_match:
                matched_count += 1
        self._update_export_summary()
        self.exp_status_lbl.config(text=f"Seçili projelere ait {matched_count} ilişkili konuşma işaretlendi.")

    def _update_export_summary(self):
        selected = [i for i in self.export_items if i["var"].get()]
        total_size = sum(i["size"] for i in selected)
        self.exp_summary_lbl.config(
            text=f"Seçilen: {len(selected)} / {len(self.export_items)} öğe ({format_size(total_size)})"
        )

    def scan_export_items(self):
        self.export_items.clear()
        self.export_project_items.clear()
        self.export_conv_items.clear()
        self.export_system_items.clear()

        gemini_root = self.exp_gemini_var.get().strip()
        agy_root = os.path.join(gemini_root, "antigravity")
        config_dir = os.path.join(gemini_root, "config")
        scratch_dir = os.path.join(agy_root, "scratch")
        brain_dir = os.path.join(agy_root, "brain")
        annotations_dir = os.path.join(agy_root, "annotations")
        knowledge_dir = os.path.join(agy_root, "knowledge")
        media_cas_dir = os.path.join(agy_root, "media_cas")

        skip_heavy = self.exp_skip_heavy_var.get()

        # 1. Projeler Grubu
        project_items = []
        project_names = []

        if os.path.exists(scratch_dir):
            try:
                entries = sorted(os.listdir(scratch_dir))
                loose_files = []
                for entry in entries:
                    if entry in ("__pycache__", ".pytest_cache"):
                        continue
                    full_p = os.path.join(scratch_dir, entry)
                    if os.path.isdir(full_p):
                        p_size, p_mtime = get_dir_stats(full_p, exclude_system=False, skip_heavy=skip_heavy)
                        project_names.append(entry)
                        project_items.append({
                            "id": f"scratch_{entry}",
                            "name": f"📁 {entry}",
                            "desc": "Scratch Projesi",
                            "group": "projects",
                            "type": "scratch_project",
                            "folder_name": entry,
                            "path": full_p,
                            "size": p_size,
                            "last_modified": p_mtime,
                            "deletable": True,
                            "var": tk.BooleanVar(value=True)
                        })
                    else:
                        loose_files.append(full_p)

                if loose_files:
                    total_loose_size = 0
                    latest_loose_mtime = 0.0
                    for f in loose_files:
                        if os.path.isfile(f):
                            st = os.stat(f)
                            total_loose_size += st.st_size
                            if st.st_mtime > latest_loose_mtime:
                                latest_loose_mtime = st.st_mtime
                    project_items.append({
                        "id": "scratch_loose_files",
                        "name": f"📄 Tekil Dosyalar & Scriptler ({len(loose_files)} dosya)",
                        "desc": "Scratch ana dizinindeki bağımsız dosyalar",
                        "group": "projects",
                        "type": "scratch_loose_files",
                        "files": loose_files,
                        "path": scratch_dir,
                        "size": total_loose_size,
                        "last_modified": latest_loose_mtime,
                        "deletable": False,
                        "var": tk.BooleanVar(value=True)
                    })
            except Exception as e:
                messagebox.showerror("Hata", f"Scratch klasörü taranırken hata: {e}")

        for cpath in list(self.custom_project_folders):
            if os.path.exists(cpath):
                folder_name = os.path.basename(cpath)
                project_names.append(folder_name)
                p_size, p_mtime = get_dir_stats(cpath, exclude_system=False, skip_heavy=skip_heavy)
                project_items.append({
                    "id": f"custom_{folder_name}",
                    "name": f"📦 [Özel Proje] {folder_name}",
                    "desc": cpath,
                    "group": "projects",
                    "type": "custom_project",
                    "folder_name": folder_name,
                    "path": cpath,
                    "size": p_size,
                    "last_modified": p_mtime,
                    "deletable": True,
                    "var": tk.BooleanVar(value=True)
                })

        # 2. Konuşmaları Tara & Projelerle Eşleştir
        convs, proj_to_convs = scan_conversations_metadata(agy_root, project_names)
        for p_item in project_items:
            fn = p_item.get("folder_name")
            if fn and proj_to_convs.get(fn):
                c_titles = [c[1] for c in proj_to_convs[fn]]
                preview = c_titles[0] if len(c_titles) == 1 else f"{c_titles[0]} (+{len(c_titles)-1} diğer)"
                p_item["match_note"] = f"💬 İlişkili Konuşma: {preview}"
                p_item["match_color"] = self.palette["accent_blue"]

        project_items.sort(key=lambda x: x.get("last_modified", 0), reverse=True)

        conv_items = []
        for c in convs:
            cid = c["conversation_id"]
            m_projs = c["matched_projects"]
            desc_str = f"🔗 İlişkili Proje: {', '.join(m_projs)}" if m_projs else "Genel / Bağımsız Konuşma"
            conv_items.append({
                "id": f"conv_{cid}",
                "conversation_id": cid,
                "name": f"💬 {c['title']}",
                "desc": desc_str,
                "match_color": self.palette["accent_blue"] if m_projs else self.palette["accent_muted"],
                "matched_projects": m_projs,
                "group": "conversations",
                "type": "conversation_item",
                "db_path": c["db_path"],
                "agy_root": agy_root,
                "size": c["size"],
                "last_modified": c["last_modified"],
                "deletable": False,
                "var": tk.BooleanVar(value=True)
            })

        # 3. Sistem & Yapılandırma Grubu
        system_items = []

        if os.path.exists(config_dir):
            c_size, c_mtime = get_dir_stats(config_dir, exclude_system=True, skip_heavy=False)
            system_items.append({
                "id": "config",
                "name": "⚙️ Antigravity Yapılandırmaları",
                "desc": "Özel Eklentiler (Plugins), Beceriler (Skills), Kurallar (Rules), MCP, Projeler",
                "group": "system",
                "type": "config",
                "path": config_dir,
                "size": c_size,
                "last_modified": c_mtime,
                "deletable": False,
                "var": tk.BooleanVar(value=True)
            })

        # ~/.gemini kökündeki AGENTS.md / GEMINI.md dosyaları
        if os.path.exists(gemini_root):
            root_doc_files = []
            root_doc_size = 0
            root_doc_mtime = 0.0
            try:
                for entry in sorted(os.listdir(gemini_root)):
                    if entry.upper() in ("AGENTS.MD", "GEMINI.MD"):
                        fp = os.path.join(gemini_root, entry)
                        if os.path.isfile(fp):
                            st = os.stat(fp)
                            root_doc_files.append(fp)
                            root_doc_size += st.st_size
                            if st.st_mtime > root_doc_mtime:
                                root_doc_mtime = st.st_mtime
            except Exception:
                pass
            if root_doc_files:
                names_str = ", ".join(os.path.basename(fp) for fp in root_doc_files)
                system_items.append({
                    "id": "gemini_root_docs",
                    "name": f"📄 Kök Talimat Dosyaları ({names_str})",
                    "desc": "~/.gemini kök dizinindeki AGENTS.md / GEMINI.md dosyaları",
                    "group": "system",
                    "type": "gemini_root_docs",
                    "files": root_doc_files,
                    "path": gemini_root,
                    "size": root_doc_size,
                    "last_modified": root_doc_mtime,
                    "deletable": False,
                    "var": tk.BooleanVar(value=True)
                })

        if os.path.exists(brain_dir):
            b_size, b_mtime = get_dir_stats(brain_dir, exclude_system=True, skip_heavy=False)
            system_items.append({
                "id": "brain",
                "name": "🧠 Üretilen Dokümanlar ve Transkriptler (Brain)",
                "desc": "Oturum transkriptleri (transcript.jsonl), planlar ve artifact dosyaları",
                "group": "system",
                "type": "brain",
                "path": brain_dir,
                "size": b_size,
                "last_modified": b_mtime,
                "deletable": False,
                "var": tk.BooleanVar(value=True)
            })

        if os.path.exists(annotations_dir):
            a_size, a_mtime = get_dir_stats(annotations_dir, exclude_system=True, skip_heavy=False)
            if a_size > 0:
                system_items.append({
                    "id": "annotations",
                    "name": "📝 Konuşma Notları (Annotations)",
                    "desc": "Konuşmalara eklenen kullanıcı notları ve işaretler",
                    "group": "system",
                    "type": "annotations",
                    "path": annotations_dir,
                    "size": a_size,
                    "last_modified": a_mtime,
                    "deletable": False,
                    "var": tk.BooleanVar(value=True)
                })

        if os.path.exists(knowledge_dir):
            k_size, k_mtime = get_dir_stats(knowledge_dir, exclude_system=True, skip_heavy=False)
            if k_size > 0:
                system_items.append({
                    "id": "knowledge",
                    "name": "📚 Öğrenilmiş Bilgi Tabanı (Knowledge)",
                    "desc": "Antigravity tarafından çıkarılmış kalıcı bilgi öğeleri",
                    "group": "system",
                    "type": "knowledge",
                    "path": knowledge_dir,
                    "size": k_size,
                    "last_modified": k_mtime,
                    "deletable": False,
                    "var": tk.BooleanVar(value=True)
                })

        if os.path.exists(media_cas_dir):
            m_size, m_mtime = get_dir_stats(media_cas_dir, exclude_system=True, skip_heavy=False)
            if m_size > 0:
                system_items.append({
                    "id": "media_cas",
                    "name": "🖼️ Medya Deposu (media_cas)",
                    "desc": "Konuşmalara eklenen görsel ve medya dosyaları",
                    "group": "system",
                    "type": "media_cas",
                    "path": media_cas_dir,
                    "size": m_size,
                    "last_modified": m_mtime,
                    "deletable": False,
                    "var": tk.BooleanVar(value=True)
                })

        self.export_project_items = project_items
        self.export_conv_items = conv_items
        self.export_system_items = system_items
        self.export_items = project_items + conv_items + system_items

        self._render_export_view()
        self.exp_status_lbl.config(
            text=f"Tarama tamamlandı: {len(project_items)} proje, {len(conv_items)} konuşma, {len(system_items)} sistem verisi."
        )
        self.log(f"Tarama tamamlandı: {len(project_items)} proje, {len(conv_items)} konuşma, {len(system_items)} sistem verisi.")

    def _render_export_view(self):
        for widget in self.exp_scroll_frame.winfo_children():
            widget.destroy()

        q = self.exp_search_var.get().strip().lower() if hasattr(self, "exp_search_var") else ""

        def _filter(lst):
            if not q:
                return lst
            return [
                i for i in lst
                if q in i["name"].lower() or q in i.get("desc", "").lower() or q in i.get("match_note", "").lower()
            ]

        p_vis = _filter(self.export_project_items)
        c_vis = _filter(self.export_conv_items)
        s_vis = _filter(self.export_system_items)

        if not (p_vis or c_vis or s_vis):
            ttk.Label(self.exp_scroll_frame, text="Arama kriterine uyan veya aktarılacak öğe bulunamadı.", foreground=self.palette["accent_red"]).pack(anchor="w", padx=10, pady=10)
        else:
            self._render_group_ui(
                parent=self.exp_scroll_frame,
                group_title="📁 PROJELER VE ÇALIŞMA DOSYALARI (En Güncel Üstte)",
                group_id="projects",
                items=p_vis,
                is_export=True
            )
            self._render_group_ui(
                parent=self.exp_scroll_frame,
                group_title="💬 KONUŞMALAR (Tekil Seçim & Proje Eşleşmeli)",
                group_id="conversations",
                items=c_vis,
                is_export=True,
                extra_btn=("🔗 Seçili Projelerin Konuşmalarını Seç", self._select_convs_of_selected_projects)
            )
            self._render_group_ui(
                parent=self.exp_scroll_frame,
                group_title="⚙️ ANTİGRAVİTY SİSTEM & YAPILANDIRMA VERİLERİ",
                group_id="system",
                items=s_vis,
                is_export=True
            )

        self._update_export_summary()

    def _delete_export_project(self, item):
        if item["type"] == "custom_project":
            ans = messagebox.askyesnocancel(
                "Özel Proje Silme",
                f"'{item['name']}' projesini sadece tarama listesinden mi çıkarmak istiyorsunuz, yoksa diskten kalıcı olarak silmek mi?\n\n"
                f"• EVET: Sadece listeden çıkar (Dosyalar diskte kalır)\n"
                f"• HAYIR: Diskten kalıcı olarak SİL ({item['path']})\n"
                f"• İPTAL: Vazgeç"
            )
            if ans is None:
                return
            if ans is True:
                if item["path"] in self.custom_project_folders:
                    self.custom_project_folders.remove(item["path"])
                    self._save_settings()
                self.scan_export_items()
                return
            else:
                if not messagebox.askyesno("Son Onay", f"DİKKAT: '{item['path']}' klasörü diskten KALICI olarak silinecek!\nOnaylıyor musunuz?"):
                    return
                try:
                    shutil.rmtree(item["path"])
                    if item["path"] in self.custom_project_folders:
                        self.custom_project_folders.remove(item["path"])
                        self._save_settings()
                    self.log(f"Özel proje silindi: {item['path']}")
                    self.scan_export_items()
                except Exception as e:
                    messagebox.showerror("Silme Hatası", f"Proje silinemedi:\n{e}")
        else:
            if not messagebox.askyesno(
                "Projeyi Sil",
                f"'{item['name']}' projesini bilgisayardan kalıcı olarak silmek istediğinize emin misiniz?\n\n"
                f"Konum: {item['path']}\n\n(Bu işlem geri alınamaz!)"
            ):
                return
            try:
                shutil.rmtree(item["path"])
                self.log(f"Proje silindi: {item['path']}")
                self.scan_export_items()
            except Exception as e:
                messagebox.showerror("Silme Hatası", f"Proje silinemedi:\n{e}")

    def _delete_import_project(self, item):
        if self.import_mode != "local":
            messagebox.showinfo("Bilgi", "ZIP veya Bulut kaynağından tekil proje silme desteklenmiyor; istemediğiniz projenin seçim kutusunu kaldırabilirsiniz.")
            return
        if not messagebox.askyesno(
            "Yedekten Projeyi Sil",
            f"'{item['name']}' projesini bu yedek klasöründen silmek istediğinize emin misiniz?\n\nKonum: {item['full_path']}"
        ):
            return
        try:
            shutil.rmtree(item["full_path"])
            src_dir = self.imp_src_var.get().strip()
            manifest_path = os.path.join(src_dir, "backup_manifest.json")
            if os.path.exists(manifest_path):
                with open(manifest_path, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
                manifest["items"] = [x for x in manifest.get("items", []) if x.get("id") != item.get("id")]
                with open(manifest_path, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)
            self.log(f"Yedek projesi silindi: {item['full_path']}")
            self.scan_import_items()
        except Exception as e:
            messagebox.showerror("Silme Hatası", f"Yedekten silinemedi:\n{e}")

    def _render_group_ui(self, parent, group_title, group_id, items, is_export=True, extra_btn=None):
        if not items:
            return

        p = self.palette
        total_group_size = sum(it["size"] for it in items)

        group_header = tk.Frame(
            parent,
            bg=p["group_hdr_bg"],
            highlightthickness=1,
            highlightbackground=p["group_border"],
            bd=0
        )
        group_header.pack(fill="x", padx=4, pady=(10, 2))

        tk.Label(group_header, text=group_title, font=(UI_FONT, 10, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=8, pady=5)
        tk.Label(group_header, text=f"({len(items)} öğe - {format_size(total_group_size)})", font=(UI_FONT, 9), fg=p["group_info_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4)

        btn_box = tk.Frame(group_header, bg=p["group_hdr_bg"])
        btn_box.pack(side="right", padx=6, pady=3)

        cb_cmd = lambda val: (self._set_group_export(group_id, val) if is_export else self._set_group_import(group_id, val))

        if extra_btn:
            eb_text, eb_cmd = extra_btn
            ttk.Button(btn_box, text=eb_text, style="Small.TButton", command=eb_cmd).pack(side="left", padx=4)

        ttk.Button(btn_box, text="Tümünü Seç", style="Small.TButton", command=lambda: cb_cmd(True)).pack(side="left", padx=2)
        ttk.Button(btn_box, text="Kaldır", style="Small.TButton", command=lambda: cb_cmd(False)).pack(side="left", padx=2)

        items_card = tk.Frame(
            parent,
            bg=p["card_bg"],
            highlightthickness=1,
            highlightbackground=p["group_border"],
            bd=0
        )
        items_card.pack(fill="x", padx=4, pady=(0, 4))

        for idx, item in enumerate(items):
            if idx > 0:
                tk.Frame(items_card, height=1, bg=p["divider"]).pack(fill="x", padx=6)

            row_bg = p["row_even"] if idx % 2 == 0 else p["row_odd"]
            row_frame = tk.Frame(items_card, bg=row_bg)
            row_frame.pack(fill="x", padx=4, pady=3)

            update_cmd = self._update_export_summary if is_export else self._update_import_summary
            ttk.Checkbutton(row_frame, variable=item["var"], command=update_cmd).pack(side="left", padx=(6, 4))

            text_frame = tk.Frame(row_frame, bg=row_bg)
            text_frame.pack(side="left", fill="x", expand=True)

            tk.Label(text_frame, text=item["name"], font=(UI_FONT, 9, "bold"), fg=p["text_primary"], bg=row_bg, anchor="w").pack(anchor="w")

            desc_parts = []
            if item.get("desc"):
                desc_parts.append(item["desc"])
            if item.get("match_note"):
                desc_parts.append(item["match_note"])
            if item.get("compare_note"):
                desc_parts.append(item["compare_note"])

            if desc_parts:
                desc_text = "  |  ".join(desc_parts)
                desc_color = item.get("compare_color") or item.get("match_color") or p["text_secondary"]
                tk.Label(text_frame, text=desc_text, font=(UI_FONT, 8), fg=desc_color, bg=row_bg, anchor="w").pack(anchor="w")

            right_box = tk.Frame(row_frame, bg=row_bg)
            right_box.pack(side="right", padx=6)

            if item.get("deletable"):
                del_cmd = (lambda it=item: self._delete_export_project(it)) if is_export else (lambda it=item: self._delete_import_project(it))
                ttk.Button(right_box, text="🗑️ Sil", style="Small.TButton", command=del_cmd).pack(side="right", padx=(8, 2))

            meta_box = tk.Frame(right_box, bg=row_bg)
            meta_box.pack(side="right", padx=4)

            tk.Label(meta_box, text=format_size(item["size"]), font=(UI_FONT, 9, "bold"), fg=p["text_meta"], bg=row_bg, anchor="e").pack(anchor="e")
            date_str = format_timestamp(item.get("last_modified", 0))
            tk.Label(meta_box, text=f"🕒 {date_str}", font=(UI_FONT, 8), fg=p["text_secondary"], bg=row_bg, anchor="e").pack(anchor="e")

    def _package_single_item_to_dir(self, item, dest_dir, skip_heavy=False, progress_cb=None):
        itype = item["type"]
        base_entry = {
            "id": item["id"],
            "type": itype,
            "group": item.get("group", "projects"),
            "name": item["name"],
            "desc": item.get("desc", ""),
            "size": item["size"],
            "last_modified": item.get("last_modified", 0)
        }

        if itype in ("config", "brain", "annotations", "knowledge", "media_cas"):
            target_sub = os.path.join(dest_dir, itype)
            safe_copy_tree(item["path"], target_sub, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
            base_entry["rel_path"] = itype
            return base_entry

        elif itype == "gemini_root_docs":
            target_sub = os.path.join(dest_dir, "gemini_root_docs")
            os.makedirs(target_sub, exist_ok=True)
            for fpath in item["files"]:
                if os.path.isfile(fpath):
                    shutil.copy2(fpath, os.path.join(target_sub, os.path.basename(fpath)))
                    if progress_cb:
                        progress_cb()
            base_entry["rel_path"] = "gemini_root_docs"
            return base_entry

        elif itype == "conversations_pack":
            pack_dir = os.path.join(dest_dir, "conversations_data")
            os.makedirs(pack_dir, exist_ok=True)
            if item.get("conv_path") and os.path.exists(item["conv_path"]):
                safe_copy_tree(item["conv_path"], os.path.join(pack_dir, "conversations"), log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
            if item.get("summaries_path") and os.path.exists(item["summaries_path"]):
                backup_sqlite_db(item["summaries_path"], os.path.join(pack_dir, "conversation_summaries.db"))
            base_entry["rel_path"] = "conversations_data"
            return base_entry

        elif itype == "scratch_project":
            target_sub = os.path.join(dest_dir, "projects", item["folder_name"])
            safe_copy_tree(item["path"], target_sub, log_cb=self.log, progress_cb=progress_cb, exclude_system=False, skip_heavy=skip_heavy)
            base_entry["folder_name"] = item["folder_name"]
            base_entry["rel_path"] = f"projects/{item['folder_name']}"
            return base_entry

        elif itype == "custom_project":
            target_sub = os.path.join(dest_dir, "custom_projects", item["folder_name"])
            safe_copy_tree(item["path"], target_sub, log_cb=self.log, progress_cb=progress_cb, exclude_system=False, skip_heavy=skip_heavy)
            base_entry["folder_name"] = item["folder_name"]
            base_entry["rel_path"] = f"custom_projects/{item['folder_name']}"
            return base_entry

        elif itype == "scratch_loose_files":
            target_sub = os.path.join(dest_dir, "scratch_files")
            os.makedirs(target_sub, exist_ok=True)
            for fpath in item["files"]:
                if os.path.isfile(fpath):
                    shutil.copy2(fpath, os.path.join(target_sub, os.path.basename(fpath)))
                    if progress_cb:
                        progress_cb()
            base_entry["rel_path"] = "scratch_files"
            return base_entry

        return None

    def _package_selected_conversations(self, conv_items, dest_dir, progress_cb=None):
        """Seçilen tekil konuşmaları conversations_data/ altına paketler ve filtrelenmiş summaries DB üretir."""
        if not conv_items:
            return None

        pack_dir = os.path.join(dest_dir, "conversations_data")
        conv_dest_dir = os.path.join(pack_dir, "conversations")
        os.makedirs(conv_dest_dir, exist_ok=True)

        selected_cids = []
        total_sz = 0
        latest_ts = 0.0
        agy_root = conv_items[0].get("agy_root", "")

        for citem in conv_items:
            cid = citem["conversation_id"]
            selected_cids.append(cid)
            total_sz += citem["size"]
            if citem["last_modified"] > latest_ts:
                latest_ts = citem["last_modified"]
            db_path = citem.get("db_path")
            if db_path and os.path.exists(db_path):
                backup_sqlite_db(db_path, os.path.join(conv_dest_dir, f"{cid}.db"))
                if progress_cb:
                    progress_cb()

        src_sum = os.path.join(agy_root, "conversation_summaries.db")
        if os.path.exists(src_sum):
            export_filtered_conversations_db(src_sum, os.path.join(pack_dir, "conversation_summaries.db"), selected_cids)

        return {
            "id": "conversations_pack",
            "type": "conversations_pack",
            "group": "system",
            "name": f"💬 Konuşma Veritabanları ({len(selected_cids)} seçili konuşma)",
            "desc": "Seçilen sohbet geçmişleri ve filtrelenmiş conversation_summaries.db",
            "rel_path": "conversations_data",
            "size": total_sz,
            "last_modified": latest_ts
        }

    def _set_exp_progress(self, done, total):
        pct = int((done / total) * 100) if total > 0 else 0
        self.after(0, lambda p=pct: self.exp_progress.config(mode="determinate", value=p))

    def start_export(self):
        selected_items = [i for i in self.export_items if i["var"].get()]
        if not selected_items:
            messagebox.showwarning("Seçim Yok", "Lütfen aktarmak için en az bir öğe seçin!")
            return

        dest_dir = self.exp_dest_var.get().strip()
        if not dest_dir:
            messagebox.showwarning("Hedef Eksik", "Lütfen bir hedef yedek klasörü belirtin!")
            return

        self._save_settings()
        compress_zip = self.exp_zip_var.get()

        self.btn_start_export.config(state="disabled")
        self.btn_cloud_export.config(state="disabled")
        self.exp_progress.config(mode="determinate", value=0)
        self.exp_status_lbl.config(text="Dosyalar sayılıyor...")

        threading.Thread(target=self._run_export_thread, args=(selected_items, dest_dir, compress_zip), daemon=True).start()

    def _run_export_thread(self, selected_items, dest_dir, compress_zip):
        temp_stage = None
        t_start = time.time()
        try:
            skip_heavy = self.exp_skip_heavy_var.get()
            conv_selected = [i for i in selected_items if i["type"] == "conversation_item"]
            other_selected = [i for i in selected_items if i["type"] != "conversation_item"]

            # Toplam dosya sayısını hesapla (gerçek yüzdelik ilerleme için)
            total_files = len(conv_selected)
            for item in other_selected:
                itype = item["type"]
                if itype in ("scratch_loose_files", "gemini_root_docs"):
                    total_files += len(item["files"])
                elif itype in ("scratch_project", "custom_project"):
                    total_files += count_copy_files(item["path"], exclude_system=False, skip_heavy=skip_heavy)
                elif item.get("path"):
                    total_files += count_copy_files(item["path"], exclude_system=True, skip_heavy=False)
            total_files = max(total_files, 1)

            done_counter = [0]

            def _step():
                done_counter[0] += 1
                self._set_exp_progress(done_counter[0], total_files)

            work_dir = dest_dir
            if compress_zip:
                temp_stage = tempfile.mkdtemp(prefix="agy_zip_stage_")
                work_dir = temp_stage
            else:
                os.makedirs(work_dir, exist_ok=True)

            self.log(f"Yerel yedekleme başladı ({total_files} dosya)...")
            manifest_items = []

            for idx, item in enumerate(other_selected, 1):
                pct = int((done_counter[0] / total_files) * 100)
                self._update_status(f"%{pct} | Kopyalanıyor ({idx}/{len(other_selected)}): {item['name']}...")
                entry = self._package_single_item_to_dir(item, work_dir, skip_heavy=skip_heavy, progress_cb=_step)
                if entry:
                    manifest_items.append(entry)

            if conv_selected:
                self._update_status(f"Seçilen {len(conv_selected)} konuşma veritabanı paketleniyor...")
                c_entry = self._package_selected_conversations(conv_selected, work_dir, progress_cb=_step)
                if c_entry:
                    manifest_items.append(c_entry)

            manifest = {
                "manifest_version": APP_VERSION,
                "app_version": APP_VERSION,
                "tool": "Antigravity Migrator",
                "created_at": datetime.datetime.now().isoformat(),
                "created_by_user": get_current_username(),
                "items": manifest_items
            }
            with open(os.path.join(work_dir, "backup_manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)

            if compress_zip:
                self._set_exp_progress(0, 100)
                zip_target = dest_dir if dest_dir.lower().endswith(".zip") else f"{dest_dir}.zip"

                def _zip_prog(d_bytes, t_bytes, d_files, t_files):
                    pct = int((d_bytes / t_bytes) * 100) if t_bytes > 0 else 0
                    self._set_exp_progress(d_bytes, t_bytes)
                    self._update_status(
                        f"%{pct} | Paralel sıkıştırılıyor: {d_bytes/(1024*1024):.1f} / {t_bytes/(1024*1024):.1f} MB "
                        f"({d_files}/{t_files} dosya)..."
                    )

                zip_directory(work_dir, zip_target, progress_cb=_zip_prog, log_cb=self.log)
                parent_of_zip = os.path.dirname(os.path.abspath(zip_target))
                self._copy_self_to_dir(parent_of_zip)
                final_target = zip_target
            else:
                self._update_status("Uygulamanın bir kopyası yedek klasörüne ekleniyor...")
                self._copy_self_to_dir(work_dir)
                final_target = work_dir

            elapsed = time.time() - t_start
            self.log(f"Yerel yedekleme tamamlandı ({elapsed:.1f} sn) -> {final_target}")
            self.after(0, lambda: self._on_export_success(final_target, len(manifest_items), compress_zip, elapsed))

        except Exception as e:
            err_msg = str(e)
            self.log(f"HATA (Yerel Yedekleme): {err_msg}")
            self.after(0, lambda m=err_msg: self._on_export_error(m))
        finally:
            if temp_stage and os.path.exists(temp_stage):
                shutil.rmtree(temp_stage, ignore_errors=True)

    def _copy_self_to_dir(self, target_dir):
        """Uygulamanın (.exe, macOS .app veya .py) bir kopyasını hedef dizine bırakır."""
        try:
            os.makedirs(target_dir, exist_ok=True)
            if IS_MAC and getattr(sys, "frozen", False):
                app_bundle = get_macos_app_bundle_path()
                if app_bundle and os.path.isdir(app_bundle):
                    dest_app = os.path.join(target_dir, f"AntigravityMigrator_v{APP_VERSION}.app")
                    if os.path.abspath(app_bundle) != os.path.abspath(dest_app):
                        shutil.copytree(app_bundle, dest_app, symlinks=True, dirs_exist_ok=True)
                    return
            self_path = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
            ext = ".exe" if self_path.lower().endswith(".exe") else ".py"
            dest_self_path = os.path.join(target_dir, f"AntigravityMigrator_v{APP_VERSION}{ext}")
            if os.path.abspath(self_path) != os.path.abspath(dest_self_path):
                shutil.copy2(self_path, dest_self_path)
        except Exception as e:
            self.log(f"Uyarı: Uygulama kopyası eklenemedi ({e})")

    def _update_status(self, text):
        self.after(0, lambda t=text: self.exp_status_lbl.config(text=t))

    def _on_export_success(self, final_target, count, is_zip, elapsed=0):
        self.exp_progress.config(mode="determinate", value=100)
        self.btn_start_export.config(state="normal")
        self.btn_cloud_export.config(state="normal")
        self.exp_status_lbl.config(text=f"✅ Yedekleme tamamlandı! ({elapsed:.1f} sn)")

        kind_txt = "ZIP Dosyası" if is_zip else "Hedef Klasör"
        msg = (
            f"Tebrikler! Seçilen {count} öğe ({elapsed:.1f} saniyede) başarıyla yedeklendi.\n\n"
            f"{kind_txt}:\n{final_target}\n\n"
            f"ℹ️ Programın bir kopyası da aynı konuma eklendi.\n\n"
            f"Konumu şimdi açmak ister misiniz?"
        )
        if messagebox.askyesno("Yedekleme Başarılı", msg):
            try:
                open_target = os.path.dirname(final_target) if is_zip else final_target
                open_in_file_manager(open_target)
            except Exception:
                pass

    def _on_export_error(self, err_msg):
        self.exp_progress.stop()
        self.btn_start_export.config(state="normal")
        self.btn_cloud_export.config(state="normal")
        self.exp_status_lbl.config(text="❌ Hata oluştu!")
        messagebox.showerror("Yedekleme Hatası", f"İşlem sırasında bir hata meydana geldi:\n\n{err_msg}")

    # =========================================================================
    # GOOGLE DRIVE BULUT YEDEKLEME
    # =========================================================================
    def _build_cloud_upload_candidates(self, selected_items):
        conv_selected = [i for i in selected_items if i["type"] == "conversation_item"]
        other_selected = [i for i in selected_items if i["type"] != "conversation_item"]

        candidates = list(other_selected)
        if conv_selected:
            latest_ts = max(c["last_modified"] for c in conv_selected)
            total_sz = sum(c["size"] for c in conv_selected)
            candidates.append({
                "id": "conversations_pack",
                "type": "conversations_bundle",
                "group": "system",
                "name": f"💬 Konuşma Veritabanları ({len(conv_selected)} seçili konuşma)",
                "desc": "Seçilen sohbet geçmişleri",
                "conv_items": conv_selected,
                "size": total_sz,
                "last_modified": latest_ts
            })
        return candidates

    def start_cloud_export_check(self):
        if not self.gdrive.is_authenticated():
            messagebox.showwarning(
                "Google Drive Bağlı Değil",
                "Bulut yedekleme yapabilmek için önce '⚙️ Ayarlar & Bulut' sekmesinden Google hesabınıza giriş yapmalısınız."
            )
            self.notebook.select(self.settings_tab)
            return

        selected_items = [i for i in self.export_items if i["var"].get()]
        if not selected_items:
            messagebox.showwarning("Seçim Yok", "Lütfen buluta yedeklemek için en az bir öğe seçin!")
            return

        candidates = self._build_cloud_upload_candidates(selected_items)

        self.btn_start_export.config(state="disabled")
        self.btn_cloud_export.config(state="disabled")
        self.exp_progress.config(mode="indeterminate")
        self.exp_progress.start(10)
        self.exp_status_lbl.config(text="Google Drive üzerindeki mevcut yedeklerin güncelliği kontrol ediliyor...")

        threading.Thread(target=self._fetch_cloud_check_thread, args=(candidates,), daemon=True).start()

    def _fetch_cloud_check_thread(self, candidates):
        try:
            folder_name = self.set_drive_folder_var.get().strip() or "Antigravity_Cloud_Backup"
            folder_id, cloud_manifest = self.gdrive.get_cloud_manifest(folder_name)
            self.after(0, lambda: self._show_cloud_sync_dialog(candidates, folder_id, cloud_manifest))
        except Exception as e:
            err_msg = f"Google Drive kontrol hatası:\n{e}"
            self.log(f"HATA: {err_msg}")
            self.after(0, lambda m=err_msg: self._on_export_error(m))

    def _show_cloud_sync_dialog(self, candidates, folder_id, cloud_manifest):
        self.exp_progress.stop()
        self.exp_progress.config(mode="determinate", value=0)
        self.btn_start_export.config(state="normal")
        self.btn_cloud_export.config(state="normal")
        self.exp_status_lbl.config(text="Güncellik kontrolü tamamlandı. Onay bekleniyor...")

        cloud_items = cloud_manifest.get("items", {})

        dlg = tk.Toplevel(self)
        dlg.title("Google Drive - Proje Bazlı Güncellik Kontrolü")
        dlg.geometry("840x520")
        dlg.transient(self)
        dlg.grab_set()

        p = self.palette
        ttk.Label(
            dlg,
            text="Aşağıda yerel bilgisayarınızdaki öğeler ile Google Drive'daki yedeklerin son güncelleme tarihleri karşılaştırılmıştır:",
            font=(UI_FONT, 9, "bold"), foreground=p["text_primary"], padding=[12, 10], anchor="w"
        ).pack(fill="x")

        list_frame = ttk.Frame(dlg, padding=8)
        list_frame.pack(fill="both", expand=True)

        canvas = tk.Canvas(list_frame, borderwidth=0, highlightthickness=0, bg=p["canvas_bg"])
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=p["canvas_bg"])
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win_id, width=e.width))
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        hdr = tk.Frame(inner, bg=p["group_hdr_bg"], highlightthickness=1, highlightbackground=p["group_border"], bd=0)
        hdr.pack(fill="x", pady=(0, 4))
        tk.Label(hdr, text="Seç", width=5, font=(UI_FONT, 9, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4, pady=4)
        tk.Label(hdr, text="Proje / Öğe", width=30, anchor="w", font=(UI_FONT, 9, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4)
        tk.Label(hdr, text="Yerel Tarih", width=16, anchor="w", font=(UI_FONT, 9, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4)
        tk.Label(hdr, text="Bulut Tarih", width=16, anchor="w", font=(UI_FONT, 9, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4)
        tk.Label(hdr, text="Güncellik Durumu", anchor="w", font=(UI_FONT, 9, "bold"), fg=p["group_hdr_fg"], bg=p["group_hdr_bg"]).pack(side="left", padx=4, fill="x", expand=True)

        sync_choices = []
        for idx, item in enumerate(candidates):
            item_id = item["id"]
            local_ts = item.get("last_modified", 0)
            c_info = cloud_items.get(item_id)
            cloud_ts = c_info.get("last_modified", 0) if c_info else 0

            if not c_info:
                status_txt = "🆕 Bulutta yok (Yüklenecek)"
                status_clr = p["accent_blue"]
                default_chk = True
            elif local_ts > cloud_ts + 5:
                status_txt = "🟢 Yerel daha güncel (Önerilen)"
                status_clr = p["accent_green"]
                default_chk = True
            elif cloud_ts > local_ts + 5:
                status_txt = "🔴 Bulut daha güncel! (Dikkat)"
                status_clr = p["accent_red"]
                default_chk = False
            else:
                status_txt = "🟡 Eşit / Güncel"
                status_clr = p["accent_muted"]
                default_chk = False

            var = tk.BooleanVar(value=default_chk)
            sync_choices.append((item, var))

            if idx > 0:
                tk.Frame(inner, height=1, bg=p["divider"]).pack(fill="x", padx=6)

            rbg = p["row_even"] if idx % 2 == 0 else p["row_odd"]
            row = tk.Frame(inner, bg=rbg)
            row.pack(fill="x", pady=3)

            ttk.Checkbutton(row, variable=var).pack(side="left", padx=(10, 12))
            tk.Label(row, text=item["name"][:34], width=30, anchor="w", font=(UI_FONT, 9), fg=p["text_primary"], bg=rbg).pack(side="left", padx=4)
            tk.Label(row, text=format_timestamp(local_ts), width=16, anchor="w", font=(UI_FONT, 8), fg=p["text_secondary"], bg=rbg).pack(side="left", padx=4)
            tk.Label(row, text=format_timestamp(cloud_ts) if c_info else "-", width=16, anchor="w", font=(UI_FONT, 8), fg=p["text_secondary"], bg=rbg).pack(side="left", padx=4)
            tk.Label(row, text=status_txt, anchor="w", font=(UI_FONT, 8, "bold"), fg=status_clr, bg=rbg).pack(side="left", padx=4, fill="x", expand=True)

        bot = ttk.Frame(dlg, padding=10)
        bot.pack(fill="x")

        def _confirm_upload():
            to_upload = [it for it, v in sync_choices if v.get()]
            if not to_upload:
                messagebox.showinfo("Bilgi", "Yüklenecek hiçbir öğe seçilmedi.")
                return
            dlg.destroy()
            self._start_cloud_upload(to_upload, folder_id, cloud_manifest)

        ttk.Button(bot, text="İptal", command=dlg.destroy).pack(side="right", padx=6)
        ttk.Button(bot, text="✅ Onayla ve Buluta Yükle", style="Action.TButton", command=_confirm_upload).pack(side="right", padx=6)

    def _start_cloud_upload(self, items_to_upload, folder_id, cloud_manifest):
        self.btn_start_export.config(state="disabled")
        self.btn_cloud_export.config(state="disabled")
        self.exp_progress.config(mode="determinate", value=0)
        threading.Thread(
            target=self._run_cloud_upload_thread,
            args=(items_to_upload, folder_id, cloud_manifest, False),
            daemon=True
        ).start()

    def _run_cloud_upload_thread(self, items_to_upload, folder_id, cloud_manifest, silent=False):
        temp_root = tempfile.mkdtemp(prefix="agy_cloud_up_")
        t_start = time.time()
        try:
            skip_heavy = self.exp_skip_heavy_var.get()
            cloud_items_dict = cloud_manifest.setdefault("items", {})
            total_uploaded = 0
            total_skipped = 0

            self.log(f"Google Drive bulut yedeklemesi başladı ({len(items_to_upload)} ana öğe)...")

            for idx, item in enumerate(items_to_upload, 1):
                if not silent:
                    self._update_status(f"Buluta hazırlanıyor ({idx}/{len(items_to_upload)}): {item['name']}...")
                item_stage = os.path.join(temp_root, f"stage_{idx}")
                os.makedirs(item_stage, exist_ok=True)

                if item["type"] == "conversations_bundle":
                    entry = self._package_selected_conversations(item["conv_items"], item_stage)
                else:
                    entry = self._package_single_item_to_dir(item, item_stage, skip_heavy=skip_heavy)

                if not entry:
                    continue

                if item["type"] in ("brain", "config"):
                    zip_filename = f"{item['id']}.zip"
                    zip_path = os.path.join(temp_root, zip_filename)

                    def _czip_prog(d_bytes, t_bytes, d_files, t_files, i_idx=idx, i_tot=len(items_to_upload), i_nm=item["name"]):
                        if not silent:
                            pct = int((d_bytes / t_bytes) * 100) if t_bytes > 0 else 0
                            self._set_exp_progress(d_bytes, t_bytes)
                            self._update_status(
                                f"({i_idx}/{i_tot}) {i_nm} paketleniyor %{pct} "
                                f"({d_bytes/(1024*1024):.1f} / {t_bytes/(1024*1024):.1f} MB)..."
                            )

                    zip_directory(item_stage, zip_path, progress_cb=_czip_prog, log_cb=self.log)
                    z_size = max(os.path.getsize(zip_path), 1)
                    z_sent = [0]

                    def _zchunk(delta, zs=z_size, zref=z_sent, i_idx=idx, i_tot=len(items_to_upload), i_nm=item["name"]):
                        zref[0] = min(zs, zref[0] + delta)
                        if not silent:
                            self._set_exp_progress(zref[0], zs)
                            self._update_status(
                                f"({i_idx}/{i_tot}) {i_nm} -> {zref[0]/(1024*1024):.1f} / {zs/(1024*1024):.1f} MB yükleniyor..."
                            )

                    uploaded = self.gdrive.upload_or_update_file(
                        zip_path, zip_filename, folder_id, mime_type="application/zip", chunk_cb=_zchunk
                    )
                    total_uploaded += 1
                    entry["storage_mode"] = "zip"
                    entry["zip_file"] = zip_filename
                    entry["drive_file_id"] = uploaded["id"]
                    entry.pop("drive_folder_id", None)
                    self._set_exp_progress(idx, len(items_to_upload))
                    self.log(f"Drive paket yüklendi: {zip_filename}")
                else:
                    rel_dir = os.path.join(item_stage, entry["rel_path"].replace("/", os.sep))
                    remote_item_folder_id = self.gdrive.ensure_folder_path(entry["rel_path"], folder_id)

                    def _cb(msg, i_idx=idx, i_total=len(items_to_upload), i_name=item["name"]):
                        if not silent:
                            self._update_status(f"({i_idx}/{i_total}) {i_name} -> {msg}")

                    def _pcb(done, tot):
                        if not silent:
                            self._set_exp_progress(done, tot)

                    u_cnt, s_cnt = self.gdrive.upload_directory(rel_dir, remote_item_folder_id, status_cb=_cb, progress_cb=_pcb)
                    total_uploaded += u_cnt
                    total_skipped += s_cnt
                    self.log(f"Drive klasör senkronize edildi: {item['name']} (Yüklenen: {u_cnt}, Atlanan: {s_cnt})")

                    entry["storage_mode"] = "folder"
                    entry["drive_folder_id"] = remote_item_folder_id
                    entry.pop("zip_file", None)
                    entry.pop("drive_file_id", None)

                entry["uploaded_at"] = datetime.datetime.now().isoformat()
                cloud_items_dict[item["id"]] = entry

            cloud_manifest["app_version"] = APP_VERSION
            cloud_manifest["updated_at"] = datetime.datetime.now().isoformat()
            cloud_manifest["updated_by_user"] = get_current_username()
            if not silent:
                self._update_status("Bulut manifest dosyası güncelleniyor...")
            self.gdrive.save_cloud_manifest(folder_id, cloud_manifest, temp_root)

            elapsed = time.time() - t_start
            self.log(f"Bulut yedekleme tamamlandı ({elapsed:.1f} sn). Yüklenen: {total_uploaded}, Atlanan: {total_skipped}")

            if not silent:
                self.after(0, lambda: self._on_cloud_upload_success(len(items_to_upload), total_uploaded, total_skipped, elapsed))
        except Exception as e:
            err_msg = f"Bulut yükleme hatası:\n{e}"
            self.log(f"HATA (Bulut Yükleme): {e}")
            if not silent:
                self.after(0, lambda m=err_msg: self._on_export_error(m))
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def _on_cloud_upload_success(self, count, uploaded_files=0, skipped_files=0, elapsed=0):
        self.exp_progress.config(mode="determinate", value=100)
        self.btn_start_export.config(state="normal")
        self.btn_cloud_export.config(state="normal")
        self.exp_status_lbl.config(text=f"☁️ Google Drive klasör yedeklemesi tamamlandı! ({elapsed:.1f} sn)")
        messagebox.showinfo(
            "Bulut Yedekleme Başarılı",
            f"Seçilen {count} öğe Google Drive üzerindeki '{self.set_drive_folder_var.get()}' klasörüne ({elapsed:.1f} saniyede) yedeklendi.\n\n"
            f"• Yüklenen/güncellenen dosya: {uploaded_files}\n"
            f"• Değişmediği için atlanan dosya: {skipped_files}"
        )

    # =========================================================================
    # İÇE AKTAR (IMPORT) SEKMESİ
    # =========================================================================
    def _build_import_tab(self):
        action_frame = ttk.Frame(self.import_tab, padding=8)
        action_frame.pack(side="bottom", fill="x", padx=10, pady=(2, 6))

        self.imp_progress = ttk.Progressbar(action_frame, mode="determinate", maximum=100)
        self.imp_progress.pack(fill="x", pady=(0, 6))

        bot_row = ttk.Frame(action_frame)
        bot_row.pack(fill="x")

        self.imp_status_lbl = ttk.Label(bot_row, text="Yedek klasörü, ZIP dosyası veya Google Drive seçerek tarama yapabilirsiniz.", style="Status.TLabel")
        self.imp_status_lbl.pack(side="left", padx=2, fill="x", expand=True)

        self.btn_start_import = ttk.Button(bot_row, text="📥 İçe Aktarmayı Başlat", style="Action.TButton", command=self.start_import)
        self.btn_start_import.pack(side="right", padx=2)

        paths_group = ttk.LabelFrame(self.import_tab, text=" Kaynak Yedek (Klasör / ZIP / Bulut) ve Hedef Konum ", padding=8)
        paths_group.pack(side="top", fill="x", padx=10, pady=5)

        lbl1 = ttk.Label(paths_group, text="Yedek Kaynağı:")
        lbl1.grid(row=0, column=0, sticky="w", pady=2)
        self.imp_src_var = tk.StringVar(value="")
        ttk.Entry(paths_group, textvariable=self.imp_src_var, width=48).grid(row=0, column=1, padx=6, pady=2, sticky="we")

        src_btns = ttk.Frame(paths_group)
        src_btns.grid(row=0, column=2, padx=2, pady=2)
        ttk.Button(src_btns, text="Klasör Seç...", command=self._browse_imp_src).pack(side="left", padx=1)
        ttk.Button(src_btns, text="📦 ZIP Seç...", command=self._browse_imp_zip).pack(side="left", padx=1)

        lbl2 = ttk.Label(paths_group, text="Hedef Antigravity (.gemini):")
        lbl2.grid(row=1, column=0, sticky="w", pady=2)
        self.imp_dest_var = tk.StringVar(value=self.settings.get("gemini_path", self.default_gemini_path))
        ttk.Entry(paths_group, textvariable=self.imp_dest_var, width=48).grid(row=1, column=1, padx=6, pady=2, sticky="we")
        ttk.Button(paths_group, text="Gözat...", command=self._browse_imp_dest).grid(row=1, column=2, padx=2, pady=2, sticky="w")

        paths_group.columnconfigure(1, weight=1)

        imp_scan_row = ttk.Frame(paths_group)
        imp_scan_row.grid(row=2, column=1, columnspan=2, sticky="we", pady=(6, 2))
        ttk.Button(imp_scan_row, text="🔍 Yerel / ZIP Yedeğini Tara", command=self.scan_import_items).pack(side="left")
        ttk.Button(imp_scan_row, text="☁️ Buluttan Tara (Google Drive)", command=self.scan_cloud_import_items).pack(side="left", padx=8)

        items_group = ttk.LabelFrame(self.import_tab, text=" İçe Aktarılacak Öğeler (Arama & Güncellik Karşılaştırması) ", padding=6)
        items_group.pack(side="top", fill="both", expand=True, padx=10, pady=4)

        sel_btn_frame = ttk.Frame(items_group)
        sel_btn_frame.pack(fill="x", pady=(0, 4))

        ttk.Button(sel_btn_frame, text="Tümünü Seç", command=lambda: self._set_all_import(True)).pack(side="left", padx=2)
        ttk.Button(sel_btn_frame, text="Tümünü Kaldır", command=lambda: self._set_all_import(False)).pack(side="left", padx=2)

        ttk.Label(sel_btn_frame, text="🔎 Ara:").pack(side="left", padx=(12, 3))
        self.imp_search_var = tk.StringVar()
        self.imp_search_var.trace_add("write", lambda *_: self._render_import_view())
        ttk.Entry(sel_btn_frame, textvariable=self.imp_search_var, width=22).pack(side="left", padx=2)

        self.imp_summary_lbl = ttk.Label(sel_btn_frame, text="Kaynak seçip tarama yapın.", font=(UI_FONT, 9, "italic"))
        self.imp_summary_lbl.pack(side="right", padx=6)

        canvas_container = ttk.Frame(items_group)
        canvas_container.pack(fill="both", expand=True)

        self.imp_canvas = tk.Canvas(canvas_container, borderwidth=0, highlightthickness=0, bg=self.palette["canvas_bg"])
        scrollbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.imp_canvas.yview)
        self.imp_scroll_frame = tk.Frame(self.imp_canvas, bg=self.palette["canvas_bg"])

        self.imp_scroll_frame.bind(
            "<Configure>",
            lambda e: self.imp_canvas.configure(scrollregion=self.imp_canvas.bbox("all"))
        )

        self.imp_canvas_window = self.imp_canvas.create_window((0, 0), window=self.imp_scroll_frame, anchor="nw")
        self.imp_canvas.configure(yscrollcommand=scrollbar.set)

        self.imp_canvas.bind("<Configure>", lambda e: self.imp_canvas.itemconfig(self.imp_canvas_window, width=e.width))
        self._bind_mousewheel(self.imp_canvas, self.imp_scroll_frame)

        self.imp_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _browse_imp_src(self):
        d = filedialog.askdirectory(title="Yedek Klasörünü Seçin")
        if d:
            self.imp_src_var.set(d)
            self.scan_import_items()

    def _browse_imp_zip(self):
        f = filedialog.askopenfilename(title="ZIP Yedek Dosyasını Seçin", filetypes=[("ZIP Dosyaları", "*.zip")])
        if f:
            self.imp_src_var.set(f)
            self.scan_import_items()

    def _browse_imp_dest(self):
        d = filedialog.askdirectory(title="Hedef .gemini Klasörünü Seçin", initialdir=self.imp_dest_var.get())
        if d:
            self.imp_dest_var.set(d)

    def _set_all_import(self, val):
        for item in self.import_items:
            item["var"].set(val)
        self._update_import_summary()

    def _set_group_import(self, group_name, val):
        for item in self.import_items:
            if item.get("group") == group_name:
                item["var"].set(val)
        self._update_import_summary()

    def _update_import_summary(self):
        selected = [i for i in self.import_items if i["var"].get()]
        total_size = sum(i["size"] for i in selected)
        self.imp_summary_lbl.config(
            text=f"Seçilen: {len(selected)} / {len(self.import_items)} öğe ({format_size(total_size)})"
        )

    def _compute_local_compare_note(self, item_obj):
        dest_gemini = self.imp_dest_var.get().strip()
        itype = item_obj.get("type")
        folder_name = item_obj.get("folder_name")
        local_path = None
        excl_sys = True
        if itype in ("scratch_project", "custom_project") and folder_name:
            local_path = os.path.join(dest_gemini, "antigravity", "scratch", folder_name)
            excl_sys = False
        elif itype == "config":
            local_path = os.path.join(dest_gemini, "config")
        elif itype == "brain":
            local_path = os.path.join(dest_gemini, "antigravity", "brain")
        elif itype == "annotations":
            local_path = os.path.join(dest_gemini, "antigravity", "annotations")
        elif itype == "knowledge":
            local_path = os.path.join(dest_gemini, "antigravity", "knowledge")
        elif itype == "media_cas":
            local_path = os.path.join(dest_gemini, "antigravity", "media_cas")
        elif itype == "gemini_root_docs":
            root_mtimes = []
            for fn in ("AGENTS.md", "GEMINI.md"):
                fp = os.path.join(dest_gemini, fn)
                if os.path.isfile(fp):
                    try:
                        root_mtimes.append(os.path.getmtime(fp))
                    except Exception:
                        pass
            if root_mtimes:
                local_mtime = max(root_mtimes)
                b_mtime = item_obj.get("last_modified", 0)
                if b_mtime > local_mtime + 5:
                    item_obj["compare_note"] = f"🟢 Yedek daha güncel (Yerel: {format_timestamp(local_mtime)})"
                    item_obj["compare_color"] = self.palette["accent_green"]
                elif local_mtime > b_mtime + 5:
                    item_obj["compare_note"] = f"🔴 Yerel daha güncel! (Yerel: {format_timestamp(local_mtime)})"
                    item_obj["compare_color"] = self.palette["accent_red"]
                else:
                    item_obj["compare_note"] = f"🟡 Yerel ile eşit ({format_timestamp(local_mtime)})"
                    item_obj["compare_color"] = self.palette["accent_muted"]
            else:
                item_obj["compare_note"] = "🆕 Bu bilgisayarda yok"
                item_obj["compare_color"] = self.palette["accent_blue"]
            return

        if local_path and os.path.exists(local_path):
            _, local_mtime = get_dir_stats(local_path, exclude_system=excl_sys, skip_heavy=False)
            b_mtime = item_obj.get("last_modified", 0)
            if b_mtime > local_mtime + 5:
                item_obj["compare_note"] = f"🟢 Yedek daha güncel (Yerel: {format_timestamp(local_mtime)})"
                item_obj["compare_color"] = self.palette["accent_green"]
            elif local_mtime > b_mtime + 5:
                item_obj["compare_note"] = f"🔴 Yerel daha güncel! (Yerel: {format_timestamp(local_mtime)})"
                item_obj["compare_color"] = self.palette["accent_red"]
            else:
                item_obj["compare_note"] = f"🟡 Yerel ile eşit ({format_timestamp(local_mtime)})"
                item_obj["compare_color"] = self.palette["accent_muted"]
        else:
            item_obj["compare_note"] = "🆕 Bu bilgisayarda yok"
            item_obj["compare_color"] = self.palette["accent_blue"]

    def scan_import_items(self):
        self.import_items.clear()
        self.import_project_items.clear()
        self.import_conv_items.clear()
        self.import_system_items.clear()

        src_path = self.imp_src_var.get().strip()
        if not src_path or not os.path.exists(src_path):
            self._render_import_view()
            return

        project_items = []
        system_items = []

        sys_item_types = ("config", "brain", "conversations_pack", "annotations", "knowledge", "media_cas", "gemini_root_docs")
        if src_path.lower().endswith(".zip") and os.path.isfile(src_path):
            self.import_mode = "zip"
            try:
                with zipfile.ZipFile(src_path, "r") as zf:
                    if "backup_manifest.json" not in zf.namelist():
                        messagebox.showerror("Hata", "Seçilen ZIP dosyasında 'backup_manifest.json' bulunamadı.")
                        return
                    manifest = json.loads(zf.read("backup_manifest.json").decode("utf-8"))
                    for it in manifest.get("items", []):
                        group = it.get("group") or ("system" if it.get("type") in sys_item_types else "projects")
                        item_obj = {
                            "id": it.get("id"),
                            "name": it.get("name", it.get("rel_path")),
                            "desc": it.get("desc", ""),
                            "group": group,
                            "type": it.get("type"),
                            "folder_name": it.get("folder_name"),
                            "rel_path": it.get("rel_path"),
                            "full_path": src_path,
                            "size": it.get("size", 0),
                            "last_modified": it.get("last_modified", 0),
                            "deletable": False,
                            "var": tk.BooleanVar(value=True)
                        }
                        self._compute_local_compare_note(item_obj)
                        if group == "projects":
                            project_items.append(item_obj)
                        else:
                            system_items.append(item_obj)
            except Exception as e:
                messagebox.showerror("ZIP Okuma Hatası", f"ZIP dosyası okunamadı:\n{e}")
                return
        else:
            self.import_mode = "local"
            manifest_path = os.path.join(src_path, "backup_manifest.json")
            if os.path.exists(manifest_path):
                try:
                    with open(manifest_path, "r", encoding="utf-8") as f:
                        manifest = json.load(f)
                    for it in manifest.get("items", []):
                        it_path = os.path.join(src_path, it["rel_path"])
                        if os.path.exists(it_path):
                            group = it.get("group") or ("system" if it.get("type") in sys_item_types else "projects")
                            sz, mtime = get_dir_stats(it_path, exclude_system=(group != "projects"), skip_heavy=False)
                            item_obj = {
                                "id": it.get("id"),
                                "name": it.get("name", os.path.basename(it_path)),
                                "desc": it.get("desc", ""),
                                "group": group,
                                "type": it.get("type"),
                                "folder_name": it.get("folder_name"),
                                "rel_path": it.get("rel_path"),
                                "full_path": it_path,
                                "size": it.get("size", sz),
                                "last_modified": it.get("last_modified", mtime),
                                "deletable": (group == "projects" and it.get("type") != "scratch_loose_files"),
                                "var": tk.BooleanVar(value=True)
                            }
                            self._compute_local_compare_note(item_obj)
                            if group == "projects":
                                project_items.append(item_obj)
                            else:
                                system_items.append(item_obj)
                except Exception as e:
                    messagebox.showerror("Hata", f"Yedek manifest dosyası okunamadı: {e}")
                    return
            else:
                for entry in os.listdir(src_path):
                    full_p = os.path.join(src_path, entry)
                    low = entry.lower()
                    if low == "backup_manifest.json" or ((low.startswith("antigravitymigrator") or low.startswith("antigravity-migrator")) and (low.endswith(".exe") or low.endswith(".py") or low.endswith(".app"))):
                        continue
                    if os.path.isdir(full_p):
                        low = entry.lower()
                        sys_types = ("config", "brain", "conversations_data", "annotations", "knowledge", "media_cas", "gemini_root_docs")
                        group = "system" if low in sys_types else "projects"
                        sz, mtime = get_dir_stats(full_p, exclude_system=(group != "projects"), skip_heavy=False)
                        itype = "conversations_pack" if low == "conversations_data" else (low if low in sys_types else "scratch_project")
                        item_obj = {
                            "id": entry,
                            "name": f"📁 {entry}",
                            "desc": "Yedek Klasörü",
                            "group": group,
                            "type": itype,
                            "folder_name": entry,
                            "rel_path": entry,
                            "full_path": full_p,
                            "size": sz,
                            "last_modified": mtime,
                            "deletable": (group == "projects"),
                            "var": tk.BooleanVar(value=True)
                        }
                        self._compute_local_compare_note(item_obj)
                        if group == "projects":
                            project_items.append(item_obj)
                        else:
                            system_items.append(item_obj)

        project_items.sort(key=lambda x: x.get("last_modified", 0), reverse=True)
        self.import_project_items = project_items
        self.import_system_items = system_items
        self.import_items = project_items + system_items

        self._render_import_view()
        self.imp_status_lbl.config(text=f"İncelendi: {len(project_items)} proje, {len(system_items)} sistem verisi bulundu.")

    def scan_cloud_import_items(self):
        if not self.gdrive.is_authenticated():
            messagebox.showwarning(
                "Google Drive Bağlı Değil",
                "Buluttaki yedekleri görmek için önce '⚙️ Ayarlar & Bulut' sekmesinden Google hesabınıza giriş yapın."
            )
            self.notebook.select(self.settings_tab)
            return

        self.imp_status_lbl.config(text="Google Drive'daki yedekler taranıyor...")
        self.imp_progress.config(mode="indeterminate")
        self.imp_progress.start(10)

        threading.Thread(target=self._scan_cloud_import_thread, daemon=True).start()

    def _scan_cloud_import_thread(self):
        try:
            folder_name = self.set_drive_folder_var.get().strip() or "Antigravity_Cloud_Backup"
            folder_id, cloud_manifest = self.gdrive.get_cloud_manifest(folder_name)
            self.after(0, lambda: self._on_cloud_import_scanned(folder_id, cloud_manifest))
        except Exception as e:
            err_msg = f"Google Drive tarama hatası:\n{e}"
            self.after(0, lambda m=err_msg: self._on_import_error(m))

    def _on_cloud_import_scanned(self, folder_id, cloud_manifest):
        self.imp_progress.stop()
        self.imp_progress.config(mode="determinate", value=0)
        self.import_items.clear()
        self.import_project_items.clear()
        self.import_system_items.clear()

        self.import_mode = "cloud"
        self.cloud_folder_id = folder_id
        self.cloud_manifest_cache = cloud_manifest
        self.imp_src_var.set(f"☁️ Google Drive / {self.set_drive_folder_var.get()}")

        project_items = []
        system_items = []

        sys_item_types = ("config", "brain", "conversations_pack", "annotations", "knowledge", "media_cas", "gemini_root_docs")
        for item_id, it in cloud_manifest.get("items", {}).items():
            group = it.get("group") or ("system" if it.get("type") in sys_item_types else "projects")
            item_obj = {
                "id": item_id,
                "name": it.get("name", item_id),
                "desc": it.get("desc", ""),
                "group": group,
                "type": it.get("type"),
                "folder_name": it.get("folder_name"),
                "rel_path": it.get("rel_path"),
                "storage_mode": it.get("storage_mode", "zip" if it.get("zip_file") else "folder"),
                "drive_folder_id": it.get("drive_folder_id"),
                "drive_file_id": it.get("drive_file_id"),
                "zip_file": it.get("zip_file"),
                "size": it.get("size", 0),
                "last_modified": it.get("last_modified", 0),
                "deletable": False,
                "var": tk.BooleanVar(value=True)
            }
            self._compute_local_compare_note(item_obj)
            if group == "projects":
                project_items.append(item_obj)
            else:
                system_items.append(item_obj)

        project_items.sort(key=lambda x: x.get("last_modified", 0), reverse=True)
        self.import_project_items = project_items
        self.import_system_items = system_items
        self.import_items = project_items + system_items

        self._render_import_view()
        self.imp_status_lbl.config(text=f"Bulut incelendi: {len(project_items)} proje, {len(system_items)} sistem verisi bulundu.")

    def _render_import_view(self):
        for widget in self.imp_scroll_frame.winfo_children():
            widget.destroy()

        q = self.imp_search_var.get().strip().lower() if hasattr(self, "imp_search_var") else ""

        def _filter(lst):
            if not q:
                return lst
            return [i for i in lst if q in i["name"].lower() or q in i.get("desc", "").lower()]

        p_vis = _filter(self.import_project_items)
        s_vis = _filter(self.import_system_items)

        if not (p_vis or s_vis):
            ttk.Label(self.imp_scroll_frame, text="Bu kaynakta veya aramada öğe bulunamadı.", foreground=self.palette["accent_red"]).pack(anchor="w", padx=10, pady=10)
        else:
            self._render_group_ui(
                parent=self.imp_scroll_frame,
                group_title="📁 YEDEKLENMİŞ PROJELER (En Güncel Üstte)",
                group_id="projects",
                items=p_vis,
                is_export=False
            )
            self._render_group_ui(
                parent=self.imp_scroll_frame,
                group_title="⚙️ YEDEKLENMİŞ SİSTEM & YAPILANDIRMA VERİLERİ",
                group_id="system",
                items=s_vis,
                is_export=False
            )

        self._update_import_summary()

    def _set_imp_progress(self, done, total):
        pct = int((done / total) * 100) if total > 0 else 0
        self.after(0, lambda p=pct: self.imp_progress.config(mode="determinate", value=p))

    def start_import(self):
        selected_items = [i for i in self.import_items if i["var"].get()]
        if not selected_items:
            messagebox.showwarning("Seçim Yok", "Lütfen içe aktarmak için en az bir öğe seçin!")
            return

        dest_gemini = self.imp_dest_var.get().strip()
        if not dest_gemini:
            messagebox.showwarning("Hedef Eksik", "Lütfen Antigravity (.gemini) hedef konumunu belirtin!")
            return

        has_conv = any(i.get("type") == "conversations_pack" for i in selected_items)
        if has_conv and is_antigravity_running():
            ans = messagebox.askyesno(
                "Antigravity Açık Görünüyor",
                "Konuşma veritabanlarını (conversations / conversation_summaries.db) güvenle birleştirebilmek için "
                "Antigravity uygulamasının kapalı olması gerekir.\n\n"
                "Lütfen Antigravity'yi kapatıp devam edin. Yine de devam etmek istiyor musunuz?"
            )
            if not ans:
                return

        config_restore_mode = "overwrite"
        has_config = any(i.get("type") == "config" for i in selected_items)
        has_root_docs = any(i.get("type") == "gemini_root_docs" for i in selected_items)
        target_config_dir = os.path.join(dest_gemini, "config")
        existing_config = has_config and os.path.isdir(target_config_dir) and any(os.scandir(target_config_dir))
        existing_root_docs = has_root_docs and any(
            os.path.isfile(os.path.join(dest_gemini, fn)) for fn in ("AGENTS.md", "GEMINI.md")
        )
        if existing_config or existing_root_docs:
            ans = messagebox.askyesnocancel(
                "Mevcut Yapılandırma Bulundu",
                "Hedef bilgisayarda zaten mevcut yapılandırma dosyaları (config/ ve/veya AGENTS.md / GEMINI.md) var.\n\n"
                "config.json, mcp_config.json, AGENTS.md ve outside-of-project.json gibi aynı adlı dosyaların "
                "üzerine yazılmasını nasıl yönetmek istersiniz?\n\n"
                "• EVET (Birleştir — Önerilen): Mevcut dosyalar korunur; yalnızca yeni dosyalar (yeni projeler, eklentiler, beceriler) eklenir.\n"
                "• HAYIR (Yedekle ve Üzerine Yaz): Önce mevcut config/ için tarih damgalı güvenlik yedeği (config.bak_<tarih>) alınır, ardından yedekteki dosyalar üzerine yazılır.\n"
                "• İPTAL: İçe aktarmadan vazgeç."
            )
            if ans is None:
                return
            config_restore_mode = "merge" if ans else "backup_overwrite"

        self.btn_start_import.config(state="disabled")
        self.imp_progress.config(mode="determinate", value=0)
        self.imp_status_lbl.config(text="İçe aktarma başlatılıyor...")

        threading.Thread(
            target=self._run_import_thread,
            args=(selected_items, dest_gemini, config_restore_mode),
            daemon=True
        ).start()

    def _restore_from_extracted_dir(self, item, source_dir, dest_gemini, progress_cb=None, config_restore_mode="overwrite", config_summary=None):
        agy_dest = os.path.join(dest_gemini, "antigravity")
        target_scratch = os.path.join(agy_dest, "scratch")
        target_brain = os.path.join(agy_dest, "brain")
        target_config = os.path.join(dest_gemini, "config")
        target_conv = os.path.join(agy_dest, "conversations")
        target_summaries_db = os.path.join(agy_dest, "conversation_summaries.db")
        target_annotations = os.path.join(agy_dest, "annotations")
        target_knowledge = os.path.join(agy_dest, "knowledge")
        target_media_cas = os.path.join(agy_dest, "media_cas")

        itype = item.get("type")
        merge_info = None

        if itype == "config":
            if config_restore_mode == "merge":
                stats = {"copied": 0, "skipped": 0}
                safe_copy_tree(source_dir, target_config, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_existing=True, skip_heavy=False, stats_out=stats)
                self.log(f"config birleştirme: {stats['copied']} yeni dosya eklendi, {stats['skipped']} mevcut dosya korundu.")
                if config_summary is not None:
                    config_summary.append(f"config/ birleştirildi: {stats['copied']} yeni eklendi, {stats['skipped']} mevcut korundu")
            else:
                if config_restore_mode == "backup_overwrite" and os.path.isdir(target_config):
                    bak_path = backup_existing_path(target_config)
                    if bak_path:
                        self.log(f"Mevcut config/ yedeği alındı: {bak_path}")
                        if config_summary is not None:
                            config_summary.append(f"Mevcut config/ yedeği: {os.path.basename(bak_path)}")
                safe_copy_tree(source_dir, target_config, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_existing=False, skip_heavy=False)
        elif itype == "brain":
            safe_copy_tree(source_dir, target_brain, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
        elif itype == "annotations":
            safe_copy_tree(source_dir, target_annotations, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
        elif itype == "knowledge":
            safe_copy_tree(source_dir, target_knowledge, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
        elif itype == "media_cas":
            safe_copy_tree(source_dir, target_media_cas, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_heavy=False)
        elif itype == "gemini_root_docs":
            os.makedirs(dest_gemini, exist_ok=True)
            copied_d = 0
            skipped_d = 0
            for fn in os.listdir(source_dir):
                sf = os.path.join(source_dir, fn)
                df = os.path.join(dest_gemini, fn)
                if os.path.isfile(sf):
                    if config_restore_mode == "merge" and os.path.exists(df):
                        skipped_d += 1
                    else:
                        if config_restore_mode == "backup_overwrite" and os.path.isfile(df):
                            bak_doc = backup_existing_path(df)
                            if bak_doc:
                                self.log(f"Mevcut {fn} yedeği alındı: {bak_doc}")
                                if config_summary is not None:
                                    config_summary.append(f"Mevcut {fn} yedeği: {os.path.basename(bak_doc)}")
                        shutil.copy2(sf, df)
                        copied_d += 1
                    if progress_cb:
                        progress_cb()
            if config_restore_mode == "merge" and config_summary is not None:
                config_summary.append(f"Kök talimatlar: {copied_d} yeni eklendi, {skipped_d} mevcut korundu")
        elif itype == "conversations_pack":
            src_conv_dir = os.path.join(source_dir, "conversations")
            if os.path.exists(src_conv_dir):
                safe_copy_tree(src_conv_dir, target_conv, log_cb=self.log, progress_cb=progress_cb, exclude_system=True, skip_existing=True, skip_heavy=False)
            src_sum_db = os.path.join(source_dir, "conversation_summaries.db")
            if os.path.exists(src_sum_db):
                self._update_imp_status("Konuşma veritabanları SQLite ile birleştiriliyor...")
                merge_info = merge_conversation_summaries_db(src_sum_db, target_summaries_db)
                self.log(f"SQLite birleştirme: {merge_info[0]} yeni eklendi, toplam {merge_info[1]} konuşma.")
        elif itype in ("scratch_project", "custom_project"):
            folder_name = item.get("folder_name", os.path.basename(source_dir))
            safe_copy_tree(source_dir, os.path.join(target_scratch, folder_name), log_cb=self.log, progress_cb=progress_cb, exclude_system=False, skip_heavy=False)
        elif itype == "scratch_loose_files":
            os.makedirs(target_scratch, exist_ok=True)
            for fn in os.listdir(source_dir):
                sf = os.path.join(source_dir, fn)
                if os.path.isfile(sf):
                    shutil.copy2(sf, os.path.join(target_scratch, fn))
                    if progress_cb:
                        progress_cb()
        else:
            folder_name = os.path.basename(source_dir)
            safe_copy_tree(source_dir, os.path.join(target_scratch, folder_name), log_cb=self.log, progress_cb=progress_cb, exclude_system=False, skip_heavy=False)

        return merge_info

    def _run_import_thread(self, selected_items, dest_gemini, config_restore_mode="overwrite"):
        temp_extract = None
        t_start = time.time()
        try:
            merge_info = None
            config_summary = []
            self.log(f"İçe aktarma başladı ({len(selected_items)} öğe, mod: {self.import_mode}, config: {config_restore_mode})...")

            if self.import_mode == "zip":
                zip_path = self.imp_src_var.get().strip()
                temp_extract = tempfile.mkdtemp(prefix="agy_zip_imp_")
                self._update_imp_status("ZIP yedeği geçici dizine açılıyor...")
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(temp_extract)

                for idx, item in enumerate(selected_items, 1):
                    self._set_imp_progress(idx - 1, len(selected_items))
                    self._update_imp_status(f"Aktarılıyor ({idx}/{len(selected_items)}): {item['name']}...")
                    rel_dir = os.path.join(temp_extract, item["rel_path"].replace("/", os.sep))
                    if os.path.exists(rel_dir):
                        res = self._restore_from_extracted_dir(
                            item, rel_dir, dest_gemini,
                            config_restore_mode=config_restore_mode, config_summary=config_summary
                        )
                        if res is not None:
                            merge_info = res

            elif self.import_mode == "cloud":
                temp_extract = tempfile.mkdtemp(prefix="agy_cloud_imp_")
                folder_id = self.cloud_folder_id or self.gdrive.ensure_folder(self.set_drive_folder_var.get().strip() or "Antigravity_Cloud_Backup")
                for idx, item in enumerate(selected_items, 1):
                    self._update_imp_status(f"Buluttan indiriliyor ({idx}/{len(selected_items)}): {item['name']}...")
                    item_unpack = os.path.join(temp_extract, f"unpack_{idx}")

                    if item.get("storage_mode") == "folder" and item.get("drive_folder_id"):
                        def _dl_cb(msg, i_idx=idx, i_total=len(selected_items), i_name=item["name"]):
                            self._update_imp_status(f"({i_idx}/{i_total}) {i_name} -> {msg}")

                        def _dl_pcb(done, tot):
                            self._set_imp_progress(done, tot)

                        self.gdrive.download_directory(item["drive_folder_id"], item_unpack, status_cb=_dl_cb, progress_cb=_dl_pcb)
                        src_folder = item_unpack
                    else:
                        zip_name = item.get("zip_file") or f"{item['id']}.zip"
                        local_zip = os.path.join(temp_extract, zip_name)
                        self.gdrive.download_file(zip_name, folder_id, local_zip)
                        with zipfile.ZipFile(local_zip, "r") as zf:
                            zf.extractall(item_unpack)
                        src_folder = os.path.join(item_unpack, item["rel_path"].replace("/", os.sep))
                        self._set_imp_progress(idx, len(selected_items))

                    self._update_imp_status(f"Sisteme aktarılıyor ({idx}/{len(selected_items)}): {item['name']}...")
                    if os.path.exists(src_folder):
                        res = self._restore_from_extracted_dir(
                            item, src_folder, dest_gemini,
                            config_restore_mode=config_restore_mode, config_summary=config_summary
                        )
                        if res is not None:
                            merge_info = res

            else:
                total_files = sum(
                    count_copy_files(i["full_path"], exclude_system=(i.get("group") != "projects"), skip_heavy=False)
                    for i in selected_items
                )
                total_files = max(total_files, 1)
                done_c = [0]

                def _step():
                    done_c[0] += 1
                    self._set_imp_progress(done_c[0], total_files)

                for idx, item in enumerate(selected_items, 1):
                    pct = int((done_c[0] / total_files) * 100)
                    self._update_imp_status(f"%{pct} | Aktarılıyor ({idx}/{len(selected_items)}): {item['name']}...")
                    res = self._restore_from_extracted_dir(
                        item, item["full_path"], dest_gemini, progress_cb=_step,
                        config_restore_mode=config_restore_mode, config_summary=config_summary
                    )
                    if res is not None:
                        merge_info = res

            path_report = None
            if any(i.get("type") == "config" for i in selected_items):
                path_report = validate_restored_project_paths(dest_gemini)
                if path_report:
                    self.log(f"Proje yol doğrulaması ({len(path_report)} çalışma alanı yolu):")
                    for p_name, p_local, p_exists in path_report:
                        mark = "✓ bulundu" if p_exists else "⚠ bulunamadı"
                        self.log(f"  {mark}: {p_name} -> {p_local}")

            elapsed = time.time() - t_start
            self.log(f"İçe aktarma tamamlandı ({elapsed:.1f} sn).")
            self.after(0, lambda: self._on_import_success(dest_gemini, len(selected_items), merge_info, elapsed, path_report, config_summary))

        except Exception as e:
            err_msg = str(e)
            self.log(f"HATA (İçe Aktarma): {err_msg}")
            self.after(0, lambda m=err_msg: self._on_import_error(m))
        finally:
            if temp_extract and os.path.exists(temp_extract):
                shutil.rmtree(temp_extract, ignore_errors=True)

    def _update_imp_status(self, text):
        self.after(0, lambda t=text: self.imp_status_lbl.config(text=t))

    def _on_import_success(self, dest_gemini, count, merge_info=None, elapsed=0, path_report=None, config_summary=None):
        self.imp_progress.config(mode="determinate", value=100)
        self.btn_start_import.config(state="normal")
        self.imp_status_lbl.config(text=f"✅ İçe aktarma tamamlandı! ({elapsed:.1f} sn)")

        merge_msg = ""
        if merge_info is not None:
            added, total = merge_info
            merge_msg = f"\n\n💬 Konuşma Veritabanı Birleştirme:\n• Yeni eklenen konuşma: {added}\n• Toplam konuşma sayısı: {total}"

        cfg_msg = ""
        if config_summary:
            cfg_msg = "\n\n⚙️ Yapılandırma (config) Koruması:\n" + "\n".join(f"• {ln}" for ln in config_summary)

        report_msg = ""
        if path_report:
            lines = []
            for p_name, p_local, p_exists in path_report[:12]:
                mark = "✓" if p_exists else "⚠"
                st = "bulundu" if p_exists else "bulunamadı"
                lines.append(f"• {mark} {p_name} → {p_local} ({st})")
            if len(path_report) > 12:
                lines.append(f"• ... (+{len(path_report) - 12} diğer yol işlem günlüğünde)")
            report_msg = "\n\n📂 Proje Yol Doğrulaması (config/projects):\n" + "\n".join(lines)

        msg = (
            f"Harika! Seçtiğiniz {count} öğe ({elapsed:.1f} saniyede) bu bilgisayara aktarıldı.\n\n"
            f"Hedef Dizin: {dest_gemini}"
            f"{merge_msg}"
            f"{cfg_msg}"
            f"{report_msg}\n\n"
            f"Artık Antigravity'yi başlatıp tüm eski ve yeni konuşmalarınızla çalışmalarınıza devam edebilirsiniz!"
        )
        messagebox.showinfo("İçe Aktarma Tamamlandı", msg)

    def _on_import_error(self, err_msg):
        self.imp_progress.stop()
        self.btn_start_import.config(state="normal")
        self.imp_status_lbl.config(text="❌ Hata oluştu!")
        messagebox.showerror("İçe Aktarma Hatası", f"İşlem sırasında bir hata meydana geldi:\n\n{err_msg}")

    # =========================================================================
    # AYARLAR & BULUT SEKMESİ
    # =========================================================================
    def _build_settings_tab(self):
        container = ttk.Frame(self.settings_tab, padding=14)
        container.pack(fill="both", expand=True)

        # 1. Google Drive Hesap Ayarları
        drive_group = ttk.LabelFrame(container, text=" ☁️ Google Drive Bulut Yedeği Hesap Ayarları ", padding=12)
        drive_group.pack(fill="x", pady=(0, 12))

        self.gdrive_status_lbl = ttk.Label(drive_group, text="Durum: Kontrol ediliyor...", font=(UI_FONT, 10, "bold"))
        self.gdrive_status_lbl.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        has_auto_secrets = bool(get_embedded_client_secrets_path())
        next_row = 1

        if has_auto_secrets:
            ttk.Label(
                drive_group,
                text="Google Drive OAuth kimlik dosyası otomatik algılandı. 'Google Hesabı ile Giriş Yap' butonuna bastığınızda\n"
                     "tarayıcınızda Google'ın resmi oturum açma sayfası açılır ve doğrudan hesabınız bağlanır.",
                foreground=self.palette["text_secondary"], justify="left"
            ).grid(row=next_row, column=0, columnspan=3, sticky="w", pady=(0, 10))
            next_row += 1
        else:
            ttk.Label(
                drive_group,
                text="Açık kaynaklı güvenlik gereği kendi Google Cloud 'Desktop App' OAuth JSON dosyanızı (client_secrets.json)\n"
                     "aşağıdan seçebilir veya EXE'nin yanına koyabilirsiniz.",
                foreground=self.palette["text_secondary"], justify="left"
            ).grid(row=next_row, column=0, columnspan=3, sticky="w", pady=(0, 8))
            next_row += 1

            ttk.Label(drive_group, text="OAuth Client JSON (client_secrets.json):").grid(row=next_row, column=0, sticky="w", pady=4)
            self.set_secrets_var = tk.StringVar(value=self.settings.get("gdrive_client_secrets", ""))
            ttk.Entry(drive_group, textvariable=self.set_secrets_var, width=44).grid(row=next_row, column=1, padx=6, pady=4, sticky="we")

            sec_btns = ttk.Frame(drive_group)
            sec_btns.grid(row=next_row, column=2, pady=4, sticky="e")
            ttk.Button(sec_btns, text="Dosya Seç...", command=self._browse_client_secrets).pack(side="left", padx=2)
            ttk.Button(sec_btns, text="❓ Nasıl Alınır?", command=self._show_gdrive_help).pack(side="left", padx=2)
            next_row += 1

        ttk.Label(drive_group, text="Drive Yedek Klasör Adı:").grid(row=next_row, column=0, sticky="w", pady=4)
        self.set_drive_folder_var = tk.StringVar(value=self.settings.get("gdrive_folder_name", "Antigravity_Cloud_Backup"))
        ttk.Entry(drive_group, textvariable=self.set_drive_folder_var, width=44).grid(row=next_row, column=1, columnspan=2, padx=6, pady=4, sticky="we")
        next_row += 1

        drive_group.columnconfigure(1, weight=1)

        auth_btn_row = ttk.Frame(drive_group)
        auth_btn_row.grid(row=next_row, column=0, columnspan=3, sticky="w", pady=(10, 2))

        self.btn_gdrive_login = ttk.Button(auth_btn_row, text="🔗 Google Hesabı ile Giriş Yap", style="Action.TButton", command=self._gdrive_login)
        self.btn_gdrive_login.pack(side="left", padx=(0, 8))

        self.btn_gdrive_logout = ttk.Button(auth_btn_row, text="🚪 Çıkış Yap / Bağlantıyı Kes", command=self._gdrive_logout)
        self.btn_gdrive_logout.pack(side="left")

        # 2. Zamanlanmış Arka Plan Yedeği & Sistem Tepsisi
        sched_group = ttk.LabelFrame(container, text=" ⏰ Otomatik Zamanlanmış Bulut Yedeği & Sistem Tepsisi ", padding=12)
        sched_group.pack(fill="x", pady=(0, 12))

        tray_label = (
            "Pencere kapatıldığında Dock'a küçültülerek arka planda çalış ve otomatik yedekle"
            if IS_MAC or pystray is None
            else "Pencere kapatıldığında Sistem Tepsisi'nde (saatin yanında) arka planda çalış ve otomatik yedekle"
        )
        self.set_auto_tray_var = tk.BooleanVar(value=self.settings.get("auto_cloud_tray", False))
        ttk.Checkbutton(
            sched_group,
            text=tray_label,
            variable=self.set_auto_tray_var,
            command=self._save_settings
        ).pack(anchor="w", pady=(0, 6))

        int_row = ttk.Frame(sched_group)
        int_row.pack(fill="x")
        ttk.Label(int_row, text="Otomatik Yedekleme Aralığı (Saat):").pack(side="left")
        self.set_auto_hours_var = tk.StringVar(value=str(self.settings.get("auto_cloud_hours", 24)))
        ttk.Combobox(int_row, textvariable=self.set_auto_hours_var, values=["6", "12", "24", "48"], width=8, state="readonly").pack(side="left", padx=8)

        # 3. Sürüm & Genel Tercihler
        gen_group = ttk.LabelFrame(container, text=f" ℹ️ Sürüm ve Tercihler (v{APP_VERSION}) ", padding=12)
        gen_group.pack(fill="x", pady=4)

        ttk.Label(
            gen_group,
            text=f"• Antigravity Migrator Sürüm: v{APP_VERSION}\n"
                 "• Proje klasörleri ile konuşma geçmişi otomatik eşleştirilir ve tekil konuşma seçimi desteklenir.\n"
                 "• Tüm ayarlar ~/.gemini/antigravity_migrator_settings.json dosyasında saklanır.",
            justify="left",
            foreground=self.palette["text_secondary"]
        ).pack(anchor="w")

        ttk.Button(gen_group, text="💾 Ayarları Şimdi Kaydet", command=self._save_and_notify_settings).pack(anchor="w", pady=(10, 0))

    def _refresh_gdrive_status_ui(self):
        if self.gdrive.is_authenticated():
            email = self.gdrive.user_email or "Bağlı"
            self.gdrive_status_lbl.config(text=f"Durum: 🟢 Bağlı ({email})", foreground=self.palette["accent_green"])
            self.btn_gdrive_login.config(state="disabled")
            self.btn_gdrive_logout.config(state="normal")
        else:
            self.gdrive_status_lbl.config(text="Durum: 🔴 Bağlı Değil", foreground=self.palette["accent_red"])
            self.btn_gdrive_login.config(state="normal")
            self.btn_gdrive_logout.config(state="disabled")

    def _browse_client_secrets(self):
        f = filedialog.askopenfilename(title="Google OAuth Client JSON Seçin", filetypes=[("JSON Dosyaları", "*.json")])
        if f:
            self.set_secrets_var.set(f)
            self._save_settings()

    def _show_gdrive_help(self):
        msg = (
            "Google Drive API'ye bağlanmak için ücretsiz bir Masaüstü OAuth JSON dosyası gerekir:\n\n"
            "1. console.cloud.google.com adresine gidin ve yeni bir proje oluşturun.\n"
            "2. 'APIs & Services > Library' kısmından 'Google Drive API'yi etkinleştirin.\n"
            "3. 'OAuth consent screen' kısmında External seçip kendi Gmail adresinizi 'Test users' olarak ekleyin.\n"
            "4. 'Credentials > Create Credentials > OAuth client ID' kısmından 'Desktop app' seçip JSON dosyasını indirin.\n"
            "5. İndirdiğiniz JSON dosyasını buradan seçin (veya 'client_secrets.json' adıyla EXE'nin yanına koyun) "
            "ve 'Google Hesabı ile Giriş Yap' butonuna basın."
        )
        messagebox.showinfo("Google Drive Bağlantı Rehberi", msg)

    def _gdrive_login(self):
        self._save_settings()
        custom_secrets = self.set_secrets_var.get().strip() if hasattr(self, "set_secrets_var") else ""
        if hasattr(self, "set_secrets_var") and not custom_secrets and not get_embedded_client_secrets_path():
            messagebox.showwarning(
                "Kimlik Dosyası Eksik",
                "Lütfen önce kendi Google OAuth JSON dosyanızı (client_secrets.json) seçin veya EXE'nin yanına yerleştirin."
            )
            return
        self.btn_gdrive_login.config(state="disabled")
        self.gdrive_status_lbl.config(text="Durum: ⏳ Tarayıcıda giriş bekleniyor...", foreground=self.palette["accent_blue"])
        threading.Thread(target=self._gdrive_login_thread, args=(custom_secrets,), daemon=True).start()

    def _gdrive_login_thread(self, custom_secrets=""):
        try:
            def _status(msg):
                self.after(0, lambda m=msg: self.gdrive_status_lbl.config(text=f"Durum: ⏳ {m}", foreground=self.palette["accent_blue"]))
            email = self.gdrive.authenticate(status_cb=_status, client_secrets_path=custom_secrets or None)
            self.after(0, lambda e=email: self._on_gdrive_login_done(e))
        except Exception as e:
            err_msg = str(e)
            self.after(0, lambda m=err_msg: self._on_gdrive_login_error(m))

    def _on_gdrive_login_done(self, email):
        self._refresh_gdrive_status_ui()
        self.log(f"Google Drive bağlantısı kuruldu: {email}")
        messagebox.showinfo("Giriş Başarılı", f"Google Drive hesabına başarıyla bağlanıldı:\n{email}")

    def _on_gdrive_login_error(self, err):
        self._refresh_gdrive_status_ui()
        self.log(f"HATA (Google Giriş): {err}")
        messagebox.showerror("Giriş Hatası", f"Google Drive bağlantısı kurulamadı:\n\n{err}")

    def _gdrive_logout(self):
        self.gdrive.logout()
        self._refresh_gdrive_status_ui()
        self.log("Google Drive oturumu kapatıldı.")
        messagebox.showinfo("Çıkış Yapıldı", "Google Drive oturumu kapatıldı.")

    def _save_and_notify_settings(self):
        self._save_settings()
        messagebox.showinfo("Ayarlar Kaydedildi", "Tüm ayarlarınız başarıyla kaydedildi.")

    # =========================================================================
    # SİSTEM TEPSİSİ (SYSTEM TRAY) VE OTOMATİK ZAMANLAYICI
    # =========================================================================
    def _on_window_close(self):
        self._save_settings()
        if self.set_auto_tray_var.get():
            self._minimize_to_tray()
        else:
            self._quit_app()

    def _minimize_to_tray(self):
        if IS_MAC or pystray is None:
            # macOS'ta AppKit ana iş parçacığı kısıtı nedeniyle pystray yerine Dock'a küçült
            self.iconify()
            self.log("Uygulama arka planda çalışmaya devam etmek üzere Dock'a küçültüldü.")
            return
        self.withdraw()
        if self.tray_icon is None:
            menu = pystray.Menu(
                pystray.MenuItem("Pencereyi Aç", lambda icon, item: self.after(0, self._restore_from_tray), default=True),
                pystray.MenuItem("☁️ Şimdi Buluta Yedekle", lambda icon, item: self._trigger_silent_cloud_backup()),
                pystray.MenuItem("Çıkış", lambda icon, item: self.after(0, self._quit_app))
            )
            self.tray_icon = pystray.Icon(
                "AntigravityMigrator",
                create_tray_icon_image(),
                f"Antigravity Migrator v{APP_VERSION}",
                menu
            )
            threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _restore_from_tray(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _quit_app(self):
        self._stop_scheduler.set()
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        self.destroy()

    def _start_auto_backup_scheduler(self):
        def _loop():
            last_run = time.time()
            while not self._stop_scheduler.wait(60):
                if not self.settings.get("auto_cloud_tray", False):
                    continue
                if not self.gdrive.is_authenticated():
                    continue
                interval_sec = max(1, int(self.settings.get("auto_cloud_hours", 24))) * 3600
                if time.time() - last_run >= interval_sec:
                    last_run = time.time()
                    self._trigger_silent_cloud_backup()

        self._scheduler_thread = threading.Thread(target=_loop, daemon=True)
        self._scheduler_thread.start()

    def _trigger_silent_cloud_backup(self):
        if not self.gdrive.is_authenticated():
            return
        threading.Thread(target=self._run_silent_cloud_worker, daemon=True).start()

    def _run_silent_cloud_worker(self):
        try:
            self.log("Otomatik zamanlanmış bulut yedeklemesi başlatıldı...")
            folder_name = self.settings.get("gdrive_folder_name", "Antigravity_Cloud_Backup")
            folder_id, cloud_manifest = self.gdrive.get_cloud_manifest(folder_name)
            cloud_items = cloud_manifest.get("items", {})
            candidates = self._build_cloud_upload_candidates([i for i in self.export_items if i["var"].get()])
            newer = [
                it for it in candidates
                if (it["id"] not in cloud_items) or (it.get("last_modified", 0) > cloud_items[it["id"]].get("last_modified", 0) + 5)
            ]
            if newer:
                self._run_cloud_upload_thread(newer, folder_id, cloud_manifest, silent=True)
            else:
                self.log("Otomatik yedekleme: Tüm öğeler bulutla güncel.")
        except Exception as e:
            self.log(f"Otomatik yedekleme hatası: {e}")

    # =========================================================================
    # OTOMATİK ALGILAMA
    # =========================================================================
    def check_auto_detect_backup(self):
        current_dir = get_app_base_dir()
        manifest_here = os.path.join(current_dir, "backup_manifest.json")

        detected_backup = None
        if os.path.exists(manifest_here):
            detected_backup = current_dir
        else:
            for entry in sorted(os.listdir(current_dir)):
                sub = os.path.join(current_dir, entry)
                if os.path.isdir(sub) and os.path.exists(os.path.join(sub, "backup_manifest.json")):
                    detected_backup = sub
                    break
                if entry.lower().endswith(".zip") and entry.lower().startswith("antigravity_yedek"):
                    detected_backup = sub
                    break

        if detected_backup:
            msg = (
                "🔍 Bu klasörde daha önceden yedeklenmiş Antigravity projeleri ve ayarları tespit edildi!\n\n"
                f"Yedek Konumu: {detected_backup}\n\n"
                "Bu yedekleri otomatik olarak bu bilgisayara aktarmak istiyor musunuz?"
            )
            if messagebox.askyesno("Yedek Tespit Edildi", msg):
                self.notebook.select(self.import_tab)
                self.imp_src_var.set(detected_backup)
                self.scan_import_items()
                return

        self.scan_export_items()


if __name__ == "__main__":
    app = AntigravityMigratorApp()
    app.mainloop()
