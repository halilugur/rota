"""Rota'yı GitLab ile denemek için yerel bir GitLab kurar: kişiler, örnek grup ve projeler; Rota'da gruplar.

Kullanım (ayrı bir veritabanıyla, Gitea kurulumuna dokunmadan):
    ROTA_ISSUE_PROVIDER=gitlab ROTA_DOCS_PROVIDER=gitlab ROTA_CODE_PROVIDER=gitlab ROTA_DB=postgresql://rota:rota-dev@localhost:55432/rota_gitlab .venv/bin/python scripts/dev_setup_gitlab.py

Tekrar çalıştırılabilir. Parolalar ve anahtarlar .dev/gitlab.json içinde durur, depoya girmez.
GitLab ağır bir üründür: ilk açılışı birkaç dakika sürer ve yaklaşık 3 GB bellek ister.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import config, db  # noqa: E402
from dev_setup import GRUPLAR, KISILER, PROJE, TOHUM  # noqa: E402

KONTEYNER = "rota-gitlab-1"
IMAJ = "gitlab/gitlab-ce:17.11.7-ce.0"
PORT = config.GITLAB_URL.rsplit(":", 1)[-1]
SON = (date.today() + timedelta(days=300)).isoformat()


def sh(*komut: str) -> subprocess.CompletedProcess:
    return subprocess.run(komut, capture_output=True, text=True)


def konteyner(kasa: dict) -> None:
    if sh("docker", "inspect", KONTEYNER).returncode == 0:
        sh("docker", "start", KONTEYNER)
        return
    ayar = "; ".join([
        f"external_url '{config.GITLAB_URL}'", "puma['worker_processes'] = 0", "sidekiq['concurrency'] = 5", "prometheus_monitoring['enable'] = false",
        "gitlab_rails['env'] = { 'MALLOC_CONF' => 'dirty_decay_ms:1000,muzzy_decay_ms:1000' }", f"gitlab_rails['initial_root_password'] = '{kasa['parola']['root']}'",
    ])
    r = sh("docker", "run", "-d", "--name", KONTEYNER, "--network", config.RUNNER_NETWORK, "--network-alias", "gitlab", "-p", f"{PORT}:{PORT}", "--shm-size", "256m",
           "-e", f"GITLAB_OMNIBUS_CONFIG={ayar}", "-v", "rota_gitlab_config:/etc/gitlab", "-v", "rota_gitlab_data:/var/opt/gitlab", IMAJ)
    if r.returncode:
        raise SystemExit(r.stderr.strip())


def bekle() -> None:
    print("GitLab bekleniyor (ilk açılış birkaç dakika sürer)…", flush=True)
    for _ in range(240):
        try:
            if httpx.get(config.GITLAB_URL + "/api/v4/projects", timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(5)
    raise SystemExit("GitLab yanıt vermiyor")


def main() -> None:
    if set(config.PROVIDERS.values()) != {"gitlab"}:
        raise SystemExit("Bu betik üç sağlayıcı da gitlab iken çalıştırılır (ROTA_ISSUE_PROVIDER, ROTA_DOCS_PROVIDER, ROTA_CODE_PROVIDER).")
    config.DEV_DIR.mkdir(exist_ok=True)
    kasa_yolu = config.DEV_DIR / "gitlab.json"
    kasa = json.loads(kasa_yolu.read_text()) if kasa_yolu.exists() else {"parola": {"root": secrets.token_urlsafe(18)}, "anahtar": {}}
    kasa_yolu.write_text(json.dumps(kasa, indent=1))
    kasa_yolu.chmod(0o600)
    konteyner(kasa)
    bekle()

    ad = config.DB_URL.rsplit("/", 1)[1]
    with psycopg.connect(config.DB_URL.rsplit("/", 1)[0] + "/postgres", autocommit=True) as b:
        if not b.execute("select 1 from pg_database where datname = %s", (ad,)).fetchone():
            b.execute(f'create database "{ad}"')
    db.goc()

    if "root" not in kasa["anahtar"]:
        deger = "glpat-" + secrets.token_urlsafe(20)
        r = sh("docker", "exec", KONTEYNER, "gitlab-rails", "runner",
               f"t = User.find_by_username('root').personal_access_tokens.create(scopes: ['api', 'sudo'], name: 'rota-kurulum', expires_at: 300.days.from_now); t.set_token('{deger}'); t.save!")
        if r.returncode:
            raise SystemExit("yönetici anahtarı oluşturulamadı: " + r.stderr[-300:])
        kasa["anahtar"]["root"] = deger
        kasa_yolu.write_text(json.dumps(kasa, indent=1))
    api = httpx.Client(base_url=config.GITLAB_URL + "/api/v4", headers={"PRIVATE-TOKEN": kasa["anahtar"]["root"]}, timeout=60)

    def cagir(yontem: str, yol: str, **kw):
        r = api.request(yontem, yol, **kw)
        if r.status_code >= 400 and r.status_code not in (404, 409) and "already" not in r.text and "has already been taken" not in r.text:
            raise SystemExit(f"{yontem} {yol} -> {r.status_code} {r.text[:300]}")
        return r

    kimlik: dict[str, int] = {}
    for kisi, tam_ad in KISILER:
        var = cagir("GET", "/users", params={"username": kisi}).json()
        if not var:
            kasa["parola"][kisi] = secrets.token_urlsafe(18)
            var = [cagir("POST", "/users", json={"username": kisi, "name": tam_ad, "email": f"{kisi}@example.com", "password": kasa["parola"][kisi], "skip_confirmation": True}).json()]
        kimlik[kisi] = var[0]["id"]
        if kisi not in kasa["anahtar"]:
            kasa["anahtar"][kisi] = cagir("POST", f"/users/{kimlik[kisi]}/personal_access_tokens", json={"name": "rota", "scopes": ["api", "write_repository"], "expires_at": SON}).json()["token"]
        kasa_yolu.write_text(json.dumps(kasa, indent=1))
        db.calistir("insert into kisi (id, ad, eposta) values (%s, %s, %s) on conflict (id) do update set ad = excluded.ad", kisi, tam_ad, f"{kisi}@example.com")
        for rol in ("issue", "docs", "code"):  # geliştirmede üç sağlayıcı da aynı üründür; anahtar yine rol başına tutulur
            db.calistir("insert into kisi_anahtar (kisi, arac, anahtar) values (%s, %s, %s) on conflict (kisi, arac) do update set anahtar = excluded.anahtar", kisi, rol, kasa["anahtar"][kisi])

    grup = cagir("GET", f"/groups/{PROJE}").json() if api.get(f"/groups/{PROJE}").status_code == 200 else cagir("POST", "/groups", json={"name": "Sipariş", "path": PROJE, "visibility": "public"}).json()
    for kisi in kimlik:
        cagir("POST", f"/groups/{grup['id']}/members", json={"user_id": kimlik[kisi], "access_level": 30})  # geliştirici

    for depo, aciklama in ((config.TRACKER_REPO, "Sipariş projesinin talepleri ve spec sayfaları"), ("siparis-api", "Sipariş oluşturma servisi (Python)"), ("siparis-eski", "Eski sipariş servisi, yalnızca okunur")):
        p = "/projects/" + quote(f"{PROJE}/{depo}", safe="")
        if api.get(p).status_code != 200:
            cagir("POST", "/projects", json={"name": depo, "path": depo, "namespace_id": grup["id"], "description": aciklama, "initialize_with_readme": True, "default_branch": "main", "visibility": "public"})
        if depo != config.TRACKER_REPO:
            eylemler = [{"action": "update" if api.get(f"{p}/repository/files/{quote(yol, safe='')}", params={"ref": "main"}).status_code == 200 else "create", "file_path": yol, "content": icerik}
                        for yol, icerik in TOHUM.items()]
            if any(e["action"] == "create" for e in eylemler):
                cagir("POST", f"{p}/repository/commits", json={"branch": "main", "commit_message": "örnek kod tabanı", "actions": eylemler})
        # Kod tabanlarında ana dala doğrudan yazılamaz, yalnızca değişiklik isteği birleştirilir. İş projesinde belgeleri ekip ve ajan yazar.
        cagir("DELETE", f"{p}/protected_branches/main")
        cagir("POST", f"{p}/protected_branches", json={"name": "main", "push_access_level": 30 if depo == config.TRACKER_REPO else 0, "merge_access_level": 30})

    for adim, (grup_adi, uyeler) in GRUPLAR.items():
        db.calistir("insert into grup (proje, adim, ad) values (%s, %s, %s) on conflict (proje, adim) do update set ad = excluded.ad", PROJE, adim, grup_adi)
        for u in uyeler:
            db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, %s, %s) on conflict do nothing", PROJE, adim, u)
    db.calistir("insert into proje_ayar (proje, yonetici) values (%s, 'mert') on conflict (proje) do nothing", PROJE)
    db.calistir("insert into kod_tabani (proje, ad, eski) values (%s, 'siparis-eski', true) on conflict (proje, ad) do nothing", PROJE)
    print("GitLab kurulumu tamam:", len(KISILER), "kişi,", PROJE, "grubu, 3 proje")


if __name__ == "__main__":
    main()
