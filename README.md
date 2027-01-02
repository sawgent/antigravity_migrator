# 🚀 Antigravity Migrator (Antigravity Taşıyıcı)

[![Version](https://img.shields.io/badge/version-v2.4.1-blue.svg)](https://github.com/sawgent/antigravity_migrator/releases/latest)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20(Apple%20Silicon)-0078D6.svg)](https://github.com/sawgent/antigravity_migrator/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Antigravity Migrator**, Google Antigravity üzerinde geliştirdiğiniz projeleri, konuşma geçmişinizi ve SQLite veritabanlarınızı, özel becerilerinizi (skills), eklentilerinizi (plugins), kurallarınızı (rules) ve bilgi tabanınızı **Windows ve macOS (Apple Silicon)** bilgisayarlar arasında veya Google Drive bulut hesabınıza **güvenle, sürüm çakışması yaşamadan ve kayıpsız** aktarmanızı sağlayan açık kaynaklı masaüstü yardımcı aracıdır.

> **Hazır Çalıştırılabilir Sürümler:** Kurulum gerektirmeyen **Windows (`.exe`)** ve **macOS Apple Silicon (`.dmg` / `.zip`)** paketlerini [**Releases**](https://github.com/sawgent/antigravity_migrator/releases/latest) sayfasından indirebilirsiniz.

---

## ❓ Neden `.gemini` Klasörünü Komple Kopyalamamalıyız?

Yeni bilgisayara (özellikle Windows ↔ macOS geçişlerinde) `~/.gemini` klasörünü doğrudan kopyalamak aşağıdaki ciddi sorunlara yol açar:

1. **Sürüme ve İşletim Sistemine Özel İkili Dosyalar:** `.gemini` altındaki `bin/`, `builtin/`, `lib/` ve `sandbox/` klasörleri o anki Antigravity sürümüne ve işletim sistemine özel çalıştırılabilir dosyaları barındırır.
2. **Kullanıcı Adı ve Mutlak Yollar:** Bazı yapılandırma ve geçici dosyalarda `C:\Users\<EskiKullanıcı>\...` veya `/Users/<EskiKullanıcı>/...` şeklinde mutlak yollar tutulur.
3. **Kilit ve Durum Dosyaları (Runtime Locks / WAL):** `daemon/`, `cache/`, `*.db-wal`, `*.db-shm`, `*.lock`, `.DS_Store` ve `._*` gibi geçici/sistem dosyaları çakışma ve veritabanı kilitlenme hatalarına sebep olur.
4. **Cihaz Kimliği (`installation_id`):** Antigravity her cihaza özgü benzersiz bir kimlik üretir; bunun taşınmaması gerekir.

**Antigravity Migrator**, bu riskli sistem dosyalarını otomatik olarak filtreler ve yalnızca kullanıcı çalışmalarını (projeler, konuşma veritabanları, saf yapılandırma, bilgi tabanı, notlar ve artifact'lar) paketleyerek temiz bir aktarım sağlar.

---

## ✨ Öne Çıkan Özellikler (`v2.4.1`)

- **⚡ Çoklu Çekirdekli Hızlı ZIP Sıkıştırma:**
  - `zlib` raw-deflate ile çoklu iş parçacığında (maks. 16 çekirdek, 128 MB bellek sınırı) paralel arşivleme, zaten sıkıştırılmış dosyalar için akıllı `ZIP_STORED`, 8 MB üstü dosyalar için akışlı yazım ve canlı `% / MB / MB/sn` ilerleme.

- **🛡️ Güvenli `config/` Geri Yükleme Koruması:**
  - Hedefte zaten `config/` veya kök `AGENTS.md`/`GEMINI.md` dosyaları varsa otomatik olarak **Birleştir (mevcutları koru — önerilen)** veya **Yedekle ve Üzerine Yaz (`config.bak_<tarih>`)** seçimi sunulur.
- **📂 Git Destekli Proje Yol Doğrulaması:**
  - `config` geri yüklendikten sonra `config/projects/*.json` içindeki hem `folderUri` hem de `gitFolder.folderUri` yolları kontrol edilir ve `✓ bulundu` / `⚠ bulunamadı` raporu gösterilir.
- **🎯 Proje & Sistem Filtre Ayrımı:**
  - Proje klasörlerinde `lib/`, `bin/`, `cache/`, `sandbox/` gibi kaynak dizinleri ve `Cargo.lock`, `poetry.lock`, `uv.lock`, `yarn.lock` gibi kilit dosyaları korunur.
  - "Ağır geliştirici klasörlerini atla" (`.venv`, `node_modules`, `build`, `dist`, `.git`) yalnızca projelere uygulanır; `config/node_modules` ve eklentilerin `sidecars/.../dist` dosyaları bozulmaz.
- **📄 Kök `AGENTS.md` / `GEMINI.md` & Medya Deposu (`media_cas`):**
  - `~/.gemini/` kökündeki `AGENTS.md`/`GEMINI.md` dosyaları ve `antigravity/media_cas` klasörü tüm yedekleme modlarında (Yerel / ZIP / Google Drive) desteklenir.

- **🪟 + 🍎 Çapraz Platform (Windows & macOS Apple Silicon):**
  - Windows `x64` ve macOS `arm64` için yerel arayüz, doğal dosya yöneticisi (`Explorer` / `Finder`), trackpad/mouse kaydırma, sağ tık (`Control-tık`) menüsü ve macOS `.app` otomatik kopyalama/algılama.
- **🔗 Proje ↔ Konuşma Eşleştirmesi & Tekil Konuşma Seçimi:**
  - `conversation_summaries.db` ve FTS5 arama indeksi (`conversations_fts`) taranarak proje klasörleriyle ilgili sohbetler otomatik eşleştirilir.
  - Her proje satırında ilişkili konuşma bilgisi, her konuşma satırında ise ilişkili proje etiketi gösterilir.
  - İstenen konuşmalar tek tek seçilebilir veya **"🔗 Seçili Projelerin Konuşmalarını Seç"** butonuyla sadece taşınan projelere ait sohbetler filtrelenebilir.
- **🔄 Kayıpsız SQLite Veritabanı Birleştirme (Merge):**
  - `conversations/*.db` ve `conversation_summaries.db` dosyaları SQLite `backup()` API'siyle WAL dosyaları dahil tutarlı biçimde yedeklenir.
  - Yeni bilgisayarda halihazırda konuşmalarınız varsa, üzerine yazıp silmek yerine `conversation_summaries`, `conversation_parents` ve FTS5 arama indeksi (`conversations_fts`) tabloları kayıpsız olarak birleştirilir.
  - Birleştirme öncesinde mevcut veritabanının `.bak_<tarih>` güvenlik yedeği otomatik oluşturulur.
- **🕒 Son Güncellenme Tarihi, Karşılaştırma & Proje Silme:**
  - Tüm projeler ve sistem verileri dosya bazlı son değiştirilme tarihiyle en güncel olan en üstte olacak şekilde sıralanır.
  - İçe aktarma sırasında yedek/bulut tarihi ile yerel tarih karşılaştırılarak hangisinin daha güncel olduğu (`🟢 Yedek daha güncel` / `🔴 Yerel daha güncel` / `🟡 Eşit`) gösterilir.
  - Satır sonundaki **🗑️ Sil** butonuyla istenmeyen projeler onay alınarak temizlenebilir.
- **📊 Gerçek İlerleme Çubuğu, Canlı Log & Arama Kutusu:**
  - Yerel kopyalamada dosya bazlı, Google Drive yüklemesinde ise **gerçek aktarılan byte (`MB / Toplam MB`)** bazlı `%0–%100` ilerleme ve aktif yüklenen dosya bilgisi gösterilir.
  - Üst çubuktan açılıp kapanabilen **Canlı İşlem Günlüğü (Log)** paneli ve Dışa/İçe Aktar listelerinde anlık **arama/filtreleme** kutusu bulunur.
- **📦 Hızlı ZIP Sıkıştırma & Doğrudan ZIP'ten Geri Yükleme:**
  - İsteğe bağlı olarak yedek tek bir `.zip` arşivine (`compresslevel=1`) paketlenebilir; İçe Aktar sekmesi `.zip` arşivini doğrudan okuyup sadece seçilen öğeleri geri yükler.
- **☁️ Paralel Google Drive Bulut Yedeği & Proje Bazlı Güncellik Kontrolü:**
  - 8 paralel iş parçacığı (`ThreadPoolExecutor`), 2 MB altı dosyalarda tek istekli yükleme, 2 MB üstünde 4 MB parçalı (`chunked`) aktarım ve MD5 tabanlı artımlı kontrolle yalnızca yeni/değişen dosyalar yüklenir.
  - Çok parçalı `brain` ve `config` klasörleri hızlı paketlenirken, projeler ve konuşma verileri doğrudan okunabilir klasör yapısıyla Drive'a yüklenir.
  - Buluta yüklemeden önce proje bazlı **Yerel vs Bulut tarih karşılaştırması** ekranı açılır ve onayınızla işlem başlar.
  - `.venv`, `node_modules`, `build`, `dist`, `.git` gibi ağır geliştirici klasörlerini atlama seçeneği varsayılan olarak aktiftir.
- **⏰ Arka Plan Zamanlanmış Bulut Yedeği:**
  - Windows'ta **Sistem Tepsisi (System Tray)**, macOS'ta **Dock'a küçültme** üzerinden arka planda çalışıp seçilen aralıkta (`6 / 12 / 24 / 48` saat) güncellenen öğeleri otomatik Google Drive'a yedekler.

---

## 🖥️ Kurulum ve Kullanım Kılavuzu

### Windows (x64)
1. [**Releases**](https://github.com/sawgent/antigravity_migrator/releases/latest) sayfasından `AntigravityMigrator_v2.4.1_Windows.exe` dosyasını indirip çalıştırın.
2. Yedeklemek için **Dışa Aktar (Yedekle)**, geri yüklemek için **İçe Aktar (Geri Yükle)** sekmesini kullanın.

### 🍎 macOS (Apple Silicon)
1. [**Releases**](https://github.com/sawgent/antigravity_migrator/releases/latest) sayfasından `AntigravityMigrator_v2.4.1_macOS_AppleSilicon.dmg` (veya `.zip`) dosyasını indirin.
2. `.dmg` dosyasını açıp `AntigravityMigrator.app` uygulamasını **Applications** (Uygulamalar) klasörüne sürükleyin.
3. **Önemli — İlk Açılışta Zorunlu Adım (macOS Gatekeeper):**
   - `AntigravityMigrator.app` uygulamasını **Applications** klasörüne attıktan sonra doğrudan açmaya çalışırsanız macOS uygulamayı engelleyip *"hasarlı / güvensiz olabilir, Çöp Sepeti'ne taşı"* veya *"geliştirici doğrulanamadı"* uyarısı gösterir.
   - **Neden bu uyarı çıkıyor?** Apple'ın Gatekeeper güvenlik sistemi, internetten indirilen tüm dosyalara otomatik olarak bir **karantina (`com.apple.quarantine`)** etiketi ekler ve yıllık ücretli **Apple Developer ID** sertifikası ile noter onayı (Notarization) yapılmamış uygulamaları çalıştırmaz. Antigravity Migrator tamamen ücretsiz ve açık kaynaklı bir proje olduğu için ücretli Apple sertifikası yerine **ad-hoc (yerel)** imzayla paketlenir.
   - **Çözüm:** Uygulamayı **Applications** klasörüne kopyaladıktan sonra Terminal'de şu komutu **bir kez** çalıştırın:
     ```bash
     xattr -cr /Applications/AntigravityMigrator.app
     ```
   - **Bu komut ne yapar?** Uygulamanın içeriğini değiştirmez veya sistem güvenliğini kapatmaz; yalnızca macOS'un indirme sırasında bu uygulamaya eklediği karantina etiketini temizler. Bir kez çalıştırdıktan sonra uygulamayı normal şekilde açabilirsiniz.
   - *(Şeffaflık notu)* Dilerseniz bu depodaki tüm kaynak kodunu inceleyebilir ve `./build_macos.sh` ile uygulamayı kendi Mac'inizde sıfırdan derleyebilirsiniz.
4. macOS'ta Antigravity verileri `~/.gemini` dizininde bulunur ve program bu yolu otomatik tanır.

---

## ☁️ Google Drive Kurulumu (İsteğe Bağlı)

Güvenlik ve gizlilik nedeniyle bu açık kaynak deposu ve yayınlanan Windows/macOS paketleri **hiçbir gömülü OAuth kimlik bilgisi (`client_secrets.json`) içermez**. Google Drive bulut yedeklemeyi kullanmak için kendi ücretsiz kimlik dosyanızı bir kez oluşturabilirsiniz:

1. [Google Cloud Console](https://console.cloud.google.com/) adresinde yeni bir proje oluşturun.
2. **APIs & Services > Library** bölümünden **Google Drive API**'yi etkinleştirin.
3. **APIs & Services > OAuth consent screen** bölümünde **External** seçip kendi Gmail adresinizi **Test users** listesine ekleyin.
4. **APIs & Services > Credentials > + Create Credentials > OAuth client ID** üzerinden **Desktop app** oluşturup JSON dosyasını indirin.
5. **⚙️ Ayarlar & Bulut** sekmesinden indirdiğiniz JSON dosyasını seçin (veya `client_secrets.json` adıyla `.exe` / `.app` yanına ya da `~/.gemini/client_secrets.json` konumuna bırakın) ve **"🔗 Google Hesabı ile Giriş Yap"** butonuna basın.

> **Gizlilik Notu:** Uygulama yalnızca en dar kapsam olan **`drive.file`** yetkisini ister; Drive'ınızdaki diğer kişisel dosyalarınıza erişmez. Oturum anahtarınız yalnızca kendi bilgisayarınızdaki `~/.gemini/antigravity_migrator_gdrive_token.json` dosyasında saklanır.

---

## 🛠️ Geliştiriciler İçin

### Kaynak Koddan Çalıştırma (Windows / macOS)

```bash
pip install -r requirements.txt
python3 migrator.py   # Windows'ta: python migrator.py
```

### Yerel Paket Derleme

- **Windows (`.exe` → `release/antigravity-migrator-v2.4.1.exe`):** `build.bat` dosyasını çalıştırın.
- **macOS (Apple Silicon `.dmg` / `.zip` → `release/`):**
  ```bash
  chmod +x build_macos.sh
  ./build_macos.sh
  ```

*(Varsayılan derlemeler güvenliğiniz için `client_secrets.json` gömmez. Kendi yerel kişisel derlemenize gömmek isterseniz `client_secrets.json` dosyasını proje köküne koyup `build.bat --embed-secrets` veya `./build_macos.sh --embed-secrets` çalıştırabilirsiniz; `.gitignore` bu dosyayı Git'ten hariç tutar. Gömülü olmayan sürümde de dosyayı `.exe`/`.app` yanına veya `~/.gemini/client_secrets.json` konumuna bırakmak yeterlidir.)*

---

## 📂 Proje Yapısı

```text
antigravity_migrator/
├── .github/
│   └── workflows/
│       └── release.yml  # Otomatik Windows + macOS Apple Silicon Release iş akışı
├── assets/
│   └── app_icon.ico     # Çoklu boyutlu Windows uygulama / tepsi simgesi (16–256 px)
├── docs/
│   ├── DECISIONS.md     # Mimari ve teknik kararlar
│   ├── TROUBLESHOOTING.md # Bilinen sorunlar ve kök neden çözümleri
│   └── ROADMAP.md       # Kısıtlar ve gelecek iyileştirmeler
├── migrator.py          # Çapraz platform Tkinter arayüzü ve yedekleme/geri yükleme motoru
├── db_helpers.py        # SQLite yedekleme, filtreleme, birleştirme ve proje-konuşma eşleştirme
├── gdrive_sync.py       # Paralel ve MD5 artımlı Google Drive API v3 modülü
├── build.bat            # Windows EXE derleme betiği
├── build_macos.sh       # macOS Apple Silicon (.app / .dmg / .zip) derleme betiği
├── version_info.txt     # Windows EXE sürüm meta verisi
├── requirements.txt     # Python bağımlılıkları
├── CHANGELOG.md         # Sürüm değişiklik geçmişi
├── .gitignore           # Git dışlama kuralları
├── LICENSE              # MIT Lisansı
└── README.md            # Dokümantasyon
```

---

## 📝 Değişiklik Geçmişi

Tüm sürüm notları için [CHANGELOG.md](CHANGELOG.md) dosyasına bakabilirsiniz.

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) kapsamında sunulmaktadır.
