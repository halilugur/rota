<p align="center">
  <img src="./rota/web/static/logo.svg" alt="Rota logosu" width="84" height="84" />
</p>

<h1 align="center">Rota</h1>

<p align="center">
  Talepten UAT'a: ajanların hazırladığı işi kanıtıyla birlikte doğru insana devreden ince bir katman.
</p>

<p align="center">
  <a href="https://github.com/halilugur/rota/actions/workflows/ci.yml"><img src="https://github.com/halilugur/rota/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-f0907c.svg" alt="Lisans: Apache-2.0" /></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-1d1613.svg" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/PostgreSQL-17-1d1613.svg" alt="PostgreSQL 17" />
</p>

---

> **In English.** Rota is a thin layer that walks a request from idea to UAT release with AI agents, and hands every decision to the right human together with the evidence. Agents write the spec, the code and the tests; analysts, engineers, tech leads and testers approve, send back or take over. It runs on top of the issue, docs and code tools a company already uses (Gitea, GitLab, Jira / Confluence / Bitbucket Data Center) and does not replace them. The interface and the documentation are in Turkish.

Rota, bir talebin UAT release'ine kadar olan yolunu ajanlarla yürütür ve her adımda sorumluluğu doğru insana devreder. Şirketin iş, belge ve kod araçlarının üstünde çalışır, onların yerine geçmez: işin durumu kendi veritabanında değil, aracın kaydında durur.

<p align="center">
  <img src="./docs/img/sirada.png" alt="Sırada ekranı: analistin önüne gelen açık soru fişi" width="860" />
</p>

## İçindekiler

- [Nasıl çalışır](#nasıl-çalışır)
- [Öne çıkanlar](#öne-çıkanlar)
- [Ekranlar](#ekranlar)
- [Hızlı başlangıç](#hızlı-başlangıç)
- [Desteklenen araçlar](#desteklenen-araçlar)
- [Kimlik (OIDC)](#kimlik-oidc)
- [Model sağlayıcısı](#model-sağlayıcısı)
- [Ayarlar](#ayarlar)
- [Yapı](#yapı)
- [Testler](#testler)
- [Durum](#durum)
- [Lisans](#lisans)

## Nasıl çalışır

```mermaid
flowchart LR
    T["Talep<br/><i>ürün grubu</i>"] --> S["Spec<br/><i>spec ajanı</i>"]
    S --> SO["Spec onayı<br/><i>analist grubu</i>"]
    SO --> K["Kod<br/><i>kod ajanı</i>"]
    K --> TE["Test<br/><i>test ajanı</i>"]
    TE --> KO["Kod onayı<br/><i>mühendis grubu</i>"]
    KO --> R["UAT release<br/><i>tech lead grubu</i>"]
    R --> U["UAT testi<br/><i>test grubu</i>"]
    SO -. geri gönderir .-> T
    KO -. geri gönderir .-> K
    U -. hata bildirir .-> K
```

1. Ürün sahibi bir proje seçer ve talebini ajanla konuşarak olgunlaştırır. Kaydedene kadar konuşma yalnızca ona görünür.
2. Kaydedince iş aracında kayıt açılır ve spec ajanı spec'i yazar. Bilemediği noktaları analiste açık soru olarak sorar.
3. Analist soruları cevaplar ve spec'i onaylar ya da nedeniyle talep sahibine geri gönderir.
4. Kod ajanı kodu, ardından ayrı bir test ajanı testleri yazar. Testler geçerse kanıtıyla birlikte bir değişiklik isteği açılır.
5. Mühendis onaylar (değişiklik kendi yetkisiyle birleşir), geri gönderir ya da işi devralır.
6. Tech lead UAT release alır; test grubu UAT'ı onaylar ya da hatayı ajana geri gönderir.

Ajan bir işi üç denemede tamamlayamazsa ya da UAT'ta üç turdan sonra hata sürerse iş bir mühendise geçer. Ajan bir adıma hiç başlayamazsa iş "Ajan çalıştırılamadı" olarak işaretlenir ve proje yöneticisinin masasına düşer.

## Öne çıkanlar

- **Karar insanda, kanıt yanında.** Her adım bir karar fişi olarak ilgili grubun önüne gelir: ne hazırlandı, hangi testler geçti, ne kadar token harcandı, sonraki adım ne.
- **Ajan onay veremez.** Onay, geri gönderme ve birleştirme kişinin kendi erişim anahtarıyla, kendi yetkisiyle gerçekleşir. Aynı kişi bir işin bütün insan adımlarını tek başına tamamlayamaz.
- **Kanıt beyan değil, çıktıdır.** Testleri ajan değil çalıştırıcı çalıştırır; sonuç commit durumuna ve değişiklik isteğine yazılır. Test ajanı üretim koduna dokunursa değişikliği geri alınır.
- **Araçlarınız yerinde kalır.** İş kayıtları, belgeler ve kod birbirinden bağımsız üç sağlayıcıdır; Gitea, GitLab ve Atlassian Data Center desteklenir, karışık kurulum da olur.
- **Durum araçta durur.** İşin adımı, denemeleri ve kanıtı iş aracındaki kayıtta tutulur. Biri kaydı araçta elle değiştirirse geçerli olan onun değişikliğidir.
- **Takım kuralları.** Proje yöneticisinin yazdığı kurallar spec ve kod ajanlarına yönerge olarak verilir ve hangi kuralların uygulandığı fişte görünür.
- **Modelden bağımsız.** Anthropic'in mesaj biçimini konuşan her sağlayıcıyla çalışır; ajan konteynerinin içinde hangi modelin çalıştığı çekirdeği ilgilendirmez.
- **Kurumsal giriş.** OpenID Connect (Keycloak ve keşif belgesi sunan her sağlayıcı), Rota görünümünde bir Keycloak giriş temasıyla birlikte.
- **Değiştirilemeyen denetim kaydı.** Denetim satırları yalnızca eklenir; güncelleme ve silme veritabanında engellidir.

## Ekranlar

| İşler | İş sayfası |
| --- | --- |
| ![İşler ekranı: süzgeçler, adım, sorumlu, bekleme süresi ve harcama](./docs/img/isler.png) | ![İş sayfası: işin durakları ve ajanın son çalışması](./docs/img/is.png) |

- **Sırada:** onayınızı bekleyen işler, karar fişleriyle.
- **İşler:** projedeki bütün işler; adım, sorumlu, bekleme süresi ve token harcamasıyla.
- **Talep:** talebin ajanla konuşularak olgunlaştırıldığı ekran.
- **Ekip:** onay grupları, kod tabanları, model seçimi ve takım kuralları.

## Hızlı başlangıç

Gerekenler: Docker, Python 3.12 ya da üstü, [`uv`](https://docs.astral.sh/uv/) ve Anthropic uyumlu bir model sağlayıcısının adresi ile anahtarı.

```bash
git clone https://github.com/halilugur/rota.git && cd rota

scripts/dev_up.sh                               # PostgreSQL ve Gitea
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
cp .env.example .env                            # model sağlayıcısı burada ayarlanır
docker build -t rota-runner:dev runner          # ajan işi imajı
.venv/bin/python scripts/dev_setup.py           # kişiler, örnek proje, gruplar

.venv/bin/python -m rota.worker                 # işçi (ayrı bir terminalde)
.venv/bin/uvicorn rota.web.app:app --port 4180  # arayüz: http://localhost:4180
```

Geliştirme modunda (`ROTA_AUTH=dev`) görüntülenen kişi sağ üstteki listeden seçilir. Örnek kişiler: Ayşe ve Selin (ürün), Deniz ve Burak (analist), Zeynep ve Can (mühendis), Mert (tech lead ve proje yöneticisi), Gül (test).

Kurulum betikleri yerel parolaları ve erişim anahtarlarını kendileri üretir ve `.dev/` altında saklar; bu klasör depoya girmez.

## Desteklenen araçlar

Rota'nın çekirdeği hiçbir ürünün adını bilmez. Araçlarla bütün konuşma `rota/adapters/` altındaki bağdaştırıcılardan geçer; sözleşme `rota/adapters/base.py` içindedir. İş kayıtları, belgeler ve kod **birbirinden bağımsız üç sağlayıcıdır** ve her biri ayrı seçilir:

| Ayar | Rol | Değerler |
| --- | --- | --- |
| `ROTA_ISSUE_PROVIDER` | İş kayıtları | `gitea`, `gitlab`, `jira-dc` |
| `ROTA_DOCS_PROVIDER` | Spec belgeleri | `gitea`, `gitlab`, `confluence-dc` |
| `ROTA_CODE_PROVIDER` | Kod tabanı | `gitea`, `gitlab`, `bitbucket-dc` |

Üçü aynı ürün de olabilir, ayrı ürünler de. Kişi her sağlayıcı için kendi kişisel erişim anahtarını Hesap ekranından tanımlar. Bir projenin belge ya da kod sağlayıcısındaki adı farklıysa `proje_esleme` tablosuyla eşlenir.

| Rota'daki kavram | Gitea | GitLab | Atlassian Data Center |
| --- | --- | --- | --- |
| Proje | organizasyon | en üst düzey grup | Jira projesi |
| İş kayıtları | `talepler` deposu | `talepler` projesi | Jira |
| İşin durumu | Rota'nın tek yorumu | yazar başına bir yorum | kaydın gizli özellikleri |
| Spec belgeleri | `talepler/belgeler` | `talepler/belgeler` | Confluence sayfası |
| Kod tabanı | organizasyonun depoları | grubun projeleri | Bitbucket deposu |
| Değişiklik isteği | pull request | merge request | pull request |
| Test durumu | commit durumu | commit durumu | derleme durumu |
| UAT release | release | release | etiket (Bitbucket'ta release yoktur) |

Her sağlayıcıda ekip ve `rota-ajan` kullanıcısı ilgili projede yazma yetkisindedir; kod depolarında ana dal korunur ve değişiklik yalnızca değişiklik isteğiyle birleşir.

Bilinen sınırlar: GitLab'de alt gruplar proje sayılmaz. Jira Data Center açıklamaları Markdown göstermez; Rota'nın yazdığı gövde düz metin görünür. Atlassian Cloud ve GitHub için bağdaştırıcı yoktur.

Yerelde denemek için `scripts/dev_setup_gitlab.py` ve `scripts/dev_setup_atlassian.py jira|bitbucket|confluence` betikleri vardır. Atlassian betiği, Atlassian'ın geliştiriciler için yayımladığı üç saatlik deneme lisanslarını kullanır; üç ürün birlikte yaklaşık 6,5 GB bellek ister.

### Bir kod tabanını Rota'ya hazırlamak

Kod tabanının köküne `.rota/proje.toml` eklenir:

```toml
kurulum = "pip install -q -e . pytest"
test = "python -m pytest -q"

[harita]
ozet = "Kodun nerede durduğu ve nasıl sınandığı, bir iki cümle."
```

Test komutu yoksa ajan o kod tabanında çalışmaz.

## Kimlik (OIDC)

Geliştirmede kişi listeden seçilir (`ROTA_AUTH=dev`); bu mod üretimde açık bırakılmamalıdır. Kurulumda `ROTA_AUTH=oidc` ile OpenID Connect kullanılır: yetkilendirme kodu akışı, PKCE (`S256`), imzası ve kitlesi doğrulanan kimlik belirteci, isteğe bağlı rol şartı ve sağlayıcıdaki oturumu da kapatan çıkış.

Sağlayıcıda yapılacaklar (Keycloak adlarıyla):

1. `rota` adında bir OpenID Connect istemcisi: standart akış açık, istemci kimlik doğrulaması açık (gizli istemci), PKCE yöntemi `S256`.
2. Geçerli dönüş adresi `https://<rota adresi>/giris/don`, çıkış sonrası dönüş adresi `https://<rota adresi>/cikildi`.
3. İsteğe bağlı: `rota-kullanici` gibi bir rol ya da grup. `ROTA_OIDC_ROLE` doluysa yalnızca ona sahip kişiler girer.

Kişi kimliği `preferred_username` alanından okunur ve iş aracındaki kullanıcı adıyla aynı olmalıdır. İlk girişte kişi kaydedilir ve araç erişim anahtarlarını tanımlaması istenir. Onay grupları Ekip ekranından yönetilir, sağlayıcıdan eşlenmez.

`deploy/keycloak/themes/rota` Rota görünümünde bir Keycloak giriş temasıdır (giriş, hata ve çıkış onayı sayfaları, Türkçe metinler). Kurumun Keycloak'ında `themes/` altına kopyalanır ve realm ayarlarında giriş teması olarak seçilir.

Yerelde denemek için:

```bash
ROTA_KEYCLOAK_ADMIN=<parola> docker-compose --profile kimlik up -d keycloak
```

Realm, istemci ve deneme kullanıcıları `deploy/keycloak/rota-realm.json` dosyasından yüklenir. Bu dosyadaki istemci gizlisi (`rota-yerel-gelistirme-gizlisi`) ve kullanıcı parolaları **yalnızca yerel geliştirme içindir**; gerçek bir kurulumda kullanılmamalıdır.

## Model sağlayıcısı

Rota, Anthropic'in mesaj biçimini konuşan her sağlayıcıyla çalışır. Ayar üç alandır: adres, model adı, anahtar.

```
ROTA_MODEL_NAME=<model adı>
ROTA_MODEL_BASE_URL=https://<sağlayıcı adresi>
ROTA_MODEL_TOKEN=<anahtar>
```

Adres ve anahtar bir Claude Code ayar dosyasından da okunabilir (`ROTA_PROVIDER_SETTINGS=/yol/settings.json`); böylece anahtar proje dosyalarına yazılmaz. Modeller sağlayıcıdan canlı listelenir; proje yöneticisi rol başına varsayılanı Ekip ekranında belirler.

Ekranlardaki dolar tutarı, sağlayıcının liste fiyatıyla hesaplanmış bir tahmindir, fatura değildir. Fiyatlar `ROTA_MODEL_PRICES` ile değiştirilebilir.

## Ayarlar

Ayarlar ortam değişkenleriyle ya da kökteki `.env` dosyasıyla verilir. Tam liste `.env.example` içindedir.

| Değişken | Görevi |
| --- | --- |
| `ROTA_DB` | PostgreSQL bağlantı adresi |
| `ROTA_ISSUE_PROVIDER`, `ROTA_DOCS_PROVIDER`, `ROTA_CODE_PROVIDER` | İş, belge ve kod sağlayıcıları |
| `ROTA_GITEA_URL`, `ROTA_GITLAB_URL`, `ROTA_JIRA_URL`, `ROTA_CONFLUENCE_URL`, `ROTA_BITBUCKET_URL` | Araçların adresleri |
| `ROTA_*_INTERNAL_URL` | Ajan konteynerinin araca eriştiği adres farklıysa |
| `ROTA_MODEL_NAME`, `ROTA_MODEL_BASE_URL`, `ROTA_MODEL_TOKEN` | Model sağlayıcısı |
| `ROTA_PROVIDER_SETTINGS` | Adres ve anahtarın okunacağı Claude Code ayar dosyası |
| `ROTA_MODEL_PRICES` | Model fiyatları: `{"model": [girdi, çıktı]}`, 1 milyon token başına dolar |
| `ROTA_AUTH` | `dev` ya da `oidc` |
| `ROTA_OIDC_ISSUER`, `ROTA_OIDC_CLIENT_ID`, `ROTA_OIDC_CLIENT_SECRET` | OIDC sağlayıcısı ve istemcisi |
| `ROTA_OIDC_ROLE`, `ROTA_OIDC_USER_CLAIM`, `ROTA_OIDC_NAME` | Rol şartı, kişi alanı, giriş düğmesindeki ad |
| `ROTA_PUBLIC_URL` | Rota'nın dışarıdan görünen adresi |
| `ROTA_SECRET` | Oturum çerezini imzalayan anahtar; `oidc` modunda en az 32 karakter |
| `ROTA_RUNNER_IMAGE`, `ROTA_RUNNER_NETWORK` | Ajan işi imajı ve Docker ağı |
| `ROTA_MAX_TURNS` | Ajanın bir işte atabileceği en çok tur |
| `ROTA_NOTIFY_WEBHOOK` | Sıra bir gruba geçtiğinde bildirim gönderilecek adres |

## Yapı

| Dosya | Görevi |
| --- | --- |
| `rota/flow.py` | Adımlar, geçişler, yetki kuralları ve karar fişleri |
| `rota/talks.py` | Talep konuşması ve kaydetme |
| `rota/isler.py` | Kuyruktaki işler: spec yazma, ajan çalıştırma, bakım |
| `rota/queue.py` | PostgreSQL üzerinde iş kuyruğu ve zamanlayıcı |
| `rota/worker.py` | İşçi: kuyruktan iş alır ve yürütür |
| `rota/launcher.py` | Ajan işini konteyner olarak başlatır |
| `rota/llm.py` | Model çağrıları ve harcama kaydı |
| `rota/auth.py` | Giriş: geliştirme modu ve OpenID Connect |
| `rota/kurallar.py` | Takım kuralları |
| `rota/adapters/` | Bağdaştırıcılar: Gitea, GitLab, Jira, Confluence, Bitbucket |
| `rota/web/` | Arayüz (FastAPI ve Jinja): Sırada, İşler, Talep, Ekip, Hesap |
| `rota/migrations/` | Veritabanı göçleri |
| `runner/` | Ajan işi konteyneri (Claude Agent SDK) |
| `deploy/` | OpenShift kurulum taslakları ve Keycloak teması |
| `scripts/` | Yerel kurulum ve uçtan uca deneme betikleri |

**PostgreSQL'de duranlar:** iş kuyruğu, talep konuşmaları, gruplar ve üyelikler, kod tabanı işaretleri, takım kuralları, token harcaması ve denetim kaydı. İşin durumu burada durmaz.

**Ajan işi sözleşmesi.** Yürütücü, konteynerin içinde hangi modelin çalıştığını bilmez:

- Girdi: `ROTA_TASK` ortam değişkeninde JSON (rol, kayıt, başlık, spec, not, kurallar, kod tabanı adresi, dal).
- Çıktı: dala itilmiş commit'ler, ilerleme için stdout'ta `ROTA_STEP {json}` satırları ve sonda tek satır `ROTA_RESULT {json}`.

## Testler

```bash
.venv/bin/python -m pytest -q
```

Testler gerçek bir PostgreSQL'e karşı çalışır (`scripts/dev_up.sh`) ve kendi veritabanını (`rota_test`) kullanır; geliştirme verisine dokunmaz. İş aracı yerine bellekte duran bir sahte kullanılır. Bağdaştırıcıların gerçek ürünlere karşı sınamaları (`tests/test_gitea.py`, `test_gitlab.py`, `test_jira_dc.py`, `test_confluence_dc.py`, `test_bitbucket_dc.py`) ürün çalışmıyorsa atlanır.

Gerçek model ve gerçek araçla uçtan uca deneme: `.venv/bin/python scripts/uctan_uca.py`.

## Durum

Rota erken aşamada bir çalışmadır; yerelde gerçek model ve gerçek araçlarla uçtan uca denenmiştir, bir kurumda canlıya alınmamıştır. Neyin çalıştığı, neyin denenmediği ve neyin yazılmadığı [`DURUM.md`](./DURUM.md) dosyasında açıkça yazılıdır. Öne çıkan eksikler:

- Atlassian Cloud ve GitHub bağdaştırıcıları yok.
- OpenShift'te ajan Job'ı başlatma yazılmadı; başlatıcı şu an `docker run` kullanır.
- Araç erişim anahtarları veritabanında şifrelenmeden saklanır.
- Token limiti uygulanmaz; harcama yalnızca kaydedilir.

## Lisans

[Apache-2.0](./LICENSE)
