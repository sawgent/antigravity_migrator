# -*- coding: utf-8 -*-
"""
Antigravity Migrator - Yüksek Hızlı Paralel Google Drive API v3 Modülü (v2.2.1)
- 8 paralel iş parçacığı (ThreadPoolExecutor) ile eşzamanlı yükleme/indirme
- 2 MB altı dosyalar için tek istekli (resumable=False) hızlı yükleme
- 2 MB üstü dosyalar için 4 MB parçalı (chunked) byte-bazlı ilerleme takibi
- MD5 tabanlı artımlı kontrol ve aktif yüklenen dosya gösterimi
"""

import os
import sys
import io
import json
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

SCOPES = [
    "https://www.googleapis.com/auth/drive.file"
]

FOLDER_MIME = "application/vnd.google-apps.folder"
SIMPLE_UPLOAD_LIMIT = 2 * 1024 * 1024  # 2 MB
UPLOAD_CHUNK_SIZE = 4 * 1024 * 1024    # 4 MB
MAX_WORKERS = 8


def get_macos_app_bundle_path():
    """macOS üzerinde frozen .app paketi içindeyse .app klasörünün yolunu döndürür."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return ""
    cur = os.path.abspath(sys.executable)
    while True:
        parent = os.path.dirname(cur)
        if parent == cur:
            return ""
        if cur.lower().endswith(".app"):
            return cur
        cur = parent


def get_app_base_dir():
    """EXE'nin, macOS .app paketinin veya kaynak betiğin bulunduğu dizini döndürür."""
    if getattr(sys, "frozen", False):
        app_bundle = get_macos_app_bundle_path()
        if app_bundle:
            return os.path.dirname(app_bundle)
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_embedded_client_secrets_path():
    candidates = []
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            candidates.append(os.path.join(sys._MEIPASS, "client_secrets.json"))
        candidates.append(os.path.join(get_app_base_dir(), "client_secrets.json"))
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(base_dir, "client_secrets.json"))
    candidates.append(os.path.join(os.path.expanduser("~"), ".gemini", "client_secrets.json"))

    for p in candidates:
        if os.path.exists(p):
            return p
    return ""


def compute_file_md5(filepath):
    h = hashlib.md5()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class GoogleDriveManager:
    def __init__(self, token_path, client_secrets_path=""):
        self.token_path = token_path
        self.client_secrets_path = client_secrets_path or get_embedded_client_secrets_path()
        self.creds = None
        self.service = None
        self.user_email = None
        self.user_name = None
        self._thread_local = threading.local()

    def _get_service(self):
        svc = getattr(self._thread_local, "service", None)
        if svc is None:
            if self.creds and self.creds.expired and self.creds.refresh_token:
                self.creds.refresh(Request())
                self._save_token()
            svc = build("drive", "v3", credentials=self.creds, static_discovery=False)
            self._thread_local.service = svc
        return svc

    def is_authenticated(self):
        return self.creds is not None and self.creds.valid and self.service is not None

    def try_load_existing_token(self):
        if not os.path.exists(self.token_path):
            return False
        try:
            self.creds = Credentials.from_authorized_user_file(self.token_path, SCOPES)
            if self.creds and self.creds.expired and self.creds.refresh_token:
                self.creds.refresh(Request())
                self._save_token()
            if self.creds and self.creds.valid:
                self.service = build("drive", "v3", credentials=self.creds, static_discovery=False)
                self._fetch_user_info()
                return True
        except Exception:
            self.creds = None
            self.service = None
        return False

    def authenticate(self, status_cb=None, client_secrets_path=None):
        if client_secrets_path:
            self.client_secrets_path = client_secrets_path
        secrets_file = self.client_secrets_path or get_embedded_client_secrets_path()
        if not secrets_file or not os.path.exists(secrets_file):
            raise FileNotFoundError(
                "Google OAuth kimlik dosyası (client_secrets.json) bulunamadı. "
                "Ayarlar sekmesinden kendi client_secrets.json dosyanızı seçin veya EXE'nin yanına yerleştirin."
            )

        if status_cb:
            status_cb("Tarayıcıda Google oturum açma sayfası açılıyor...")

        flow = InstalledAppFlow.from_client_secrets_file(secrets_file, SCOPES)
        self.creds = flow.run_local_server(port=0, prompt="consent")
        self._save_token()
        self.service = build("drive", "v3", credentials=self.creds, static_discovery=False)
        self._thread_local = threading.local()
        self._fetch_user_info()
        return self.user_email or "Google Drive Bağlandı"

    def logout(self):
        self.creds = None
        self.service = None
        self.user_email = None
        self.user_name = None
        self._thread_local = threading.local()
        if os.path.exists(self.token_path):
            try:
                os.remove(self.token_path)
            except Exception:
                pass

    def _save_token(self):
        os.makedirs(os.path.dirname(self.token_path), exist_ok=True)
        with open(self.token_path, "w", encoding="utf-8") as f:
            f.write(self.creds.to_json())

    def _fetch_user_info(self):
        try:
            about = self.service.about().get(fields="user(displayName,emailAddress)").execute()
            user = about.get("user", {})
            self.user_email = user.get("emailAddress", "Google Drive Bağlı")
            self.user_name = user.get("displayName", "")
        except Exception:
            self.user_email = "Google Drive Bağlı"
            self.user_name = ""

    def ensure_folder(self, folder_name, parent_id=None):
        svc = self._get_service()
        safe_name = folder_name.replace("'", "\\'")
        q = f"name='{safe_name}' and mimeType='{FOLDER_MIME}' and trashed=false"
        if parent_id:
            q += f" and '{parent_id}' in parents"
        else:
            q += " and 'root' in parents"

        res = svc.files().list(q=q, spaces="drive", fields="files(id, name)").execute()
        files = res.get("files", [])
        if files:
            return files[0]["id"]

        metadata = {"name": folder_name, "mimeType": FOLDER_MIME}
        if parent_id:
            metadata["parents"] = [parent_id]

        folder = svc.files().create(body=metadata, fields="id").execute()
        return folder["id"]

    def ensure_folder_path(self, rel_path, root_folder_id):
        current_id = root_folder_id
        parts = [p for p in rel_path.replace("\\", "/").split("/") if p and p != "."]
        for part in parts:
            current_id = self.ensure_folder(part, parent_id=current_id)
        return current_id

    def list_folder_children(self, folder_id):
        svc = self._get_service()
        children = {}
        page_token = None
        while True:
            res = svc.files().list(
                q=f"'{folder_id}' in parents and trashed=false",
                spaces="drive",
                pageSize=1000,
                pageToken=page_token,
                fields="nextPageToken, files(id, name, mimeType, size, md5Checksum)"
            ).execute()
            for f in res.get("files", []):
                children[f["name"]] = f
            page_token = res.get("nextPageToken")
            if not page_token:
                break
        return children

    def find_file_in_folder(self, filename, folder_id):
        svc = self._get_service()
        safe_name = filename.replace("'", "\\'")
        q = f"name='{safe_name}' and '{folder_id}' in parents and trashed=false"
        res = svc.files().list(
            q=q,
            spaces="drive",
            fields="files(id, name, modifiedTime, size, md5Checksum)"
        ).execute()
        files = res.get("files", [])
        return files[0] if files else None

    def upload_or_update_file(self, local_path, remote_name, folder_id, mime_type="application/octet-stream", existing_obj=None, chunk_cb=None):
        svc = self._get_service()
        existing = existing_obj if existing_obj is not None else self.find_file_in_folder(remote_name, folder_id)
        file_size = os.path.getsize(local_path)
        use_resumable = file_size >= SIMPLE_UPLOAD_LIMIT

        if use_resumable:
            media = MediaFileUpload(local_path, mimetype=mime_type, chunksize=UPLOAD_CHUNK_SIZE, resumable=True)
            if existing:
                request = svc.files().update(fileId=existing["id"], media_body=media, fields="id, name, modifiedTime")
            else:
                metadata = {"name": remote_name, "parents": [folder_id]}
                request = svc.files().create(body=metadata, media_body=media, fields="id, name, modifiedTime")

            response = None
            last_reported = 0
            while response is None:
                status, response = request.next_chunk()
                if status and chunk_cb:
                    prog = int(status.resumable_progress)
                    if prog > last_reported:
                        chunk_cb(prog - last_reported)
                        last_reported = prog
            if chunk_cb and file_size > last_reported:
                chunk_cb(file_size - last_reported)
            return response
        else:
            media = MediaFileUpload(local_path, mimetype=mime_type, resumable=False)
            if existing:
                res = svc.files().update(
                    fileId=existing["id"],
                    media_body=media,
                    fields="id, name, modifiedTime"
                ).execute()
            else:
                metadata = {"name": remote_name, "parents": [folder_id]}
                res = svc.files().create(
                    body=metadata,
                    media_body=media,
                    fields="id, name, modifiedTime"
                ).execute()
            if chunk_cb:
                chunk_cb(file_size)
            return res

    def _collect_upload_tasks(self, local_dir, remote_folder_id, tasks, skipped_ref, status_cb=None, rel_label=""):
        svc = self._get_service()
        if status_cb and rel_label:
            status_cb(f"Drive klasörü kontrol ediliyor: {rel_label}")
        existing_children = self.list_folder_children(remote_folder_id)

        for entry in sorted(os.listdir(local_dir)):
            local_path = os.path.join(local_dir, entry)
            child = existing_children.get(entry)

            if os.path.isdir(local_path):
                if child and child.get("mimeType") == FOLDER_MIME:
                    sub_id = child["id"]
                else:
                    sub_meta = {"name": entry, "mimeType": FOLDER_MIME, "parents": [remote_folder_id]}
                    sub_id = svc.files().create(body=sub_meta, fields="id").execute()["id"]
                sub_lbl = f"{rel_label}/{entry}" if rel_label else entry
                self._collect_upload_tasks(local_path, sub_id, tasks, skipped_ref, status_cb=status_cb, rel_label=sub_lbl)
            elif os.path.isfile(local_path):
                local_size = os.path.getsize(local_path)
                if child and child.get("mimeType") != FOLDER_MIME:
                    remote_size = int(child.get("size") or -1)
                    remote_md5 = child.get("md5Checksum")
                    if remote_size == local_size and remote_md5:
                        if compute_file_md5(local_path) == remote_md5:
                            skipped_ref[0] += 1
                            continue
                tasks.append((local_path, entry, remote_folder_id, child, local_size))

    def upload_directory(self, local_dir, remote_folder_id, status_cb=None, progress_cb=None):
        """
        Klasör ağacını hazırlar ve değişen/yeni dosyaları 8 paralel iş parçacığı ile
        byte-bazlı canlı ilerleme göstererek Google Drive'a yükler.
        """
        if status_cb:
            status_cb("Drive üzerindeki mevcut dosyalar kontrol ediliyor...")

        tasks = []
        skipped_ref = [0]
        self._collect_upload_tasks(local_dir, remote_folder_id, tasks, skipped_ref, status_cb=status_cb)

        total_tasks = len(tasks)
        if total_tasks == 0:
            if progress_cb:
                progress_cb(1, 1)
            return 0, skipped_ref[0]

        # Büyük dosyalar en başta başlasın ki sonda tek büyük dosya bekletmesin
        tasks.sort(key=lambda t: t[4], reverse=True)
        total_bytes = max(sum(t[4] for t in tasks), 1)

        uploaded_count = 0
        uploaded_bytes = 0
        active_files = set()
        lock = threading.Lock()

        def _report_progress():
            if progress_cb:
                progress_cb(uploaded_bytes, total_bytes)
            if status_cb:
                mb_done = uploaded_bytes / (1024 * 1024)
                mb_tot = total_bytes / (1024 * 1024)
                cur_sample = next(iter(active_files), "")
                if len(active_files) > 1:
                    active_txt = f"{cur_sample} (+{len(active_files)-1} dosya)"
                else:
                    active_txt = cur_sample or "Tamamlanıyor..."
                status_cb(f"{mb_done:.1f} / {mb_tot:.1f} MB ({uploaded_count}/{total_tasks} bitti) | Aktif: {active_txt}")

        def _worker(task):
            nonlocal uploaded_bytes
            local_path, entry, folder_id, child, fsize = task
            with lock:
                active_files.add(entry)
                _report_progress()

            def _chunk(delta):
                nonlocal uploaded_bytes
                with lock:
                    uploaded_bytes = min(total_bytes, uploaded_bytes + delta)
                    _report_progress()

            try:
                self.upload_or_update_file(local_path, entry, folder_id, existing_obj=child, chunk_cb=_chunk)
            finally:
                with lock:
                    active_files.discard(entry)
            return entry

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(_worker, t) for t in tasks]
            for fut in as_completed(futures):
                fut.result()
                with lock:
                    uploaded_count += 1
                    _report_progress()

        return uploaded_count, skipped_ref[0]

    def download_file_by_id(self, file_id, local_dest):
        svc = self._get_service()
        os.makedirs(os.path.dirname(local_dest), exist_ok=True)
        request = svc.files().get_media(fileId=file_id)
        with io.FileIO(local_dest, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

    def download_file(self, remote_name, folder_id, local_dest):
        file_obj = self.find_file_in_folder(remote_name, folder_id)
        if not file_obj:
            raise FileNotFoundError(f"Google Drive'da '{remote_name}' bulunamadı.")
        self.download_file_by_id(file_obj["id"], local_dest)

    def _collect_download_tasks(self, remote_folder_id, local_dir, tasks):
        os.makedirs(local_dir, exist_ok=True)
        children = self.list_folder_children(remote_folder_id)
        for name, obj in sorted(children.items()):
            local_target = os.path.join(local_dir, name)
            if obj.get("mimeType") == FOLDER_MIME:
                self._collect_download_tasks(obj["id"], local_target, tasks)
            else:
                tasks.append((obj["id"], name, local_target))

    def download_directory(self, remote_folder_id, local_dir, status_cb=None, progress_cb=None):
        tasks = []
        self._collect_download_tasks(remote_folder_id, local_dir, tasks)
        total_tasks = len(tasks)
        if total_tasks == 0:
            if progress_cb:
                progress_cb(1, 1)
            return

        done_count = 0
        lock = threading.Lock()

        def _worker(task):
            fid, name, dest = task
            self.download_file_by_id(fid, dest)
            return name

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(_worker, t) for t in tasks]
            for fut in as_completed(futures):
                fname = fut.result()
                with lock:
                    done_count += 1
                    cur = done_count
                if progress_cb:
                    progress_cb(cur, total_tasks)
                if status_cb:
                    status_cb(f"İndiriliyor ({cur}/{total_tasks}): {fname}")

    def get_cloud_manifest(self, folder_name="Antigravity_Cloud_Backup", temp_dir=None):
        folder_id = self.ensure_folder(folder_name)
        manifest_file = self.find_file_in_folder("cloud_manifest.json", folder_id)
        if not manifest_file:
            return folder_id, {"manifest_version": "2.2", "items": {}}

        svc = self._get_service()
        request = svc.files().get_media(fileId=manifest_file["id"])
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        buf.seek(0)
        try:
            data = json.loads(buf.read().decode("utf-8"))
        except Exception:
            data = {"manifest_version": "2.2", "items": {}}
        return folder_id, data

    def save_cloud_manifest(self, folder_id, manifest_data, temp_dir):
        local_manifest = os.path.join(temp_dir, "cloud_manifest.json")
        with open(local_manifest, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, ensure_ascii=False, indent=2)
        self.upload_or_update_file(local_manifest, "cloud_manifest.json", folder_id, mime_type="application/json")
