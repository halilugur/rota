# Durum

Son güncelleme: 8 Aralık 2026.

## Çalışan ve denenmiş

Aşağıdakilerin hepsi gerçek model (z.ai üzerinden `glm-5.4`) ve gerçek bir araçla (Gitea) çalıştırıldı.

| Parça | Nasıl denendi |
| --- | --- |
| Talep konuşması: ajan soru sorar, özeti ve kısa adı çıkarır, kod tabanı önerir | Uçtan uca deneme |
| Kaydetme: iş aracında kayıt açılır, spec yazımı kuyruğa girer | Uçtan uca deneme |
| Spec ajanı: şirket standardına göre spec, varsayım işaretleri, açık sorular | Uçtan uca deneme |
| Analist adımları: soru cevaplama, onay, üç nedenle geri gönderme | Uçtan uca deneme ve testler |
| Kod ajanı ve ayrı test ajanı, konteyner içinde | Uçtan uca deneme |
| Test ajanının üretim koduna dokunması geri alınır | Testler |
| Kanıt: testleri çalıştırıcı çalıştırır, sonuç commit durumuna ve PR'a yazılır | Uçtan uca deneme |
| Mühendis adımları: onay (kendi yetkisiyle merge), geri gönderme, devralma, geri verme | Uçtan uca deneme ve testler |
| Tech lead release, test grubu UAT onayı ve UAT hatası | Uçtan uca deneme ve testler |
| En fazla üç ajan denemesi, en fazla üç UAT turu, sonra mühendise geçiş | Testler |
| Aynı kişi bir işin bütün insan adımlarını tek başına tamamlayamaz | Testler |
| Kuyruk: bir işi tek pod alır, zamanlanmış iş, ölen işin geri alınması, olay tekilliği | Testler |
| Denetim kaydı değiştirilemez | Testler |
| Başarısız iş üç denemeye kadar yeniden denenir, bakım işi kendini zamanlar | Testler |
| Sıra bir gruba geçince bildirim kuyruğa girer ve işin içeriğini taşımaz | Testler |
| Ana dala doğrudan yazılamaz, yalnızca PR ile | Testler |
| Onaylanan değişiklik ana dalla çakışıyorsa birleşmez; ajan dalı ana dalla günceller, çakışmayı çözer, testler yeniden çalışır ve iş mühendise döner | Test ve gerçek bir çakışmayla (SIPARIS-9, 6 dakika) |
| Arayüz: Sırada, İşler, Talep, Ekip | Tarayıcıda bakıldı, formlar uçtan uca denendi |
| İş sayfası (`/is/<kayıt>`): işin durakları, şu anki durum cümlesi, geçmiş ve araç bağlantıları. Her eylemden sonra ne olduğu ve işin nereye gittiği söylenir | Tarayıcıda bakıldı, gerçek bir eylemle denendi; otomatik testi yok |
| Grup üyeliği, eski kod tabanı işareti, takım kuralları | Arayüzde var; yalnızca proje yöneticisi değiştirir |
| Model seçimi: modeller sağlayıcıdan canlı listelenir; proje yöneticisi rol başına varsayılanı (konuşma ve spec, kod, test) Ekip'te belirler, talebi anlatan kişi kendi talebi için değiştirebilir | Sıra kuralı testli; konuşma başka bir modelle gerçek çağrıyla denendi. Kod ve test ajanı varsayılandan farklı bir modelle uçtan uca denenmedi |
| Konuşma ajanı araç çağırır: kod tabanında arar, dosya okur, kayıt ve spec okur; neye baktığı yanıtın üstünde görünür. Araçlar konuşan kişinin kendi anahtarıyla çalışır | Döngü testli; gerçek modelle kod araştırması ve kayıt sorgusu denendi |
| Ajan onay veremez: kişi isterse eylemi önerir, arayüz bir teyit düğmesi gösterir, eylem kişinin yetkisiyle gerçekleşir | Testli; gerçek modelle öneri denendi. Düğmeye basılıp onayın tamamlanması bu yoldan denenmedi (düğme Sırada'daki uç noktayı çağırır) |
| Talep ekranında mesaj sırası (ajan yanıtlarken yazılanlar sırayla gider) ve yanıt alınamazsa yeniden yazmadan tekrar deneme | Tarayıcıda denendi; tekrar deneme testli |
| Kod düzenleme (`/is/<kayıt>/duzenle`): devralan mühendis dalı Rota içinde düzenler, kayıt kendi adına commit olur | Dosya güncelleme ve yeni dosya gerçek araçta geçici bir dalda denendi; ekran ve yetki denetimleri sunucudan ve tarayıcıda denendi. Arayüzden gerçek bir işin dalına kayıt yapılmadı |
| Ajanla denetimli geliştirme: düzenleme ekranının altındaki sohbette mühendis `@dosya` ya da `@dosya:12-20` ile yer anar; ajan dalı okur ve değişiklik önerir, mühendis her öneriyi farkıyla görüp onaylar, onaylanan dala mühendisin adıyla işlenir | Testli; gerçek modelle geçici bir dalda öneri alındı, onaylandı ve dala işlendiği doğrulandı. Arayüzdeki Uygula düğmesine gerçek bir işte basılmadı |
| Test dökümü: kod onayında ve iş sayfasında, bu işte eklenen testler spec maddesi başına gösterilir; test belirtilmeyen madde işaretlenir, kalan testin hata çıktısı görünür | Hesaplama testli; çalıştırıcı gerçek SIPARIS-9 dalında çalıştırıldı (22 yeni test bulundu). Ekran örnek veriyle görüldü. Test ajanının madde işareti yazdığı yeni bir iş uçtan uca yürütülmedi |
| Token harcamasının yaklaşık dolar karşılığı (sağlayıcının liste fiyatıyla) | Testli; ekranda görüldü |
| Token harcaması kişi ve iş adına kaydedilir, fişte ve tabloda görünür | Uçtan uca deneme |

Sayılar için bu dosyanın sonundaki "Deneme sonuçları" bölümüne bakın.

## Sonradan eklenenler ve sınırları

- **OIDC girişi** (`rota/auth.py`, `ROTA_AUTH=oidc`). Yetkilendirme kodu akışı PKCE, durum ve tek kullanımlık değerle; kimlik belirtecinin imzası, sağlayıcısı, kitlesi ve süresi doğrulanır (`pyjwt`). İsteğe bağlı rol şartı (`ROTA_OIDC_ROLE`), girişten sonra kalınan sayfaya dönüş, sağlayıcıdaki oturumu da kapatan çıkış. Yerel Keycloak 26 ile uçtan uca denendi (`deploy/keycloak/rota-realm.json`); geliştirme örneği artık bu girişle çalışır (`.env` içinde `ROTA_AUTH=oidc`), `scripts/arayuz_denemesi.py` ise `ROTA_AUTH=dev` ister. Yapılmayanlar: Keycloak gruplarının Rota gruplarına eşlenmesi, sağlayıcıdan gelen arka kanal çıkışı, oturum yenileme (oturum 8 saat sürer).
- **Takılan iş.** Ajan bir adıma hiç başlayamazsa (model ya da araç ulaşılamaz, ajan ortamı açılamaz) işçi üç kez dener; yine olmazsa iş `takildi` olarak işaretlenir (`flow.takildi_isaretle`), proje yöneticisinin (atanmamışsa talep sahibinin) masasına düşer ve fişte olası neden, hatanın anahtarları gizlenmiş özeti ve "Yeniden dene" (`flow.yeniden_dene`) bulunur. Model adresi bozularak gerçek bir takılmayla denendi (SIPARIS-28). Araç da yanıt vermiyorsa işaret yazılamaz; o durum yalnızca işçi günlüğünde kalır.
- **GitLab** (`rota/adapters/gitlab.py`). Çekirdek artık ürün adı bilmez (`Arac`, `AracHatasi`; sözleşme `adapters/base.py`). Yerel GitLab CE 17.11 ile denendi: bağdaştırıcı sınaması `tests/test_gitlab.py` (8 test) ve bir talep konuşmadan UAT'a kadar (`scripts/uctan_uca.py`; spec, kod, test, merge request, birleştirme, release). GitLab'e özgü iki davranış: yorumu yalnızca yazarı değiştirebildiği için durum yorumu yazar başınadır ve en son güncellenen geçerlidir; birleştirme dalın güncel commit'ine bağlanır. Geliştirme örneği şu an GitLab'e bağlı (`.env`; veritabanı `rota_gitlab`), Gitea verisi `rota` veritabanında durur. Yapılmayanlar: alt gruplar, onay kuralı ya da zorunlu pipeline olan projeler, arayüzde "PR" sözcüğünün araca göre değişmesi, proje başına farklı araç.
- **Üç bağımsız sağlayıcı ve Atlassian Data Center.** İş kayıtları, belgeler ve kod ayrı sağlayıcılardır (`ROTA_ISSUE_PROVIDER`, `ROTA_DOCS_PROVIDER`, `ROTA_CODE_PROVIDER`; `adapters/birlesik.py`), kişi her biri için ayrı erişim anahtarı tanımlar. Bağdaştırıcılar: `jira_dc.py`, `confluence_dc.py`, `bitbucket_dc.py`. Yerelde Jira 10.3, Confluence 9.2 ve Bitbucket 9.4 ile (Atlassian'ın 3 saatlik geliştirici lisansları, `scripts/dev_setup_atlassian.py`) bağdaştırıcı sınamaları (9 test) ve bir talep konuşmadan UAT'a kadar denendi (SIPARIS-11). Geri dönüş yolları da arayüz üzerinden denendi (`scripts/arayuz_denemesi.py`, SIPARIS-18): spec reddi, talebe devam, kodu geri gönderme, devralma ve kod düzenleyici (ajan önerisi Bitbucket'a kişinin adıyla işlendi), geri verme, UAT hatası ve ikinci tur. Deneme bittikten sonra üç ürün durduruldu (konteynerler ve verileri duruyor; `rota_atlassian` veritabanı da). Geliştirme örneği GitLab düzenine döndü (`.env`; veritabanı `rota_gitlab`). Yapılmayanlar: Atlassian Cloud, proje eşlemesinin arayüzü, Jira açıklamalarının wiki biçimine çevrilmesi, lisans süresi dolduğundaki davranış, Sırada ve İşler ekranlarının kendiliğinden yenilenmesi, karışık kurulumun (GitLab ve Gitea) birleştirme adımı (deneme test adımında kesildi).
- **OpenShift kurulum dosyaları** (`deploy/`). Bir kümede çalıştırılmadı.
- **Uygulama imajı** (`Dockerfile`). Oluşturuldu ve bağımlılıkların yüklendiği doğrulandı; arayüz ya da işçi bu imajla çalıştırılmadı (geliştirmede doğrudan çalışıyorlar).

## Yazılmadı

- **GitHub ve Atlassian Cloud bağdaştırıcıları.** Gitea, GitLab ve Atlassian Data Center (Jira, Confluence, Bitbucket) bağdaştırıcıları yazıldı ve gerçek ürünlerle denendi; GitHub ile Atlassian Cloud için bağdaştırıcı yok. Sözleşme `rota/adapters/base.py` içinde.
- **OpenShift'te ajan Job'ı başlatma.** Başlatıcı şu an `docker run` kullanıyor. Kümede Kubernetes API'sine Job gönderen sürümü yazılmalı; şablonu `deploy/ajan-job.yaml`.
- **Pipeline entegrasyonu.** Şirketin kendi pipeline'ının sonucunu okuma ve yeniden tetikleme yok. Testleri ajan konteyneri çalıştırıyor ve sonucu commit durumu olarak yazıyor.
- **Tam bir geliştirme ortamı.** Devralan mühendis dalı Rota'nın içinde düzenleyip kaydedebiliyor (dosya listesi, değişen dosyalar, metin düzenleyici, dala commit). Sözdizimi renklendirme, kod tamamlama, terminal ve testleri kaydetmeden çalıştırma yok; bunlar için gömülü bir VS Code gerekir.
- **Bildirim kanalları.** Sıra bir gruba geçtiğinde `ROTA_NOTIFY_WEBHOOK` adresine bir bildirim gönderiliyor (işin içeriği olmadan, yalnızca bağlantı). Teams, e-posta, WhatsApp ve Telegram için ayrı bağdaştırıcılar ve kişinin kanal seçimi yok. Webhook yalnızca testte sahte bir adrese karşı denendi.
- **Analistler arası itiraz akışı**, **düzeltmeden kural çıkarma** ve **kişisel kurallar.** Takım kuralları var ve ajana veriliyor; kişisel olanlar ve otomatik öneri yok.
- **Birden çok kod tabanında paralel çalışma ve sözleşme yazan planlayıcı ajan.** Bir iş birden çok kod tabanına dokunabiliyor ama ajan onları sırayla işliyor.
- **Eski kod tabanına yazma engeli araç düzeyinde değil.** Eski işaretli kod tabanı talepte seçilemiyor ve ajan orada başlatılmıyor (testli), ama ajanın servis hesabının o depodaki yazma yetkisi araçta kaldırılmıyor.
- **Araç anahtarlarının şifreli saklanması.** `kisi_anahtar` tablosunda düz metin duruyor.
- **Token limiti ve limit dolunca bekleme.** Harcama kaydediliyor, sınır uygulanmıyor.
- **Ölçüm ekranı ve yönetici görünümü.**
- **Konuşma ajanının internette araştırması.** Araçları yalnızca projenin kod tabanlarına ve kayıtlarına bakar. Spec ajanı hâlâ araçsız, kod tabanını okumadan yazıyor.

## Bilinen sınırlar

- İş aracından yapılan okumalar sayfa gösterirken 3 saniye önbelleğe alınır (projeler ve kod tabanları 60 saniye). Başkasının ya da işçinin yaptığı bir değişiklik ekranda en geç 3 saniye sonra görünür. Bir işi değiştiren adımlar önbelleği kullanmaz, aracı her zaman taze okur. Çok sayıda açık işte ilk yükleme yine de yavaşlar; durum araçta durduğu için her iş ayrı okunur.
- Talep ekranında mesaj gönderince sayfa, ajan yanıtlayana kadar bekliyor. Canlı akış yok.
- Arayüz metinlerinde ürün adı bağdaştırıcıdan geliyor, ama bazı terimler ("PR", "release") sabit.
- Geliştirme ortamında örnek Gitea projesi herkese açık, böylece araç bağlantıları girişsiz açılıyor. Gerçek araçta bağlantılar kişinin kendi oturumuyla açılır.
- Geliştirme modunda kişi bir çerezle seçiliyor. Bu mod üretimde açık bırakılmamalı.

## Deneme sonuçları

İki uçtan uca deneme yapıldı, ikisi de gerçek model ve gerçek araçla.

| Deneme | Yol | Süre | Harcama |
| --- | --- | --- | --- |
| `scripts/uctan_uca.py` | Düz yol: talep, 3 açık soru, spec, kod, test (35 test geçti), onay, release, UAT | 7,5 dakika | 489 bin token |
| `scripts/arayuz_denemesi.py` | Arayüz formları üzerinden, geri dönüşlerle | 44 dakika | 5,8 milyon token |

İkinci denemede yürüyen geri dönüş yolları: spec'in nedeniyle geri gönderilmesi, talep sahibinin konuşmaya devam etmesi, kodun notla ajana geri gönderilmesi, devralma ve geri verme, test ajanının bir testi kalan bulması üzerine işin kendiliğinden kod ajanına dönmesi, UAT'ta bildirilen hatanın ajana dönmesi ve ikinci turda geçmesi.

Birim ve bütünleşme testleri: 106 test; araçlar kapalıyken 93'ü geçer, gerçek ürün gerektiren 13'ü atlanır (`.venv/bin/python -m pytest -q`). Testler kendi veritabanını (`rota_test`) kullanır.

### Denemelerde görülenler

- Spec ajanı aynı talep için üç tur açık soru sordu. Soruların tek turda toplanması için istem iyileştirilmeli.
- Geri dönüşlü bir iş, düz bir işin yaklaşık on iki katı token harcadı. Her ajan turu kod tabanını baştan okuyor.
- İlk denemede spec ajanının yanıtı JSON içinde bozuldu ve iş takıldı. Yanıt biçimi düz işaretlere çevrildi ve başarısız işler üç denemeye kadar yeniden deneniyor.
- Bakım işi kendini yeniden zamanlamıyordu, düzeltildi.
- Test ajanı gereğinden çok test yazıyor: küçük bir özellik için yüzlerce test üretti. İstemde bir üst sınır ya da "spec maddesi başına birkaç test" kuralı gerekli.
- Ajanın özeti fişe ham haliyle giriyordu; biçim işaretleri atılıp cümle sınırında kesilecek şekilde düzeltildi.
