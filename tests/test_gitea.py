"""Gitea bağdaştırıcısının gerçek bir Gitea'ya karşı sınaması. Gitea çalışmıyorsa atlanır."""
import json

import httpx
import pytest

from rota import config, db
from rota.adapters.gitea import Gitea


@pytest.fixture(scope="module")
def g():
    try:
        httpx.get(config.GITEA_URL + "/api/v1/version", timeout=2)
    except httpx.HTTPError:
        pytest.skip("Gitea çalışmıyor")
    kasa = config.ROOT / ".dev" / "gitea.json"  # testler ayrı veritabanında çalışır; anahtar kurulumun bıraktığı dosyadan okunur
    if not kasa.exists():
        pytest.skip("geliştirme ortamı kurulmamış (scripts/dev_setup.py)")
    return Gitea(json.loads(kasa.read_text())["anahtar"]["zeynep"], kisi="zeynep")


def test_kisi_yalnizca_uyesi_oldugu_projeleri_gorur(g):
    assert g.projeler() == ["siparis"]


def test_kayit_acilir_isaret_tek_yorumda_durur_ve_guncellenir(g):
    k = g.kayit_ac("siparis", "Bağdaştırıcı sınaması", "gövde", ["rota"])
    try:
        g.isaret_yaz(k.anahtar, {"adim": "kod", "deneme": 1})
        g.isaret_yaz(k.anahtar, {"adim": "test", "deneme": 2})
        assert g.isaret_oku(k.anahtar) == {"adim": "test", "deneme": 2}
        assert len(g.yorumlar(k.anahtar)) == 1
        g.etiketle(k.anahtar, ["rota", "rota:test"])
        assert g.kayit(k.anahtar).etiketler == ["rota", "rota:test"]
    finally:
        g.kayit_guncelle(k.anahtar, acik=False)


def test_belge_yazilir_ve_guncellenir(g):
    g.sayfa_yaz("siparis", "sinama-belgesi", "ilk")
    g.sayfa_yaz("siparis", "sinama-belgesi", "ikinci")
    assert g.sayfa_oku("siparis", "sinama-belgesi") == "ikinci"
    assert g.sayfa_oku("siparis", "olmayan-belge") is None


def test_is_deposu_kod_tabani_olarak_listelenmez(g):
    adlar = [k.ad for k in g.kod_tabanlari("siparis")]
    assert "siparis-api" in adlar and config.TRACKER_REPO not in adlar


def test_ana_dala_dogrudan_yazilamaz(g):
    r = g._http.post("/repos/siparis/siparis-api/contents/dogrudan.txt", json={"content": "eA==", "message": "doğrudan", "branch": "main"})
    assert r.status_code >= 400
