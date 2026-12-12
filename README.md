# BoardBlog Comment Workspace (V6.1)

Yalnızca **GitHub Pages + GitHub Actions** üzerinde çalışan, sunucusuz ve ücretsiz bir yorum **taslağı** çalışma masası.
Robots.txt'e uyan, yorumu açık ve girişsiz blog yazılarını bulur; makalenin kendi başlıklarından, makale dilinde kısa taslaklar hazırlar.
**Hiçbir şey otomatik gönderilmez.** Her taslağı sen okur, düzenler, onaylar ve kaynak sitede kendin yayınlarsın. CAPTCHA/anti-spam aşılmaz.

## Hemen kullanım (tarama gerektirmez)
Sayfanın üstündeki **"Kendi bağlantılarını ekle"** alanına her satıra `https://blog.example/yazi | yazıdaki gerçek bir başlık` yaz → makale dilinde taslak oluşur ve onay kuyruğuna düşer. Bu sayfalar otomatik denetlenmediği için onaylarken yorumların açık/girişsiz/politikaya uygun olduğunu kendin doğruladığını onaylarsın. "Sıradaki onaylıyı aç + kopyala" yorumu panoya alır ve kaynağı açar; yapıştırıp göndermek sende. Uygulama hiçbir siteye kendisi yorum **göndermez** (bilinçli güvenlik kararı).

## Form doldurma yardımcısı (yer imi)
Kuyruk bölümündeki **"Form doldurma yardımcısı"** açılır: adını ve e-postanı yaz (yalnızca senin tarayıcında kalır, depoya/sunucuya gitmez), "BoardBlog Doldur" düğmesini yer imleri çubuğuna sürükle. Sonra "Sıradaki onaylıyı aç + kopyala" ile siteyi aç ve yer imine tıkla: görünür Ad, E-posta ve yorum alanları dolar. **Göndermeyi, CAPTCHA'yı ve son kontrolü sen yaparsın**; gizli (honeypot) alanlara, web sitesi alanına ve CAPTCHA'ya dokunmaz. Blogger gibi iframe formlarında ve yer imlerini engelleyen (CSP) sitelerde çalışmaz; yorumu elle yapıştır.

## ÖNEMLİ: gizli `.github` klasörü
Web arayüzünden sürükle-bırak yükleme `.github/` klasörünü atlayabilir; eski workflow kalırsa yeni dosyalarla uyumsuz çalışır. GitHub'da *Add file → Create new file* ile dosya adına `.github/workflows/pages.yml` yaz ve `GITHUB-WORKFLOW/pages.yml` içeriğini yapıştır (ya da `git push` ile yükle). Eski workflow artık dağıtımı engellemez, yalnızca uyarı verir.

## Kurulum
1. Repoyu GitHub'a yükle → *Settings → Pages → Source: GitHub Actions*.
2. *Actions → Discover and deploy → Run workflow* (ilk tarama; istersen "urls" kutusuna denetlenecek blog/yazı bağlantılarını yaz). Sonra her gün 07:23 UTC'de otomatik çalışır.
3. `seeds.txt` içine yorum yapabileceğin blogları ekle (en güvenilir kaynak). Boş bırakılabilir.
4. Not: 60 gün depo etkinliği olmazsa GitHub zamanlanmış iş akışını durdurur; *Run workflow* ile yeniden başlat.
Push'lar siteyi yeniden dağıtır ama **tarama yapmaz**; önceki veri korunur (keşif çökerse de).

## Keşif kaynakları (dürüst durum, Aralık 2026)
| Kaynak | Durum |
|---|---|
| `seeds.txt` (Blogger/WordPress/özel alan adı; feed otomatik bulunur) | Anahtarsız, **ana yol** |
| WordPress.com Reader API (etiketlerle, `comments_open` bilgisi gelir) | Anahtarsız, varsayılan açık. Canlı olarak bu ortamda test edilemedi; hata olursa "Tarama özeti"nde görünür |
| Marginalia (bağımsız küçük web dizini) | `use_marginalia: true` ile. Paylaşılan `public` anahtar sınırlı; ücretsiz anahtarlar **ticari olmayan** kullanım içindir |
| Bing RSS | Varsayılan **kapalı** (`use_bing`). Resmî API Ağustos 2025'te kapandı; sonuç sayfasını otomatik sorgulamak Microsoft koşullarına aykırı. Yalnızca bing.com/robots.txt izin verirse ve sen açarsan denenir |
| Brave Search API | Ücretsiz katman kaldırıldı (ücretli, kredi kartı gerekir) → isteğe bağlı `BRAVE_API_KEY` secret'ı |
| Google, Yandex, Yahoo, AOL, Windows/MSN, ChatGPT, Wikipedia | **Kullanılmıyor.** Yahoo/AOL/Windows/MSN aramaları zaten Bing altyapısıdır; Yandex Search API ücretlidir (~4 USD/1000 sorgu); Google'ın robots.txt'i /search'ü yasaklar ve koşulları bunu açıkça yasaklar. Bing Search API kapandı, Google Programmable Search JSON API 1 Ocak 2027'de kapanıyor, diğerlerinin sonuç sayfalarını taramak robots/ToS'a aykırı; Wikipedia blog/yorum kaynağı değil. Bunları "tarıyormuş gibi" göstermek sahtelik olurdu |

Yapay zekâ API'si **yok**. Taslaklar tarayıcıda yerel şablon + makalenin gerçek başlığından üretilir (14 dil: ar, de, en, es, fr, id, it, ja, ko, nl, pt, ru, tr, zh). Şablon tabanlıdır, makaleyi "anlamaz"; göndermeden önce oku ve kendi sözlerinle düzenle. Kuyruktaki taslaklara benzemeyen varyant otomatik seçilir. ko/ar/it/nl şablonları ana dili konuşan biri tarafından gözden geçirilmelidir.

## API anahtarı
Anahtarlar yalnızca *Settings → Secrets → Actions* içine girilir (`BRAVE_API_KEY`, `MARGINALIA_API_KEY`); depoya ya da tarayıcı koduna asla yazılmaz. Anahtarsız da tam çalışır.

## BoardBlog bağlantısı
Varsayılan **kapalı**; taslak başına açılır, onaylarken sitenin yorum politikasını okuduğun ayrıca sorulur. Bağlantıyı yasaklayan siteler için devre dışıdır.

## Testler
```
python3 -m unittest discover -s tests -p "test_*.py"   # 30 test: keşif, robots, SSRF, yönlendirme
node --test tests/client.test.mjs                       # 18 test: taslak, kalite kapısı, depolama, ikonlar
python3 scripts/validate.py                             # şema, bağlantılar, i18n, CSP, sır taraması, ikon adları
python3 tests/e2e_browser.py                            # gerçek Chromium (pip install playwright): 51 kontrol, 390/768/1280px
```
Lucide ikonları `node scripts/build_icons.mjs` ile üretilir (`npm i --no-save react react-dom react-icons`).

## Bilinen sınırlar
- Blogger yorum formu bir iframe'dedir; girişin gerekip gerekmediği dışarıdan anlaşılamaz (kartta uyarı çıkar).
- Bir sitenin yorum politikasını otomatik okuyamayız; onay sizdedir.
- Keşif sonucu, seeds ve kaynak erişimine bağlıdır; boş sonuç gerçekten boş demektir, sahte veri gösterilmez.

Lisans: MIT. Simgeler: [Lucide](https://lucide.dev) (ISC).

## Otomasyon (V6.7)

- **Taslaklar otomatik hazırlanır:** yeni bulunan her uygun sayfa için tarayıcıda yerel taslak oluşur (kutu işaretli gelir; kapatabilirsin). Taslaklar **onay bekler**, silinen taslak tekrar oluşmaz.
- **Hatasız tümünü onayla:** kalite kontrolünden geçen tüm taslakları tek onayla işaretler.
- **Sıralı gönderim çubuğu:** "Sıradakini aç" ile sayfa açılır, yorum panoya kopyalanır; formu sen gönderince alttaki çubukta **Gönderdim → sonraki** tek tık yeter.
- Yorumların üçüncü taraf sitelere **uygulama tarafından otomatik gönderilmesi yoktur**: GitHub Pages sunucusuz olduğundan teknik olarak mümkün değildir; ayrıca site sahiplerinin kuralları, CAPTCHA ve spam politikasıyla çelişir.
