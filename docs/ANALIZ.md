# V5 → V6 satır satır analiz

Ölçüm (eski `data/opportunities.json`): 35 aday, 18'i incelenmiş, **0'ında yorum sinyali**; 10'u tek alan adı, geri kalanı Wikipedia, Merriam-Webster, WhatsApp, Google, NASA, W3 gibi blog olmayan siteler; 17 kayıt hiç incelenmemiş.

## Hatalar
| # | Dosya | Sorun | Çözüm |
|---|---|---|---|
| 1 | discover.py:34 | robots regex'i ham string içinde `\\s` yazıldığından **hiçbir zaman eşleşmez**; robots kontrolü fiilen yoktu | RFC 9309 ayrıştırıcı (grup seçimi, en uzun eşleşme, `*`/`$`), 5xx/401/403 → engelli |
| 2 | discover.py:13-18 | `clean()` sorgu dizesini siler: `?p=123` yazıları ana sayfaya dönüşür | yalnızca izleme parametreleri silinir |
| 3 | discover.py:62-65 | Her koşuda yalnızca ilk 18 aday incelenir, kalan 17 hiç incelenmeden listelenir | incelenmeyen aday listelenmez; bütçe + önceki sonuçla birleştirme |
| 4 | discover.py:66 | Tüm aramalar başarısız olursa dosya boş veriyle **üzerine yazılır** | önceki veri korunur, atomik yazım |
| 5 | discover.py:24 | `"blogger"`/`"respond"` alt-dizgisi herhangi bir etikette yanlış pozitif; script/style metni de yorum ifadesi aramasına girer | yapısal ayrıştırma: form/textarea/iframe/özellik sinyalleri, script/style atlanır |
| 6 | discover.py:63 | Puan `"blog" in title` gibi anlamsız ölçütlerle | şeffaf puan (form, bağlam, platform, CAPTCHA, başlık, açıklama) |
| 7 | discover.py:54 | Sorgular tek dil/konu; bölge parametresi yok; Wikipedia vb. filtrelenmiyor | 10 dil × yerel yorum ifadeleri, `mkt`, alan adı engel listesi, alan başına üst sınır |
| 8 | discover.py:58 | Snippet'te HTML varlıkları çözülmüyor (`&amp;`) | `html.unescape` |
| 9 | app.js | `sort=newest` seçeneği HTML'de var, JS'te yok | gerçek `checked_at` ile uygulandı |
| 10 | app.js | Düzenlenen onaylı taslak "ONAYLANDI" kalıyordu | düzenleme onayı geri alır |
| 11 | app.js | Her taslağın sonuna bağlantı **zorunlu** eklenir; metin yalnızca Türkçe, 4 genel kalıp | bağlantı isteğe bağlı/varsayılan kapalı; 10 dilde şablon + yapay zekâ modu |
| 12 | style.css | `.results{display:grid}` ama eleman `id="results"`: **kural hiç uygulanmıyordu** | `#results.grid` |
| 13 | app.js | `dialog#detail` ve `close` düğmesi ölü kod; `alert()` ile engelleyici bildirimler | kaldırıldı; `role=status` bildirim + `<dialog>` onay |

## Güvenlik
| Sorun | Çözüm |
|---|---|
| `href` için yalnızca HTML kaçışı; veri kurcalanırsa `javascript:` URL'si | `safeUrl()` (yalnızca http/https), içe aktarmada `sanitizeItem` |
| CSP yok; Referer sızıntısı | katı CSP (`script-src 'self'`, `connect-src` yalnızca 3 sağlayıcı), `no-referrer`, `noopener` |
| Google Fonts `@import` (3. taraf, render engelleyici, KVKK/GDPR) | sistem yazı tipleri |
| Keşif: SSRF/yönlendirme zinciri, sınırsız boyut, DTD içeren XML | genel IP doğrulaması (her yönlendirmede), 1,5 MB sınır, DTD/ENTITY reddi |
| Üçüncü taraf makale metni → prompt injection | `<article>` içi "güvenilmez veri" talimatı, `<>` temizleme, çıktıda URL/markdown temizliği, kullanıcı onayı |
| API anahtarı | repoda yok; bellek/sekme oturumu; `localStorage` yasak (validate.py denetler); anahtar URL'ye değil başlığa konur |
| `localStorage.setItem` try/catch'siz | güvenli sarmalayıcı + bellek yedeği + uyarı |

## Performans, erişilebilirlik, uyumluluk
Tek satırlık minify kaynak → okunabilir ES modülleri; cache-buster yerine `no-cache`; 30'luk sayfalama; 9-10 px yazılar → 14-16 px, 44 px dokunma hedefi; etiketsiz alanlar → etiket/aria; `:focus-visible`; `prefers-reduced-motion`; açık/koyu tema; mobil (390 px) yatay kaydırma yok; workflow: `contents: write` → `read`, `concurrency`, `timeout`, `fetch-depth: 0` kaldırıldı, artefakt `_site` (repo kökü yerine), testler dağıtımdan önce.

## Kasıtlı olarak yapılmayanlar
Otomatik gönderim, CAPTCHA/spam filtresi aşma, giriş gerektiren sayfalar, Disqus/Facebook eklentileri.
