# Yol Haritası ve Bilinen Kısıtlar (ROADMAP)

## Bilinen Kısıtlar
- `config/config.json` ve `config/mcp_config.json` dosyaları için anahtar bazlı derin JSON birleştirme (deep merge) yerine dosya bazlı **Birleştir (mevcutları koru)** veya **Yedekle ve Üzerine Yaz** uygulanmaktadır.
- `custom_project` ("Ekstra Proje Klasörü Ekle") öğeleri geri yüklenirken orijinal yollarına değil `~/.gemini/antigravity/scratch/<proje>` altına kopyalanır.
- Ücretsiz macOS paketleri ad-hoc imzalıdır; ilk açılışta `xattr -cr` komutu gerekir.
- GitHub Actions üzerindeki `macos-latest` (arm64) runner'ları yoğunluk dönemlerinde zaman zaman kuyruk zaman aşımına uğrayabilir.

## Planlanan İyileştirmeler
- `config.json` ve `mcp_config.json` için isteğe bağlı anahtar bazlı birleştirme (deep merge) desteği.
- İçe aktarma sırasında `custom_project` öğeleri için orijinal/özel hedef klasör seçimi.
- Proje yol doğrulama raporunda eksik klasörler için doğrudan dosya seçiciyle URI güncelleme (yeniden bağlama) seçeneği.
- Büyük medya/indirme klasörlerini (`.mp4`, eski `.apk`/`.exe`) tarama ekranında isteğe bağlı filtreleme önerisi.
- GitHub Actions iş akışındaki Node.js 20 uyarılarını gidermek için action sürümlerini güncelleme.
