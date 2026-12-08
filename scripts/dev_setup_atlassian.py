"""Rota'yı Jira, Confluence ve Bitbucket Data Center ile denemek için ürünleri yerelde kurar.

Kullanım:  .venv/bin/python scripts/dev_setup_atlassian.py jira|bitbucket|confluence

Ürünler Atlassian'ın resmî Docker imajlarıyla ve geliştiriciler için yayımladığı 3 saatlik deneme lisanslarıyla çalışır
(https://developer.atlassian.com/platform/marketplace/timebomb-licenses-for-testing-server-apps/). Lisans dosyaları
.dev/atlassian/<ürün>.lisans içinde beklenir; süre dolunca ürün yeniden lisanslanmalıdır. Yalnızca geliştirme içindir.
Parolalar ve anahtarlar .dev/atlassian/kasa.json içinde durur, depoya girmez.
"""
from __future__ import annotations

import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import config  # noqa: E402
from dev_setup import KISILER  # noqa: E402

KLASOR = config.DEV_DIR / "atlassian"
KASA = KLASOR / "kasa.json"
PROJE_ANAHTARI, PROJE_ADI = "SIPARIS", "Sipariş"
PG = "rota-postgres-1"


def sh(*komut: str) -> subprocess.CompletedProcess:
    return subprocess.run(komut, capture_output=True, text=True)


def kasa_oku() -> dict:
    KLASOR.mkdir(parents=True, exist_ok=True)
    k = json.loads(KASA.read_text()) if KASA.exists() else {}
    k.setdefault("yonetici", {"ad": "rota-yonetici", "parola": secrets.token_urlsafe(18)})
    k.setdefault("parola", {})
    for kisi, _ in KISILER:
        k["parola"].setdefault(kisi, secrets.token_urlsafe(18))
    for urun in ("jira", "confluence", "bitbucket"):
        k.setdefault(urun, {})
    kasa_yaz(k)
    return k


def kasa_yaz(k: dict) -> None:
    KASA.write_text(json.dumps(k, indent=1))
    KASA.chmod(0o600)


def lisans(urun: str) -> str:
    yol = KLASOR / f"{urun}.lisans"
    if not yol.exists():
        raise SystemExit(f"{yol} bulunamadı. Atlassian'ın geliştirici sayfasındaki 3 saatlik {urun} Data Center lisansını bu dosyaya kaydediniz.")
    return yol.read_text().strip()


def veritabani(ad: str) -> None:
    var = sh("docker", "exec", PG, "psql", "-U", "rota", "-d", "postgres", "-Atc", f"select 1 from pg_database where datname = '{ad}'").stdout.strip()
    if var != "1":
        r = sh("docker", "exec", PG, "psql", "-U", "rota", "-d", "postgres", "-c", f"create database {ad} with encoding 'UTF8' lc_collate 'C' lc_ctype 'C' template template0")
        if r.returncode:
            raise SystemExit(r.stderr)


def konteyner(ad: str, imaj: str, port_ic: int, port_dis: int, ortam: dict[str, str], birim: str, veri_yolu: str, takma: str) -> None:
    if sh("docker", "inspect", ad).returncode == 0:
        sh("docker", "start", ad)
        return
    komut = ["docker", "run", "-d", "--name", ad, "--network", config.RUNNER_NETWORK, "--network-alias", takma, "-p", f"{port_dis}:{port_ic}", "-v", f"{birim}:{veri_yolu}"]
    for a, d in ortam.items():
        komut += ["-e", f"{a}={d}"]
    r = sh(*komut, imaj)
    if r.returncode:
        raise SystemExit(r.stderr.strip())


def bekle(adres: str, tamam, ne: str, sure: int = 900) -> None:
    print(f"{ne} bekleniyor…", flush=True)
    bas = time.time()
    while time.time() - bas < sure:
        try:
            if tamam(httpx.get(adres, timeout=10, follow_redirects=True)):
                return
        except httpx.HTTPError:
            pass
        time.sleep(5)
    raise SystemExit(f"{ne} {sure} saniyede hazır olmadı")


# -- Jira --------------------------------------------------------------------
def jira(k: dict) -> None:
    taban = config.JIRA_URL
    port = int(taban.rsplit(":", 1)[1])
    veritabani("jira")
    konteyner("rota-jira-1", "atlassian/jira-software:10.3", 8080, port, {
        "ATL_JDBC_URL": "jdbc:postgresql://postgres:5432/jira", "ATL_JDBC_USER": "rota", "ATL_JDBC_PASSWORD": "rota-dev", "ATL_DB_DRIVER": "org.postgresql.Driver", "ATL_DB_TYPE": "postgres72",
        "ATL_PROXY_NAME": "localhost", "ATL_PROXY_PORT": str(port), "ATL_TOMCAT_SCHEME": "http", "JVM_MINIMUM_MEMORY": "512m", "JVM_MAXIMUM_MEMORY": "1024m",
    }, "rota_jira_data", "/var/atlassian/application-data/jira", "jira")
    bekle(taban + "/status", lambda r: r.status_code == 200 and r.json().get("state") in ("FIRST_RUN", "RUNNING"), "Jira")
    y = k["yonetici"]
    if httpx.get(taban + "/status", timeout=10).json().get("state") == "FIRST_RUN":
        # Jira "ilk çalıştırma" durumunu veritabanı hazırlanırken de bildirir; sihirbazın ilk formu gelene kadar beklenir.
        bekle(taban + "/", lambda r: "SetupApplicationProperties" in str(r.url) and 'name="atl_token"' in r.text, "Jira kurulum sihirbazı")
        with httpx.Client(base_url=taban, timeout=900, follow_redirects=True) as c:
            r = c.get("/")
            for yol, veri in (
                ("/secure/SetupApplicationProperties.jspa", {"title": "Rota deneme", "mode": "private", "baseURL": taban, "nextStep": "true"}),
                ("/secure/SetupLicense.jspa", {"setupLicenseKey": lisans("jira")}),
                ("/secure/SetupAdminAccount.jspa", {"fullname": "Rota Yöneticisi", "email": "yonetici@example.com", "username": y["ad"], "password": y["parola"], "confirm": y["parola"]}),
                ("/secure/SetupMailNotifications.jspa", {"noemail": "true"}),
            ):
                m = re.search(r'name="atl_token"\s+value="([^"]+)"', r.text)
                r = c.post(yol, data={**veri, "atl_token": m.group(1) if m else c.cookies.get("atlassian.xsrf.token", "")})
                print("  ", yol, r.status_code, flush=True)
        bekle(taban + "/status", lambda r: r.status_code == 200 and r.json().get("state") == "RUNNING", "Jira'nın açılması")
    api = httpx.Client(base_url=taban + "/rest", auth=(y["ad"], y["parola"]), timeout=120, headers={"X-Atlassian-Token": "no-check"})
    r = api.get("/api/2/myself")
    if r.status_code != 200:
        raise SystemExit(f"Jira yönetici girişi başarısız: {r.status_code} {r.text[:200]}")
    for kisi, ad in KISILER:
        if api.get("/api/2/user", params={"username": kisi}).status_code != 200:
            r = api.post("/api/2/user", json={"name": kisi, "password": k["parola"][kisi], "emailAddress": f"{kisi}@example.com", "displayName": ad})
            if r.status_code >= 400:
                raise SystemExit(f"Jira kullanıcısı {kisi}: {r.status_code} {r.text[:300]}")
    if api.get(f"/api/2/project/{PROJE_ANAHTARI}").status_code != 200:
        for tur, sablon in (("software", "com.pyxis.greenhopper.jira:gh-kanban-template"), ("software", "com.pyxis.greenhopper.jira:basic-software-development-template"),
                            ("business", "com.atlassian.jira-core-project-templates:jira-core-task-management")):
            r = api.post("/api/2/project", json={"key": PROJE_ANAHTARI, "name": PROJE_ADI, "projectTypeKey": tur, "projectTemplateKey": sablon, "lead": y["ad"]})
            if r.status_code < 400:
                print("   proje şablonu:", sablon, flush=True)
                break
        else:
            raise SystemExit(f"Jira projesi: {r.status_code} {r.text[:400]}")
    for kisi, _ in KISILER:
        if kisi not in k["jira"]:
            r = httpx.post(taban + "/rest/pat/latest/tokens", auth=(kisi, k["parola"][kisi]), json={"name": "rota", "expirationDuration": 90}, timeout=60)
            if r.status_code >= 400:
                raise SystemExit(f"Jira erişim anahtarı {kisi}: {r.status_code} {r.text[:300]}")
            k["jira"][kisi] = r.json()["rawToken"]
            kasa_yaz(k)
    print("Jira hazır:", taban, "| proje", PROJE_ANAHTARI, "|", len(k["jira"]), "erişim anahtarı")


# -- Bitbucket ---------------------------------------------------------------
def bitbucket(k: dict) -> None:
    import tempfile
    from dev_setup import TOHUM
    taban = config.BITBUCKET_URL
    port = int(taban.rsplit(":", 1)[1])
    y = k["yonetici"]
    veritabani("bitbucket")
    konteyner("rota-bitbucket-1", "atlassian/bitbucket:9.4", 7990, port, {
        "JDBC_DRIVER": "org.postgresql.Driver", "JDBC_URL": "jdbc:postgresql://postgres:5432/bitbucket", "JDBC_USER": "rota", "JDBC_PASSWORD": "rota-dev",
        "SETUP_DISPLAYNAME": "Rota deneme", "SETUP_BASEURL": taban, "SETUP_LICENSE": "".join(lisans("bitbucket").split()),
        "SETUP_SYSADMIN_USERNAME": y["ad"], "SETUP_SYSADMIN_PASSWORD": y["parola"], "SETUP_SYSADMIN_DISPLAYNAME": "Rota Yöneticisi", "SETUP_SYSADMIN_EMAILADDRESS": "yonetici@example.com",
        "SEARCH_ENABLED": "false", "JVM_MINIMUM_MEMORY": "512m", "JVM_MAXIMUM_MEMORY": "1024m",
    }, "rota_bitbucket_data", "/var/atlassian/application-data/bitbucket", "bitbucket")
    bekle(taban + "/status", lambda r: r.status_code == 200 and r.json().get("state") == "RUNNING", "Bitbucket")
    api = httpx.Client(base_url=taban + "/rest", auth=(y["ad"], y["parola"]), timeout=120, headers={"X-Atlassian-Token": "no-check"})

    def cagir(yontem: str, yol: str, **kw):
        r = api.request(yontem, yol, **kw)
        if r.status_code >= 400 and r.status_code != 409:
            raise SystemExit(f"Bitbucket {yontem} {yol}: {r.status_code} {r.text[:300]}")
        return r

    if api.get("/api/1.0/application-properties").status_code != 200:
        raise SystemExit("Bitbucket yönetici girişi başarısız; kurulum tamamlanmamış olabilir.")
    for kisi, ad in KISILER:
        if not api.get("/api/1.0/admin/users", params={"filter": kisi}).json().get("values"):
            cagir("POST", "/api/1.0/admin/users", params={"name": kisi, "password": k["parola"][kisi], "displayName": ad, "emailAddress": f"{kisi}@example.com", "addToDefaultGroup": "true", "notify": "false"})
    if api.get(f"/api/1.0/projects/{PROJE_ANAHTARI}").status_code != 200:
        cagir("POST", "/api/1.0/projects", json={"key": PROJE_ANAHTARI, "name": PROJE_ADI})
    for kisi, _ in KISILER:
        cagir("PUT", f"/api/1.0/projects/{PROJE_ANAHTARI}/permissions/users", params={"name": kisi, "permission": "PROJECT_WRITE"})
    for depo, aciklama in (("siparis-api", "Sipariş oluşturma servisi (Python)"), ("siparis-eski", "Eski sipariş servisi, yalnızca okunur")):
        if api.get(f"/api/1.0/projects/{PROJE_ANAHTARI}/repos/{depo}").status_code != 200:
            cagir("POST", f"/api/1.0/projects/{PROJE_ANAHTARI}/repos", json={"name": depo, "scmId": "git", "defaultBranch": "main", "description": aciklama})
        if not api.get(f"/api/1.0/projects/{PROJE_ANAHTARI}/repos/{depo}/branches").json().get("values"):
            with tempfile.TemporaryDirectory() as d:  # boş depoya ilk commit git ile gönderilir
                for yol, icerik in TOHUM.items():
                    hedef = Path(d) / yol
                    hedef.parent.mkdir(parents=True, exist_ok=True)
                    hedef.write_text(icerik)
                sema, _, kalan = taban.partition("://")
                uzak = f"{sema}://{y['ad']}:{y['parola']}@{kalan}/scm/{PROJE_ANAHTARI.lower()}/{depo}.git"
                for komut in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=Rota Yöneticisi", "-c", "user.email=yonetici@example.com", "commit", "-q", "-m", "örnek kod tabanı"], ["push", "-q", uzak, "main"]):
                    r = sh("git", "-C", d, *komut)
                    if r.returncode:
                        raise SystemExit("git " + komut[0] + ": " + r.stderr[-300:].replace(y["parola"], "***"))
        # Ana dala doğrudan yazılamaz; yalnızca değişiklik isteği birleştirilir.
        var = api.get(f"/branch-permissions/2.0/projects/{PROJE_ANAHTARI}/repos/{depo}/restrictions").json().get("values") or []
        if not any(x.get("type") == "pull-request-only" for x in var):
            cagir("POST", f"/branch-permissions/2.0/projects/{PROJE_ANAHTARI}/repos/{depo}/restrictions",
                  json={"type": "pull-request-only", "matcher": {"id": "refs/heads/main", "displayId": "main", "type": {"id": "BRANCH", "name": "Branch"}, "active": True}})
    for kisi, _ in KISILER:
        if kisi not in k["bitbucket"]:
            r = httpx.put(f"{taban}/rest/access-tokens/1.0/users/{kisi}", auth=(kisi, k["parola"][kisi]), json={"name": "rota", "permissions": ["REPO_WRITE", "PROJECT_WRITE"]}, timeout=60)
            if r.status_code >= 400:
                raise SystemExit(f"Bitbucket erişim anahtarı {kisi}: {r.status_code} {r.text[:300]}")
            k["bitbucket"][kisi] = r.json()["token"]
            kasa_yaz(k)
    print("Bitbucket hazır:", taban, "| proje", PROJE_ANAHTARI, "| 2 depo |", len(k["bitbucket"]), "erişim anahtarı")


# -- Confluence --------------------------------------------------------------
def confluence(k: dict) -> None:
    taban = config.CONFLUENCE_URL
    port = int(taban.rsplit(":", 1)[1])
    y = k["yonetici"]
    veritabani("confluence")
    konteyner("rota-confluence-1", "atlassian/confluence:9.2", 8090, port, {
        "ATL_JDBC_URL": "jdbc:postgresql://postgres:5432/confluence", "ATL_JDBC_USER": "rota", "ATL_JDBC_PASSWORD": "rota-dev", "ATL_DB_TYPE": "postgresql",
        "ATL_LICENSE_KEY": "".join(lisans("confluence").split()), "ATL_PROXY_NAME": "localhost", "ATL_PROXY_PORT": str(port), "ATL_TOMCAT_SCHEME": "http",
        "JVM_MINIMUM_MEMORY": "512m", "JVM_MAXIMUM_MEMORY": "1024m",
    }, "rota_confluence_data", "/var/atlassian/application-data/confluence", "confluence")
    bekle(taban + "/status", lambda r: r.status_code == 200 and r.json().get("state") in ("FIRST_RUN", "RUNNING"), "Confluence")
    if httpx.get(taban + "/status", timeout=10).json().get("state") != "RUNNING":
        # Veritabanı ve lisans ortam değişkenlerinden gelir; kalan dört adım tarayıcıdan tamamlanır.
        raise SystemExit(f"Confluence kurulum sihirbazı bekliyor. {taban} adresinde sırasıyla: Non-clustered, Empty Site, "
                         f"Manage users and groups within Confluence, yönetici hesabı ({y['ad']}; parolası {KASA} içinde). Ardından bu betik yeniden çalıştırılır.")
    api = httpx.Client(base_url=taban + "/rest", auth=(y["ad"], y["parola"]), timeout=120, headers={"X-Atlassian-Token": "no-check"})
    if api.get("/api/user/current").json().get("username") != y["ad"]:
        raise SystemExit("Confluence yönetici girişi başarısız.")
    for kisi, ad in KISILER:
        if api.get("/api/user", params={"username": kisi}).status_code != 200:
            r = api.post("/api/admin/user", json={"userName": kisi, "fullName": ad, "email": f"{kisi}@example.com", "password": k["parola"][kisi], "notifyViaEmail": False})
            if r.status_code >= 400:
                raise SystemExit(f"Confluence kullanıcısı {kisi}: {r.status_code} {r.text[:300]}")
    if api.get(f"/api/space/{PROJE_ANAHTARI}").status_code != 200:
        r = api.post("/api/space", json={"key": PROJE_ANAHTARI, "name": PROJE_ADI})
        if r.status_code >= 400:
            raise SystemExit(f"Confluence alanı: {r.status_code} {r.text[:300]}")
    for kisi, _ in KISILER:
        if kisi not in k["confluence"]:
            r = httpx.post(taban + "/rest/pat/latest/tokens", auth=(kisi, k["parola"][kisi]), json={"name": "rota", "expirationDuration": 90}, timeout=60)
            if r.status_code >= 400:
                raise SystemExit(f"Confluence erişim anahtarı {kisi}: {r.status_code} {r.text[:300]}")
            k["confluence"][kisi] = r.json()["rawToken"]
            kasa_yaz(k)
    print("Confluence hazır:", taban, "| alan", PROJE_ANAHTARI, "|", len(k["confluence"]), "erişim anahtarı")


if __name__ == "__main__":
    hedef = sys.argv[1] if len(sys.argv) > 1 else ""
    islevler = {"jira": jira, "bitbucket": bitbucket, "confluence": confluence}
    if hedef not in islevler:
        raise SystemExit("Kullanım: dev_setup_atlassian.py " + "|".join(islevler))
    islevler[hedef](kasa_oku())
