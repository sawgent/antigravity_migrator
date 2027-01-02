# Mimari ve Teknik Kararlar (DECISIONS)

## 1. Doğrudan Google Drive API v3 Kullanımı (rclone yerine)
- **Karar:** Bulut yedeklemesinde 3. parti ikili (`rclone`) yerine resmi Google API istemcileri (`google-api-python-client`, `google-auth-oauthlib`) ve en dar kapsam olan `drive.file` kullanılır.
- **Gerekçe:** Güvenlik/gizlilik şeffaflığı ve 3. parti araçlara hesap yetkisi vermeme.

## 2. Gömülü OAuth Kimlik Bilgisi Olmadan Yayınlama
- **Karar:** Depo ve herkese açık derlemeler (GitHub Releases, varsayılan `build.bat` / `build_macos.sh`) `client_secrets.json` gömmez.
- **Gerekçe:** Gizli bilgilerin/OAuth istemci dosyalarının açık kaynak depolara veya dağıtılan ikili dosyalara sızmasını önlemek. Yerel kullanımda dosya `.exe`/`.app` yanına veya `~/.gemini/client_secrets.json` konumuna konulabilir; kişisel derlemede `--embed-secrets` bayrağı açıkça seçilmelidir.

## 3. Paralel ve MD5 Artımlı Drive Senkronizasyonu
- **Karar:** `ThreadPoolExecutor` (8 iş parçacığı), 2 MB altı tek istekli yükleme (`resumable=False`), 2 MB üstü 4 MB parçalı (`chunked`) aktarım ve byte-bazlı ilerleme kullanılır; `brain` ve `config` hızlı ZIP olarak paketlenir.
- **Gerekçe:** Çok sayıda küçük dosyada ardışık HTTP gecikmesini ortadan kaldırmak ve arayüzün büyük dosyalarda donmuş gibi görünmesini engellemek.

## 4. Proje ve Sistem Filtrelerinin Ayrılması
- **Karar:** Proje klasörlerinde yalnızca `__pycache__`, `.pytest_cache`, `.DS_Store` ve `._*` atlanır (`lib/`, `bin/`, `cache/`, `Cargo.lock`, `uv.lock` vb. korunur). `HEAVY_DEV_EXCLUDE_DIRS` (`.venv`, `node_modules`, `build`, `dist`, `.git` vb.) yalnızca projelere uygulanır, `config/` ve sistem dizinlerine uygulanmaz.
- **Gerekçe:** Proje kaynak kodlarını, kilit dosyalarını ve `config/plugins/.../dist` / `config/node_modules` gibi eklenti çalışma dosyalarını kaybetmemek.

## 5. Güvenli `config/` Geri Yükleme ve Git Çalışma Alanı Yol Doğrulaması
- **Karar:** Hedefte zaten `config/` (veya kök `AGENTS.md`/`GEMINI.md`) varsa kullanıcıya **Birleştir (mevcutları koru, önerilen)** veya **Yedekle ve Üzerine Yaz (`config.bak_<tarih>`)** seçeneği sunulur. Geri yükleme sonrasında `config/projects/*.json` içindeki hem `folderUri` hem `gitFolder.folderUri` yolları doğrulanır.
- **Gerekçe:** Yeni kurulmuş veya halihazırda yapılandırılmış bir bilgisayarda mevcut `config.json`, `mcp_config.json`, `AGENTS.md` ve `outside-of-project.json` dosyalarının kazara ezilmesini önlemek ve eksik proje klasörlerini erken tespit etmek.

## 6. Çoklu Boyutlu Simge ve `release/` Çıktı Yapısı
- **Karar:** Windows için `16, 24, 32, 48, 64, 256` px boyutlarını içeren `assets/app_icon.ico` dosyası hazırlanır; `.exe`, pencere başlığı, görev çubuğu ve sistem tepsisinde ortak kullanılır. Nihai derleme çıktıları `release/` klasörüne alınır (Git dışında tutulur).
- **Gerekçe:** Platform uyumlu paketleme, açık/koyu tema okunurluğu ve düzenli sürüm yönetimi.

## 7. Çoklu Çekirdekli Paralel ZIP Sıkıştırma (`ThreadPoolExecutor` + `zlib` + Akıllı `ZIP_STORED`)
- **Karar:** Ek süreç (`ProcessPoolExecutor`) veya 3. parti bağımlılık yerine CPython `zlib` raw-deflate ve `crc32`'nin GIL'i serbest bırakmasından yararlanan `ThreadPoolExecutor` (maks. 16 iş parçacığı, 128 MB inflight bellek sınırı) kullanılır. Zaten sıkıştırılmış uzantılar (`.mp4`, `.apk`, `.zip`, `.png`, `.jpg` vb.) ve küçülmeyen dosyalar `ZIP_STORED` olarak saklanır; 8 MB üstü dosyalar akışla (`zf.write`) yazılır.
- **Gerekçe:** PyInstaller tek-EXE ortamında `multiprocessing` spawn maliyeti ve yüksek RAM tüketimi olmadan gerçek çoklu çekirdek hızlanması ve %100 standart ZIP/ZIP64 uyumluluğu sağlamak.
