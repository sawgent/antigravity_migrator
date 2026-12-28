# Değişiklik Geçmişi (Changelog)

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
