# Sorun Giderme ve Kök Neden Kayıtları (TROUBLESHOOTING)

## 1. İçe aktarılan konuşmalar Antigravity kenar çubuğunda görünmüyor
- **Kök Neden:** İlk sürümlerde yalnızca `brain`, `config` ve `scratch` yedeklenip `conversations/*.db` ve `conversation_summaries.db` atlanmıştı.
- **Çözüm:** `db_helpers.py` ile WAL uyumlu SQLite `backup()` ve içe aktarmada `.bak_<tarih>` yedeği alarak kayıpsız birleştirme (`conversation_summaries`, `conversation_parents`, `conversations_fts`) eklendi.

## 2. Google Drive yüklemesi saatler sürüyor veya 3 KB'lık dosyada takılıyor görünüyor
- **Kök Neden:** Binlerce küçük dosyanın ardışık yüklenmesi ve ilerleme çubuğunun byte yerine son biten dosya adına göre güncellenmesi.
- **Çözüm:** 8 paralel iş parçacığı, 2 MB altı tek istekli yükleme, 4 MB parçalı byte-bazlı ilerleme, canlı aktif dosya gösterimi ve ağır geliştirici klasörlerini atlama eklendi.

## 3. PyInstaller `--specpath "build"` ile göreli `--add-data` / `--version-file` hatası
- **Kök Neden:** `--specpath "build"` verildiğinde PyInstaller göreli yolları proje kökü yerine `build/` dizinine göre çözer.
- **Çözüm:** `build.bat` ve `build_macos.sh` içinde `%~dp0` ve `${PWD}` ile tam mutlak yollar kullanılır.

## 4. macOS Koyu Temada (Dark Mode) beyaz liste arka planı ve çerçeveli onay kutuları
- **Kök Neden:** Sabit `#ffffff` / `#f8fafc` kart renkleri ve `ttk.Checkbutton` bileşeninin macOS `systemWindowBackgroundColor` değerini miras alması.
- **Çözüm:** `systemWindowBackgroundColor` üzerinden dinamik açık/koyu tema paleti oluşturuldu ve tüm butonlar doğal `ttk.Button` bileşenine taşındı.

## 5. macOS ilk açılışta *"hasarlı / güvensiz olabilir, Çöp Sepeti'ne taşı"* uyarısı
- **Kök Neden:** İnternetten indirilen dosyalara eklenen `com.apple.quarantine` etiketi ve ücretli Apple Developer ID notarization yerine ad-hoc imza kullanılması.
- **Çözüm:** Uygulama `/Applications/` altına taşındıktan sonra tek seferlik `xattr -cr /Applications/AntigravityMigrator.app` çalıştırılır.

## 6. Yol doğrulama raporunda Git repolu projeler görünmüyor
- **Kök Neden:** Antigravity, Git reposu bağlı projelerde yolu `res["folderUri"]` yerine `res["gitFolder"]["folderUri"]` içine yazar.
- **Çözüm:** `validate_restored_project_paths()` her iki alanı da okuyacak şekilde güncellendi (`v2.4.0`).

## 7. `config/` geri yüklemesi mevcut ayarların üzerine yazıyor
- **Kök Neden:** `_restore_from_extracted_dir()` içinde `config` hedefinde mevcut dosya kontrolü veya güvenlik yedeği yoktu.
- **Çözüm:** Mevcut `config/` veya kök `AGENTS.md`/`GEMINI.md` varsa kullanıcıya **Birleştir (mevcutları koru)** veya **Yedekle ve Üzerine Yaz (`config.bak_<tarih>`)** seçimi sunuluyor (`v2.4.0`).
