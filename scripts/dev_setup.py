"""Geliştirme ortamını kurar: Gitea'da kişiler, örnek proje ve kod tabanları; Rota'da gruplar.

Tekrar çalıştırılabilir. Parolalar ve anahtarlar .dev/ altında durur, depoya girmez.
"""
from __future__ import annotations

import base64
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import config, db  # noqa: E402

KONTEYNER = "rota-gitea-1"
YONETICI = "rota-yonetici"
PROJE = "siparis"
KISILER = [
    ("ayse", "Ayşe Demir"), ("selin", "Selin Ak"), ("deniz", "Deniz Aydın"), ("burak", "Burak Öz"),
    ("zeynep", "Zeynep Kaya"), ("can", "Can Er"), ("mert", "Mert Yılmaz"), ("gul", "Gül Ateş"),
    (config.AGENT_USER, "Rota ajanı"),
]
GRUPLAR = {
    "talep": ("Ürün grubu", ["ayse", "selin"]),
    "spec_onayi": ("Analist grubu", ["deniz", "burak"]),
    "kod_onayi": ("Mühendis grubu", ["zeynep", "can"]),
    "release": ("Tech lead grubu", ["mert"]),
    "uat": ("Test grubu", ["gul", "deniz"]),
}

TOHUM = {
    "README.md": "# siparis-api\n\nSipariş oluşturma servisi. Örnek kod tabanı.\n",
    ".rota/proje.toml": 'kurulum = "pip install -q -e . pytest"\ntest = "python -m pytest -q"\n\n[harita]\nozet = "Sipariş modeli siparis/model.py içinde, iş kuralları siparis/servis.py içinde. Testler tests/ altında, pytest ile."\n',
    "pyproject.toml": '[project]\nname = "siparis"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n\n[tool.setuptools.packages.find]\ninclude = ["siparis*"]\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
    "siparis/__init__.py": "from .model import Kalem, Siparis\nfrom .servis import SiparisHatasi, SiparisServisi\n\n__all__ = [\"Kalem\", \"Siparis\", \"SiparisHatasi\", \"SiparisServisi\"]\n",
    "siparis/model.py": 'from __future__ import annotations\n\nfrom dataclasses import dataclass, field\n\n\n@dataclass(frozen=True)\nclass Kalem:\n    urun: str\n    adet: int\n    birim_fiyat: float\n\n    def tutar(self) -> float:\n        return self.adet * self.birim_fiyat\n\n\n@dataclass\nclass Siparis:\n    numara: int\n    musteri: str\n    kalemler: list[Kalem] = field(default_factory=list)\n\n    def toplam(self) -> float:\n        return sum(k.tutar() for k in self.kalemler)\n',
    "siparis/servis.py": 'from __future__ import annotations\n\nfrom .model import Kalem, Siparis\n\n\nclass SiparisHatasi(ValueError):\n    pass\n\n\nclass SiparisServisi:\n    """Siparişleri bellekte tutar."""\n\n    def __init__(self) -> None:\n        self._siparisler: dict[int, Siparis] = {}\n        self._sonraki = 1\n\n    def olustur(self, musteri: str, kalemler: list[Kalem]) -> Siparis:\n        if not musteri.strip():\n            raise SiparisHatasi("müşteri adı boş olamaz")\n        if not kalemler:\n            raise SiparisHatasi("sipariş en az bir kalem içermeli")\n        for k in kalemler:\n            if k.adet <= 0:\n                raise SiparisHatasi("adet sıfırdan büyük olmalı")\n        siparis = Siparis(numara=self._sonraki, musteri=musteri.strip(), kalemler=list(kalemler))\n        self._siparisler[siparis.numara] = siparis\n        self._sonraki += 1\n        return siparis\n\n    def getir(self, numara: int) -> Siparis:\n        try:\n            return self._siparisler[numara]\n        except KeyError:\n            raise SiparisHatasi(f"sipariş bulunamadı: {numara}") from None\n',
    "tests/test_servis.py": 'import pytest\n\nfrom siparis import Kalem, SiparisHatasi, SiparisServisi\n\n\ndef test_siparis_olusturulur():\n    s = SiparisServisi().olustur("Ali", [Kalem("kalem", 2, 5.0)])\n    assert s.numara == 1\n    assert s.toplam() == 10.0\n\n\ndef test_bos_musteri_reddedilir():\n    with pytest.raises(SiparisHatasi):\n        SiparisServisi().olustur("  ", [Kalem("kalem", 1, 1.0)])\n\n\ndef test_kalemsiz_siparis_reddedilir():\n    with pytest.raises(SiparisHatasi):\n        SiparisServisi().olustur("Ali", [])\n',
}


def cli(*args: str) -> str:
    r = subprocess.run(["docker", "exec", "-u", "git", KONTEYNER, "gitea", *args], capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


def bekle() -> None:
    for _ in range(60):
        try:
            if httpx.get(config.GITEA_URL + "/api/v1/version", timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise SystemExit("Gitea yanıt vermiyor")


def main() -> None:
    config.DEV_DIR.mkdir(exist_ok=True)
    kasa_yolu = config.DEV_DIR / "gitea.json"
    kasa = json.loads(kasa_yolu.read_text()) if kasa_yolu.exists() else {"parola": {}, "anahtar": {}}
    bekle()
    db.goc()

    if YONETICI not in kasa["parola"]:
        kasa["parola"][YONETICI] = secrets.token_urlsafe(18)
        print("yönetici:", cli("admin", "user", "create", "--admin", "--username", YONETICI, "--password", kasa["parola"][YONETICI], "--email", "yonetici@example.com", "--must-change-password=false")[:60])
    if YONETICI not in kasa["anahtar"]:
        kasa["anahtar"][YONETICI] = cli("admin", "user", "generate-access-token", "--username", YONETICI, "--token-name", f"rota-{secrets.token_hex(3)}", "--scopes", "all", "--raw").splitlines()[-1]
    kasa_yolu.write_text(json.dumps(kasa, indent=1))
    api = httpx.Client(base_url=config.GITEA_URL + "/api/v1", headers={"Authorization": f"token {kasa['anahtar'][YONETICI]}"}, timeout=30)

    def cagir(yontem: str, yol: str, tamam=(200, 201, 204), **kw):
        r = api.request(yontem, yol, **kw)
        if r.status_code not in tamam and r.status_code not in (409, 422):
            raise SystemExit(f"{yontem} {yol} -> {r.status_code} {r.text[:200]}")
        return r

    for kisi, ad in KISILER:
        if kisi not in kasa["parola"]:
            kasa["parola"][kisi] = secrets.token_urlsafe(18)
            cagir("POST", "/admin/users", json={"username": kisi, "email": f"{kisi}@example.com", "password": kasa["parola"][kisi], "full_name": ad, "must_change_password": False})
        if kisi not in kasa["anahtar"]:
            kasa["anahtar"][kisi] = cli("admin", "user", "generate-access-token", "--username", kisi, "--token-name", f"rota-{secrets.token_hex(3)}", "--scopes", "all", "--raw").splitlines()[-1]
        kasa_yolu.write_text(json.dumps(kasa, indent=1))
        db.calistir("insert into kisi (id, ad, eposta) values (%s, %s, %s) on conflict (id) do update set ad = excluded.ad", kisi, ad, f"{kisi}@example.com")
        for rol in ("issue", "docs", "code"):  # geliştirmede üç sağlayıcı da aynı üründür; anahtar yine rol başına tutulur
            db.calistir("insert into kisi_anahtar (kisi, arac, anahtar) values (%s, %s, %s) on conflict (kisi, arac) do update set anahtar = excluded.anahtar", kisi, rol, kasa["anahtar"][kisi])

    cagir("POST", "/orgs", json={"username": PROJE, "full_name": "Sipariş", "visibility": "public"})  # geliştirmede araç bağlantıları girişsiz açılsın
    takimlar = cagir("GET", f"/orgs/{PROJE}/teams").json()
    ekip = next((t for t in takimlar if t["name"] == "ekip"), None)
    if not ekip:
        ekip = cagir("POST", f"/orgs/{PROJE}/teams", json={"name": "ekip", "permission": "write", "includes_all_repositories": True, "units": ["repo.code", "repo.issues", "repo.pulls", "repo.wiki", "repo.releases"]}).json()
    for kisi, _ in KISILER:
        cagir("PUT", f"/teams/{ekip['id']}/members/{kisi}")

    for depo, aciklama in ((config.TRACKER_REPO, "Sipariş projesinin talepleri ve spec sayfaları"), ("siparis-api", "Sipariş oluşturma servisi (Python)"), ("siparis-eski", "Eski sipariş servisi, yalnızca okunur")):
        cagir("POST", f"/orgs/{PROJE}/repos", json={"name": depo, "description": aciklama, "auto_init": True, "default_branch": "main", "private": False})
    for depo in ("siparis-api", "siparis-eski"):
        for yol, icerik in TOHUM.items():
            if api.get(f"/repos/{PROJE}/{depo}/contents/{yol}").status_code == 200:
                continue
            cagir("POST", f"/repos/{PROJE}/{depo}/contents/{yol}", json={"content": base64.b64encode(icerik.encode()).decode(), "message": f"örnek: {yol}", "branch": "main"})
    cagir("POST", f"/repos/{PROJE}/siparis-api/branch_protections", json={"branch_name": "main", "enable_push": False})

    for adim, (ad, uyeler) in GRUPLAR.items():
        db.calistir("insert into grup (proje, adim, ad) values (%s, %s, %s) on conflict (proje, adim) do update set ad = excluded.ad", PROJE, adim, ad)
        for u in uyeler:
            db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, %s, %s) on conflict do nothing", PROJE, adim, u)
    db.calistir("insert into proje_ayar (proje, yonetici) values (%s, 'mert') on conflict (proje) do nothing", PROJE)
    db.calistir("insert into kod_tabani (proje, ad, eski) values (%s, 'siparis-eski', true) on conflict (proje, ad) do nothing", PROJE)
    print("kurulum tamam:", len(KISILER), "kişi,", PROJE, "projesi, 3 depo")


if __name__ == "__main__":
    main()
