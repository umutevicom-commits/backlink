# BoardBlog Global Backlink Engine V4

GitHub Pages + ücretsiz GitHub Actions üzerinde çalışan zamanlanmış herkese açık blog keşif ve yorum-sinyali inceleme sistemi.

## Gerçekten ne yapar?
- GitHub Actions her gün 07:17 UTC'de (Türkiye saatiyle normalde 10:17) çalışır; Actions > Run workflow ile elle de başlatılabilir.
- `config.json` içindeki sorguları Bing RSS üzerinden arar.
- Blog adaylarını tekilleştirir; sınırlı sayıda herkese açık sayfayı inceler.
- Robots.txt kontrolü yapar; WordPress/Blogger/Disqus/genel yorum formu işaretlerini ve giriş/CAPTCHA sinyallerini arar.
- Sonuçları `data/opportunities.json` dosyasına kaydeder ve Pages panelinde gösterir.

## Sınırlar
Bu sistem yorum göndermez, hesap açmaz, CAPTCHA aşmaz veya spam filtresini atlatmaz. Yorum işaretleri anonim yorum izni ya da dofollow backlink kanıtı değildir. JavaScript/iframe ile yüklenen formlar kaçabilir. Bing RSS ücretsiz ve anahtarsızdır; erişim ve sonuç kapsamı değişebilir. GitHub cron gecikebilir. Gerçek yayın kararı ve katkı gönderimi kullanıcı tarafından, ilgili sitenin kurallarına uygun yapılır.

## Kurulum
1. ZIP'i açıp içindeki tüm dosyaları GitHub deposunun köküne yükle. `.github` gizli klasörünün de yüklendiğinden emin ol.
2. Depo `main` dalında olsun.
3. **Settings → Actions → General → Workflow permissions** altında **Read and write permissions** seç.
4. **Settings → Pages** bölümünde Source olarak **GitHub Actions** seç.
5. **Actions** sekmesinde `BoardBlog V4 Global Discovery and Pages Deploy` iş akışını açıp **Run workflow** ile ilk taramayı başlat.
6. İşlem tamamlanınca Pages adresini Actions/Pages alanından al. Sonraki taramalar günlük çalışır.

## Yapılandırma
`config.json` içindeki `target_url`, `search_queries`, `max_results_per_run`, `max_pages_to_inspect` ve `delay_between_page_checks_seconds` değerlerini düzenleyebilirsin. Sorguları BoardBlog'un teknoloji, Blogger, WordPress, web geliştirme ve SEO konularına göre özelleştir.

## Sorun giderme
Actions loglarında `Run public blog discovery` adımını incele. `data/opportunities.json` içindeki `errors` alanına bak. Veri güncellenmiyorsa workflow izinlerini Read and write yap. Zamanlanmış workflow yalnızca varsayılan dalda etkin olur; ilk çalıştırmayı elle başlat.

## Gizlilik
API anahtarı veya kullanıcı parolası gerekmez. Sonuçlar herkese açık GitHub deposunda tutulur; gizli bilgi ekleme.
