"""Jira Data Center bağdaştırıcısının gerçek bir Jira'ya karşı sınaması. Jira çalışmıyorsa atlanır (scripts/dev_setup_atlassian.py jira)."""
import json

import httpx
import pytest

from rota import config
from rota.adapters.base import AracHatasi
from rota.adapters.jira_dc import JiraDC

P = "siparis"


def _kasa():
    try:
        if httpx.get(config.JIRA_URL + "/status", timeout=3).json().get("state") != "RUNNING":
            pytest.skip("Jira hazır değil")
    except (httpx.HTTPError, ValueError):
        pytest.skip("Jira çalışmıyor")
    kasa = config.ROOT / ".dev" / "atlassian" / "kasa.json"
    if not kasa.exists() or not json.loads(kasa.read_text()).get("jira"):
        pytest.skip("Jira geliştirme ortamı kurulmamış (scripts/dev_setup_atlassian.py jira)")
    return json.loads(kasa.read_text())["jira"]


@pytest.fixture(scope="module")
def g():
    return JiraDC(_kasa()["zeynep"], kisi="zeynep")


@pytest.fixture(scope="module")
def ajan():
    return JiraDC(_kasa()[config.AGENT_USER], kisi=config.AGENT_USER)


def test_kisi_projeleri_adlariyla_gorur(g):
    assert P in g.projeler() and g.proje_adlari()[P] == "Sipariş"


def test_kayit_acilir_guncellenir_ve_tamamlanir(g):
    k = g.kayit_ac(P, "Bağdaştırıcı sınaması", "gövde: ığüşöç", ["rota"])
    try:
        assert k.anahtar.startswith("SIPARIS-") and k.proje == P and k.acik and k.url == f"{config.JIRA_URL}/browse/{k.anahtar}"
        assert g.kayit(k.anahtar.lower()).govde == "gövde: ığüşöç"
        g.etiketle(k.anahtar, ["rota", "rota:test"])
        assert g.kayit(k.anahtar).etiketler == ["rota", "rota:test"]
        assert k.anahtar in [x.anahtar for x in g.kayitlar(P, "rota")]
        g.kayit_guncelle(k.anahtar, baslik="Yeni başlık", govde="yeni gövde")
        assert (g.kayit(k.anahtar).baslik, g.kayit(k.anahtar).govde) == ("Yeni başlık", "yeni gövde")
        g.yorum_yaz(k.anahtar, "bir not")
        assert [y["body"] for y in g.yorumlar(k.anahtar)] == ["bir not"]
    finally:
        g.kayit_guncelle(k.anahtar, acik=False)
    assert not g.kayit(k.anahtar).acik
    assert k.anahtar not in [x.anahtar for x in g.kayitlar(P, "rota")]
    assert k.anahtar in [x.anahtar for x in g.kayitlar(P, "rota", kapali=True)]
    g.kayit_guncelle(k.anahtar, acik=True)
    assert g.kayit(k.anahtar).acik
    g.kayit_guncelle(k.anahtar, acik=False)
    with pytest.raises(AracHatasi):
        g.kayit("SIPARIS-999999")


def test_durum_gizli_ozellikte_durur_ve_farkli_kisilerce_yazilir(g, ajan):
    k = g.kayit_ac(P, "Bağdaştırıcı sınaması", "gövde", ["rota", "rota:test"])
    try:
        assert g.isaret_oku(k.anahtar) == {}
        g.isaret_yaz(k.anahtar, {"adim": "spec_yaz", "not": "Türkçe: ığüşöç"})
        ajan.isaret_yaz(k.anahtar, {"adim": "spec_onayi"})
        assert g.isaret_oku(k.anahtar) == ajan.isaret_oku(k.anahtar) == {"adim": "spec_onayi"}
        buyuk = {"adim": "kod_onayi", "kanit": {"testler": [{"ad": f"test_{i}", "durum": "gecti", "not": "ığüşöç \"tırnak\" \\ ters bölü"} for i in range(900)]}}
        assert len(json.dumps(buyuk, ensure_ascii=False)) > 60000  # tek özelliğe sığmayan durum parçalara bölünür
        g.isaret_yaz(k.anahtar, buyuk)
        assert ajan.isaret_oku(k.anahtar) == buyuk
        ajan.isaret_yaz(k.anahtar, {"adim": "release"})  # küçülünce eski parçalar okunmaz
        assert g.isaret_oku(k.anahtar) == {"adim": "release"}
        assert g.yorumlar(k.anahtar) == []  # durum yorum üretmez
    finally:
        g.kayit_guncelle(k.anahtar, acik=False)
