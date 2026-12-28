# 🚀 Antigravity Migrator (Antigravity Taşıyıcı)

[![Version](https://img.shields.io/badge/version-v2.2.2-blue.svg)](https://github.com/sawgent/antigravity_migrator/releases/latest)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D6.svg?logo=windows&logoColor=white)](https://github.com/sawgent/antigravity_migrator/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Antigravity Migrator**, Google Antigravity üzerinde geliştirdiğiniz projeleri, konuşma geçmişinizi ve SQLite veritabanlarınızı, özel becerilerinizi (skills), eklentilerinizi (plugins), kurallarınızı (rules) ve bilgi tabanınızı yeni bir bilgisayara veya Google Drive bulut hesabınıza **güvenle, sürüm çakışması yaşamadan ve kayıpsız** aktarmanızı sağlayan açık kaynaklı masaüstü yardımcı aracıdır.

> **Hazır Çalıştırılabilir Sürüm:** Kurulum gerektirmeyen tek dosyalık `AntigravityMigrator_v2.2.2.exe` sürümünü [**Releases**](https://github.com/sawgent/antigravity_migrator/releases/latest) sayfasından indirebilirsiniz.

---

## ❓ Neden `.gemini` Klasörünü Komple Kopyalamamalıyız?

Yeni bilgisayara geçerken `C:\Users\<Kullanıcı>\.gemini` klasörünü doğrudan kopyalamak aşağıdaki ciddi sorunlara yol açar:

1. **Sürüme Özel İkili Dosyalar (Binaries):** `.gemini` altındaki `bin/`, `builtin/`, `lib/` ve `sandbox/` klasörleri o anki Antigravity sürümüne özel çalıştırılabilir dosyaları ve kütüphaneleri barındırır. Yeni sürüme eski ikili dosyaları yapıştırmak uygulamanın çökmesine yol açabilir.
2. **Kullanıcı Adı ve Mutlak Yollar:** Bazı yapılandırma ve geçici dosyalarda `C:\Users\<EskiKullanıcı>\...` şeklinde mutlak yollar tutulur. Kullanıcı adı veya dizin değiştiğinde bağlantılar kopar.
3. **Kilit ve Durum Dosyaları (Runtime Locks / WAL):** `daemon/`, `cache/`, `*.db-wal`, `*.db-shm` ve `*.lock` gibi çalışma anına ait geçici dosyalar yeni sistemde veritabanı kilitlenme hatalarına sebep olur.
4. **Cihaz Kimliği (`installation_id`):** Antigravity her cihaza özgü benzersiz bir kimlik üretir; bunun taşınmaması gerekir.

**Antigravity Migrator**, bu riskli sistem dosyalarını otomatik olarak filtreler ve yalnızca kullanıcı çalışmalarını (projeler, konuşma veritabanları, saf yapılandırma, bilgi tabanı, notlar ve artifact'lar) paketleyerek temiz bir aktarım sağlar.

---

## ✨ Öne Çıkan Özellikler (`v2.2.2`)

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
- **⏰ Sistem Tepsisi (System Tray) & Otomatik Zamanlanmış Bulut Yedeği:**
  - **Ayarlar & Bulut** sekmesinden etkinleştirildiğinde uygulama saatin yanında arka planda çalışır ve seçilen aralıkta (`6 / 12 / 24 / 48` saat) güncellenen öğeleri otomatik Google Drive'a yedekler.
- **🔍 Otomatik Yedek Algılama & Sürüm Damgalı EXE:**
  - Yedek klasörüne ve ZIP yanına programın `AntigravityMigrator_v2.2.2.exe` kopyası bırakılır; yeni bilgisayarda çalıştırıldığında yanındaki yedeği otomatik algılar.
  - Tüm metin ve yol alanlarında standart sağ tık menüsü (*Kes, Kopyala, Yapıştır, Tümünü Seç*) etkindir.

---

## 🖥️ Kullanım Kılavuzu

### 1. Hazır EXE'yi İndirme
[**Releases**](https://github.com/sawgent/antigravity_migrator/releases/latest) sayfasından `AntigravityMigrator_v2.2.2.exe` dosyasını indirip doğrudan çalıştırabilirsiniz (Python kurulumu gerekmez).

### 2. Dışa Aktarma (Yedekleme)
1. **Dışa Aktar (Yedekle)** sekmesinde `.gemini` kök klasörünü ve hedef yedek klasörünü kontrol edin.
2. **"🔍 Projeleri ve Konuşmaları Tara"** butonuna basın.
3. Taşımak istediğiniz projeleri, ilişkili konuşmaları ve sistem verilerini seçin.
   - İsterseniz **"📦 Tek bir ZIP dosyası olarak sıkıştır"** seçeneğini işaretleyebilirsiniz.
4. **"🚀 Yerele Yedekle"** veya **"☁️ Buluta Yedekle (Drive)"** butonuna tıklayın.

### 3. Yeni Bilgisayara İçe Aktarma (Geri Yükleme)
1. Yeni bilgisayarda Antigravity'yi bir kez kurup açtıktan sonra kapatın.
2. Yedek klasöründeki `AntigravityMigrator_v2.2.2.exe` dosyasını çalıştırın (program yanındaki klasör veya ZIP yedeğini otomatik algılar).
   - Manuel seçim için **Klasör Seç...**, **📦 ZIP Seç...** veya **☁️ Buluttan Tara (Google Drive)** butonlarını kullanabilirsiniz.
3. Tarih karşılaştırmalarını kontrol edip aktarılacak öğeleri seçin ve **"📥 İçe Aktarmayı Başlat"** butonuna tıklayın.

---

## ☁️ Google Drive Kurulumu (İsteğe Bağlı)

Güvenlik ve gizlilik nedeniyle bu açık kaynak deposu veya yayınlanan EXE dosyası **hiçbir gömülü OAuth kimlik bilgisi (`client_secrets.json`) içermez**. Google Drive bulut yedeklemeyi kullanmak için kendi ücretsiz kimlik dosyanızı bir kez oluşturabilirsiniz:

1. [Google Cloud Console](https://console.cloud.google.com/) adresinde yeni bir proje oluşturun.
2. **APIs & Services > Library** bölümünden **Google Drive API**'yi etkinleştirin.
3. **APIs & Services > OAuth consent screen** bölümünde **External** seçip kendi Gmail adresinizi **Test users** listesine ekleyin.
4. **APIs & Services > Credentials > + Create Credentials > OAuth client ID** üzerinden **Desktop app** oluşturup JSON dosyasını indirin.
5. **⚙️ Ayarlar & Bulut** sekmesinden indirdiğiniz JSON dosyasını seçin (veya `client_secrets.json` adıyla EXE'nin yanına koyun) ve **"🔗 Google Hesabı ile Giriş Yap"** butonuna basın.

> **Gizlilik Notu:** Uygulama yalnızca en dar kapsam olan **`drive.file`** yetkisini ister; Drive'ınızdaki diğer kişisel dosyalarınıza erişmez. Oturum anahtarınız yalnızca kendi bilgisayarınızdaki `~/.gemini/antigravity_migrator_gdrive_token.json` dosyasında saklanır.

---

## 🛠️ Geliştiriciler İçin

### Kaynak Koddan Çalıştırma

```bash
pip install -r requirements.txt
python migrator.py
```

### Tek Dosyalık EXE Derleme

Windows üzerinde `build.bat` dosyasını çalıştırabilir veya doğrudan PyInstaller komutunu kullanabilirsiniz:

```bash
pyinstaller --onefile --noconsole --name "AntigravityMigrator_v2.2.2" --version-file "version_info.txt" migrator.py
```

*(Eğer kendi yerel derlemenize Google Drive kimliğinizi gömmek isterseniz `client_secrets.json` dosyasını proje köküne koyup `build.bat` çalıştırmanız yeterlidir; `.gitignore` bu dosyanın Git'e gönderilmesini engeller.)*

---

## 📂 Proje Yapısı

```text
antigravity_migrator/
├── migrator.py          # Ana Tkinter arayüzü, yedekleme/geri yükleme motoru ve sistem tepsisi
├── db_helpers.py        # SQLite yedekleme, filtreleme, birleştirme ve proje-konuşma eşleştirme
├── gdrive_sync.py       # Paralel ve MD5 artımlı Google Drive API v3 modülü
├── build.bat            # Tek tıkla Windows EXE derleme betiği
├── version_info.txt     # Windows EXE sürüm meta verisi
├── requirements.txt     # Python bağımlılıkları
├── CHANGELOG.md         # Sürüm değişiklik geçmişi
├── .gitignore           # Git dışlama kuralları (gizli JSON, token ve EXE dosyaları dahil)
├── LICENSE              # MIT Lisansı
└── README.md            # Dokümantasyon
```

---

## 📝 Değişiklik Geçmişi

Tüm sürüm notları için [CHANGELOG.md](CHANGELOG.md) dosyasına bakabilirsiniz.

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) kapsamında sunulmaktadır.
