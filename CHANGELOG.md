# Değişiklik Geçmişi (Changelog)

## v2.4.1 (2027-01-02)
- **Çoklu Çekirdekli Paralel ZIP Sıkıştırma & Canlı İlerleme:**
  - `zip_directory()` tek iş parçacıklı `ZipFile.write()` yerine CPython `zlib` raw-deflate (GIL serbest) kullanan `ThreadPoolExecutor` (maks. 16 iş parçacığı, 128 MB bellek sınırı) mimarisine geçirildi.
  - `.mp4`, `.mkv`, `.apk`, `.zip`, `.png`, `.jpg`, `.pdf`, `.exe`, `.3mf` gibi zaten sıkıştırılmış uzantılar ve sıkıştırmayla küçülmeyen dosyalar doğrudan `ZIP_STORED` olarak paketlenir; 8 MB üstü dosyalar düşük RAM için akışla yazılır.
  - Yerel ZIP yedeklemesi ve Google Drive `brain.zip` / `config.zip` paketlemesi sırasında gerçek `% / MB / dosya` ilerleme çubuğu ile canlı hız/oran günlüğü (`MB/sn`) eklendi.

## v2.4.0 (2027-01-02)
- **Git Repolu Projeler İçin Yol Doğrulaması:**
  - `validate_restored_project_paths()` artık `projectResources.resources[].folderUri` yanında `gitFolder.folderUri` alanını da okur; Git deposu bağlı projeler de geri yükleme sonundaki `✓ bulundu` / `⚠ bulunamadı` raporunda gösterilir.
- **Güvenli `config/` ve Kök Talimat Geri Yükleme Koruması:**
  - Hedef bilgisayarda zaten `config/` (ör. `config.json`, `mcp_config.json`, `AGENTS.md`, `outside-of-project.json`) veya kök `AGENTS.md`/`GEMINI.md` dosyaları bulunduğunda kullanıcıya **Birleştir (mevcutları koru — önerilen)** veya **Yedekle ve Üzerine Yaz (`config.bak_<tarih>`)** seçimi sunulur.
  - Birleştirme modunda eklenen ve korunan dosya sayıları canlı günlüğe ve tamamlanma özetine yazılır.
- **Özgün Uygulama Simgesi (`assets/app_icon.ico` & macOS `.icns`):**
  - Açık ve koyu görev çubuğu temalarında okunabilir çoklu boyutlu (`16, 24, 32, 48, 64, 256` px) `assets/app_icon.ico` oluşturuldu; Windows `.exe`, pencere başlığı, görev çubuğu ve sistem tepsisi simgesi olarak bağlandı.
  - macOS `.icns` simgesi aynı görsel tasarımla güncellendi.
- **Güvenli Derleme Betikleri & `release/` Klasör Düzeni:**
  - `build.bat` ve `build_macos.sh` varsayılan olarak `client_secrets.json` gömmeden temiz genel derleme üretir; kişisel kullanım için isteğe bağlı `--embed-secrets` bayrağı ve açık uyarı eklendi.
  - `build.bat` içindeki `--specpath "build"` göreli yol hatası `%~dp0` mutlak yollarıyla düzeltildi; nihai çıktılar `release/` klasörüne (`release/antigravity-migrator-v2.4.0.exe` ve macOS paketleri) yönlendirildi ve `release/` `.gitignore` içine eklendi.
- **Kalıcı Proje Hafızası:**
  - `docs/DECISIONS.md`, `docs/TROUBLESHOOTING.md` ve `docs/ROADMAP.md` eklendi.

## v2.3.2 (2027-01-02)
- **Proje ve Sistem Filtre Ayrımı (Veri Kaybı Önleme):**
  - `scratch/` taramasındaki sabit `antigravity-migrator` dışlaması kaldırıldı; artık tüm projeler listede görünür.
  - Proje klasörlerinde `lib/`, `bin/`, `cache/`, `sandbox/`, `daemon/`, `builtin/` dizinleri ve `Cargo.lock`, `poetry.lock`, `uv.lock`, `yarn.lock`, `composer.lock` gibi kilit dosyaları artık atlanmaz (projelerde yalnızca `__pycache__`, `.pytest_cache`, `.DS_Store` ve `._*` atlanır).
  - "Ağır geliştirici klasörlerini atla" (`.venv`, `node_modules`, `build`, `dist`, `.git`, vb.) seçeneği artık yalnızca proje klasörlerine uygulanır; `config/node_modules` ve eklentilerin `sidecars/.../dist` dosyaları korunur.
  - Sistem dizinlerinde (`config`, `brain`, `annotations`, `knowledge`, `media_cas`) `lib/` ve `bin/` klasörleri korunur; yalnızca `cache`, `__pycache__`, `.pytest_cache` ve sistem kilit/WAL dosyaları filtrelenir.
- **Geri Yükleme Sonrası Proje Yol Doğrulaması:**
  - `config` geri yüklendiğinde `config/projects/*.json` içindeki `file://` çalışma alanı yolları yerel işletim sistemi yoluna çevrilip kontrol edilir; canlı günlükte ve tamamlanma penceresinde `✓ bulundu` / `⚠ bulunamadı` raporu sunulur.
- **Kök Talimat Dosyaları ve Medya Deposu Desteği:**
  - `~/.gemini/` kök dizinindeki `AGENTS.md` / `GEMINI.md` dosyaları (`gemini_root_docs`) ve `~/.gemini/antigravity/media_cas` klasörü (`media_cas`) yerel, ZIP ve Google Drive yedekleme/geri yükleme akışlarına eklendi.

## v2.3.1 (2026-12-29)
- **macOS Koyu Tema (Dark Mode) & Doğal Arayüz İyileştirmeleri:**
  - `systemWindowBackgroundColor` üzerinden dinamik macOS Koyu/Açık tema algılama ve uyumlu renk paleti eklendi (beyaz liste arka planları ve okunaksız yazılar giderildi).
  - `ttk.Checkbutton` etrafındaki uyumsuz kutu/çerçeve görüntüsü, satır ve kart arka planlarının yerel pencere rengiyle eşitlenmesi ve ince 1px ayırıcı çizgiler eklenmesiyle tamamen giderildi.
  - Grup başlığındaki, proje satırındaki (`Sil`) ve üst çubuktaki tüm `tk.Button` bileşenleri doğal macOS Aqua uyumlu `ttk.Button` bileşenleriyle değiştirildi.
  - Google Drive güncellik karşılaştırma penceresi de dinamik Koyu/Açık tema paletine bağlandı.

## v2.3.0 (2026-12-29)
- **macOS (Apple Silicon M1/M2/M3/M4) Tam Yerel Destek:**
  - Native `arm64` `.app`, `.dmg` ve `.zip` paketleri eklendi (`build_macos.sh` ve GitHub Actions `release.yml`).
  - macOS `aqua` teması, `SF Pro Text` / `Menlo` yazı tipleri, macOS sağ tık (`<Button-2>` / `<Control-Button-1>`) menüsü ve düzeltilmiş trackpad/mouse kaydırma desteği.
  - Platform bağımsız `Finder` (`open`) / `Explorer` açma, `ps` tabanlı Antigravity süreç kontrolü, `getpass` kullanıcı adı tespiti ve `.DS_Store` / `._*` dosyalarını otomatik dışlama.
  - macOS'ta `.app` paketini yedek klasörüne/ZIP yanına otomatik kopyalama ve `.app` yanındaki `backup_manifest.json` / `client_secrets.json` dosyalarını algılama.
  - macOS AppKit ana iş parçacığı uyumluluğu için `pystray` koşullu hale getirildi; arka plan zamanlanmış yedeklemede pencere Dock'a küçültülür.
- **Otomatik Çoklu Platform Release İş Akışı:** `.github/workflows/release.yml` ile `v*` etiketlerinde macOS (Apple Silicon) ve Windows paketleri otomatik derlenip GitHub Releases sayfasına yüklenir.

## v2.2.2 (2026-12-22)
- **Yedek Klasörüne Kopyalanan EXE Sürüm Adı & Windows Dosya Metadata:**
  - Yedek klasörüne/ZIP yanına kopyalanan EXE artık `AntigravityMigrator_v2.2.2.exe` şeklinde sürüm numarasıyla adlandırılır.
  - Windows EXE dosya özelliklerine (Sağ Tık > Özellikler > Ayrıntılar) `2.2.2.0` sürüm bilgisi gömüldü.

## v2.2.1 (2026-12-22)
- **Drive Yükleme İlerleme & Hız Düzeltmesi:**
  - İlerleme çubuğu artık dosya adedine göre değil, **gerçek aktarılan byte (MB / Toplam MB)** miktarına göre güncellenir.
  - 2 MB üzeri büyük dosyalarda 4 MB'lık parçalar (chunk) halinde canlı ilerleme raporlanır; böylece büyük bir dosya yüklenirken arayüz küçük bir dosya adında takılmış gibi görünmez.
  - Klasör tarama aşamasında canlı klasör adı gösterilir ve büyük dosyalar paralel iş parçacıklarında öncelikli başlatılır.

## v2.2.0 (2026-12-22)
- **Merkezi Sürüm Takibi:** `APP_VERSION` (`2.2.0`) pencere başlığına, üst panele, ayarlara ve yedek manifest dosyalarına eklendi.
- **Proje <-> Konuşma Eşleştirmesi & Tekil Konuşma Seçimi:** `conversation_summaries.db` taranarak proje klasörleriyle ilişkili sohbetler otomatik eşleştirilir; proje ve konuşma satırlarında minik bilgi notu olarak gösterilir. İstenen konuşmalar tek tek seçilebilir veya *"Seçili Projelerin Konuşmalarını Seç"* butonuyla filtrelenebilir.
- **Gerçek `%0–%100` İlerleme Çubuğu & Canlı İşlem Günlüğü (Log):** Dosya bazlı yüzdelik ilerleme ve üstten açılıp kapanabilen canlı log paneli eklendi.
- **Canlı Arama / Filtreleme:** Dışa Aktar ve İçe Aktar listelerinde anlık arama kutusu eklendi.
- **Sistem Tepsisi & Otomatik Zamanlanmış Bulut Yedeği:** Ayarlar sekmesinden etkinleştirildiğinde uygulama sistem tepsisinde çalışır ve belirlenen saat aralığında (6/12/24/48 saat) güncellenen öğeleri otomatik Drive'a yedekler.

## v2.1.0
- 8 paralel iş parçacıklı Google Drive klasör senkronizasyonu, 5 MB altı tek istekli yükleme ve ağır geliştirici klasörlerini (`.venv`, `node_modules`, `build`, `.git`) atlama seçeneği eklendi.

## v2.0.0
- Son güncellenme tarihi gösterimi, proje silme, tek dosya ZIP sıkıştırma, Ayarlar sekmesi ve Google Drive bulut yedeği (proje bazlı güncellik kontrolü ile) eklendi.

## v1.2.0
- `conversations/*.db`, `conversation_summaries.db` (kayıpsız SQLite birleştirme), `annotations` ve `knowledge` desteği eklendi.

## v1.1.0 / v1.0.0
- İlk tek dosyalık EXE sürümü, grup bazlı arayüz, sağ tık menüsü ve otomatik yedek algılama.
