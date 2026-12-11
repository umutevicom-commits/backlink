# BoardBlog Comment Workspace (V6)

GitHub Pages + GitHub Actions ile çalışan, **sunucusuz ve ücretsiz** bir yorum taslağı çalışma masası.

- **Keşif (Actions, Python, yalnızca standart kütüphane):** herkese açık blog yazılarını bulur; `robots.txt`'i RFC 9309'a göre uygular; yalnızca **yerel, açık, girişsiz yorum formu** olan sayfaları tutar. Diğerleri (robots engeli, kapalı yorum, giriş zorunlu, Disqus/Facebook gibi üçüncü taraf eklenti, ince içerik) **otomatik elenir**. Dil makale metninden algılanır. Yerel şablon dilleri: tr, en, zh, es, de, fr, pt, ru, ja, id (diğer dillerde İngilizce taslak + uyarı).
- **Taslak:** yalnızca **yerel şablon** (API ve anahtar yok): makalenin gerçek bir başlığına atıf yapan, makale diliyle kısa yorum. "Tüm uygun adaylar için taslak hazırla" tek tuşla hepsini üretir.
- **Onay:** "Seçilenleri onayla" toplu çalışır (onay penceresiyle). **Gönderim otomatik değildir:** "Sıradaki onaylıyı aç + kopyala" her tıklamada tek siteyi açar ve yorumu panoya koyar; sen yapıştırıp gönderir, "Yayınlandı" işaretlersin.
- **BoardBlog bağlantısı (`https://boardblog.net`):** her taslakta isteğe bağlı onay kutusu; **varsayılan kapalı**; site bağlantıyı yasaklıyorsa devre dışı.
- **Yapmaz:** CAPTCHA/spam filtresi aşma, otomatik gönderim, giriş gerektiren alanlara erişme.

## Kurulum
1. Dosyaları (`.github` ve `.nojekyll` dahil) deponun `main` dalının köküne yükle.
2. **Settings → Pages → Source: GitHub Actions**.
3. **Actions → Discover and deploy → Run workflow**. İlk tarama bitince site dolar. Her gün 07:23 UTC'de ve her push'ta yeniden çalışır; önceki sonuçlar yayınlanmış siteden alınıp birleştirilir (depoya commit yazılmaz, `contents: read` yeterlidir).

## Kaynaklar (hepsi ücretsiz)
| Kaynak | Not |
|---|---|
| `seeds.txt` | **Anahtarsız, en güvenilir.** Blog ana sayfası verirsen herkese açık feed'inden son yazılar alınır. |
| Bing RSS | Resmî olmayan uç nokta. Çalışma zamanında `bing.com/robots.txt` kontrol edilir; izin yoksa atlanır. `config.json → use_bing:false` ile kapatılır. |
| Brave Search API | İsteğe bağlı. Repo **Secret**'ı `BRAVE_API_KEY` tanımlarsan kullanılır (kod/Pages'e girmez). |

## API anahtarı
Gerekmez. Hiçbir harici yapay zekâ servisine istek gitmez; sayfanın CSP'si de bunu engeller (`connect-src 'self'`).

## Testler
```
python -m unittest discover -s tests -p "test_*.py"   # keşif: robots, SSRF, dil, form algılama, uçtan uca (yerel sahte blog sunucusu)
node --test tests/client.test.mjs                      # taslak, kalite denetimi, güvenlik, kuyruk temizleme
python scripts/validate.py                             # şema, bağlantılar, i18n eşitliği, CSP, gizli anahtar taraması, JS sözdizimi
python tests/e2e_browser.py                            # isteğe bağlı: gerçek Chromium (pip install playwright)
```
Actions bu ilk üçünü her çalıştırmada koşar.

## Bilinen sınırlar (dürüst liste)
- Yerel mod şablon tabanlıdır; makaleyi "anlamaz", gerçek bir başlığa atıf yapar. Benzer taslaklar için uyarı verir. Kaliteli sonuç için yapay zekâ modu + elle düzenleme önerilir.
- Tarayıcıdan başka sitelerin içeriği okunamaz (CORS); bu yüzden analiz Actions'ta yapılır, istemci hazır bağlamı kullanır.
- "Giriş gerekmez" ve "bağlantı izinli" çıkarımları sayfa işaretlerine dayanır; kesin değildir. Yorum politikasını sen oku.
- Çoğu blog yorum bağlantılarını `nofollow` yapar veya spam sayar; SEO değeri düşüktür. Önce değer katan yorum yaz.
- Bing/Brave uçları ve GitHub Actions çalıştırması bu depoda **canlı test edilmedi** (geliştirme ortamında ağ yoktu).
- Toplu otomatik gönderim bilerek yoktur: spam sayılır, CAPTCHA/Akismet'e takılır ve alan adını kara listeye sokar.
