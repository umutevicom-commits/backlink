# BoardBlog Global Backlink Studio V3

BoardBlog için hazırlanmış, GitHub Pages üzerinde çalışan statik ve yerel-veri tabanlı backlink fırsat yönetim aracıdır.

## V3 özellikleri
- Niş ve dile göre Google, Bing ve DuckDuckGo arama sorguları oluşturma
- Açık blog yorumu, konuk yazı, topluluk ve kaynak sayfası fırsatlarını keşfetmek için arama bağlantıları
- Blog / yazı fırsatlarını ekleme, filtreleme ve durumlarını takip etme
- Her kaynağa özel özgün katkı taslağı hazırlama, kaydetme ve kopyalama
- Backlink kaynak/hedef URL kayıt defteri
- JSON yedekleme ve içe aktarma
- CSV fırsat dışa aktarma
- Responsive arayüz, klavye ve mobil kullanım desteği
- Python ile build-time dosya doğrulaması ve GitHub Actions deploy

## Bilinçli teknik sınırlar
Bu paket, dış bloglara anonim/toplu yorum göndermez; hesap açmaz; CAPTCHA veya moderasyon sistemini aşmaz; dış sayfaları arka planda taradığını ya da backlink niteliğini otomatik doğruladığını iddia etmez. GitHub Pages statik hostingdir; Python burada yalnızca GitHub Actions derleme/doğrulama aşamasında çalışır. Üçüncü taraf sayfaların otomatik okunması çoğunlukla CORS ve erişim kurallarıyla sınırlıdır.

Arama sorguları gerçek arama motoru sayfalarını kullanıcı tarafından açar. Sonuçları inceleyip yalnızca konuya uygun ve katkı sunabileceğin sayfaları manuel olarak kaydet. Yorumlarda tanıtım spam'i yapma; bağlantı yalnızca okuyucuya ek değer sağlıyorsa kullan.

## Yerel kullanım
`index.html` dosyasını bir tarayıcıda açabilirsin. Fetch/API bağımlılığı bulunmaz; uygulama verileri `localStorage` içinde saklanır.

## GitHub Pages yayınlama
1. ZIP içeriğini bir GitHub deposunun kök dizinine yükle.
2. GitHub deposunda **Settings → Pages → Build and deployment** bölümüne gir.
3. Source olarak **GitHub Actions** seç.
4. `main` dalına push et veya Actions içinden workflow'u çalıştır.
5. Yayın adresini Actions/Pages bölümünden al.

## Veri
Kayıtlar yalnızca kullanılan tarayıcıda saklanır. Tarayıcı verileri temizlenirse kaybolabilir; düzenli olarak JSON yedeği indir.
