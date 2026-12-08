"""GitLab bağdaştırıcısının gerçek bir GitLab'e karşı sınaması. GitLab çalışmıyorsa atlanır (scripts/dev_setup_gitlab.py)."""
import json
import secrets

import httpx
import pytest

from rota import config
from rota.adapters.base import AracHatasi
from rota.adapters.gitlab import GitLab

P, KT = "siparis", "siparis-api"


def _kasa():
    try:
        httpx.get(config.GITLAB_URL + "/api/v4/projects", timeout=2)
    except httpx.HTTPError:
        pytest.skip("GitLab çalışmıyor")
    kasa = config.ROOT / ".dev" / "gitlab.json"
    if not kasa.exists():
        pytest.skip("GitLab geliştirme ortamı kurulmamış (scripts/dev_setup_gitlab.py)")
    return json.loads(kasa.read_text())["anahtar"]


@pytest.fixture(scope="module")
def g():
    return GitLab(_kasa()["zeynep"], kisi="zeynep")


@pytest.fixture(scope="module")
def ajan():
    return GitLab(_kasa()[config.AGENT_USER], kisi=config.AGENT_USER)


def test_kisi_uyesi_oldugu_projeleri_adlariyla_gorur(g):
    assert g.projeler() == [P] and g.proje_adlari() == {P: "Sipariş"}


def test_kayit_acilir_isaret_tek_yorumda_durur_ve_guncellenir(g):
    k = g.kayit_ac(P, "Bağdaştırıcı sınaması", "gövde", ["rota"])
    try:
        assert k.anahtar.startswith("SIPARIS-") and k.acik and k.url.startswith(config.GITLAB_URL)
        g.isaret_yaz(k.anahtar, {"adim": "kod", "deneme": 1, "not": "Türkçe: ığüşöç"})
        g.isaret_yaz(k.anahtar, {"adim": "test", "deneme": 2})
        assert g.isaret_oku(k.anahtar) == {"adim": "test", "deneme": 2}
        g.etiketle(k.anahtar, ["rota", "rota:test"])  # etiket değişimi araçta olay kaydı üretir; yorum sayılmamalı
        assert len(g.yorumlar(k.anahtar)) == 1
        g.yorum_yaz(k.anahtar, "bir not")
        assert [y["body"] for y in g.yorumlar(k.anahtar)][1] == "bir not" and g.isaret_oku(k.anahtar)["adim"] == "test"
        assert g.kayit(k.anahtar).etiketler == ["rota", "rota:test"]
        assert k.anahtar in [x.anahtar for x in g.kayitlar(P, "rota")]
        g.kayit_guncelle(k.anahtar, baslik="Yeni başlık", govde="yeni gövde")
        assert (g.kayit(k.anahtar).baslik, g.kayit(k.anahtar).govde) == ("Yeni başlık", "yeni gövde")
    finally:
        g.kayit_guncelle(k.anahtar, acik=False)
    assert not g.kayit(k.anahtar).acik
    assert k.anahtar not in [x.anahtar for x in g.kayitlar(P, "rota")]
    assert k.anahtar in [x.anahtar for x in g.kayitlar(P, "rota", kapali=True)]
    with pytest.raises(AracHatasi):
        g.kayit("SIPARIS-999999")


def test_durumu_farkli_kisiler_sirayla_yazabilir(g, ajan):
    """GitLab'de başkasının yorumu değiştirilemez; kişi ve ajan sırayla yazdığında en son yazılan geçerli olmalı."""
    k = g.kayit_ac(P, "Bağdaştırıcı sınaması", "gövde", ["rota", "rota:test"])
    try:
        g.isaret_yaz(k.anahtar, {"adim": "spec_yaz"})
        ajan.isaret_yaz(k.anahtar, {"adim": "spec_onayi"})
        assert g.isaret_oku(k.anahtar) == ajan.isaret_oku(k.anahtar) == {"adim": "spec_onayi"}
        g.isaret_yaz(k.anahtar, {"adim": "kod"})
        ajan.isaret_yaz(k.anahtar, {"adim": "kod_onayi"})
        g.isaret_yaz(k.anahtar, {"adim": "release"})
        assert ajan.isaret_oku(k.anahtar) == {"adim": "release"} and len(g.yorumlar(k.anahtar)) == 2
    finally:
        g.kayit_guncelle(k.anahtar, acik=False)


def test_belge_yazilir_ve_guncellenir(g):
    g.sayfa_yaz(P, "sinama-belgesi", "ilk")
    adres = g.sayfa_yaz(P, "sinama-belgesi", "ikinci: ığüşöç")
    assert g.sayfa_oku(P, "sinama-belgesi") == "ikinci: ığüşöç" and adres.endswith("/-/blob/main/belgeler/sinama-belgesi.md")
    assert g.sayfa_oku(P, "olmayan-belge") is None


def test_is_projesi_kod_tabani_olarak_listelenmez(g):
    kt = {k.ad: k for k in g.kod_tabanlari(P)}
    assert KT in kt and config.TRACKER_REPO not in kt and kt[KT].ana_dal == "main"


def test_dosyalar_okunur(g):
    assert "kurulum" in g.dosya_oku(P, KT, ".rota/proje.toml")
    assert g.dosya_oku(P, KT, "olmayan/dosya.py") is None
    agac = g.agac(P, KT)
    assert "siparis/model.py" in agac and len(agac["siparis/model.py"]) == 40
    assert g.dosyalar(P, KT)["siparis/model.py"] == g.dosya_oku(P, KT, "siparis/model.py")


def test_ana_dala_dogrudan_yazilamaz(g):
    with pytest.raises(AracHatasi):
        g.dosya_yaz(P, KT, "main", "dogrudan.txt", "x", "doğrudan")


def test_dal_degisiklik_istegi_durum_ve_birlestirme(g, ajan, tmp_path):
    """Ajanın yaptığı gibi: klonla, dal aç, gönder; sonra değişiklik isteği, test durumu, kişinin düzenlemesi, birleştirme ve release."""
    import subprocess
    dal, dosya = f"rota/sinama-{secrets.token_hex(3)}", f"sinama/{secrets.token_hex(3)}.txt"
    for komut in (["git", "clone", "-q", ajan.klon_adresi(P, KT), str(tmp_path / "d")], ["git", "-C", str(tmp_path / "d"), "checkout", "-q", "-b", dal]):
        subprocess.run(komut, check=True, capture_output=True)
    (tmp_path / "d" / "sinama").mkdir(exist_ok=True)
    (tmp_path / "d" / dosya).write_text("bir\niki\n")
    for komut in (["add", "-A"], ["-c", "user.name=Rota ajanı", "-c", "user.email=rota-ajan@example.com", "commit", "-q", "-m", "sınama"], ["push", "-q", "origin", dal]):
        subprocess.run(["git", "-C", str(tmp_path / "d"), *komut], check=True, capture_output=True)

    sha = ajan.dal_sha(P, KT, dal)
    assert sha and ajan.dal_sha(P, KT, "olmayan-dal") is None and ajan.degisiklik_bul(P, KT, dal) is None
    d = ajan.degisiklik_ac(P, KT, dal, "Sınama değişikliği", "gövde")
    assert (d.durum, d.dal, d.sha, d.eklenen, d.silinen, d.dosya) == ("acik", dal, sha, 2, 0, 1)
    assert ajan.degisiklik_bul(P, KT, dal).numara == d.numara
    ajan.degisiklik_yorum(P, KT, d.numara, "kanıt")
    ajan.degisiklik_govde(P, KT, d.numara, "yeni gövde")
    ajan.durum_yaz(P, KT, sha, "failure", "1 geçti, 1 kaldı")
    assert ajan.durum_oku(P, KT, sha) == "failure"
    ajan.durum_yaz(P, KT, sha, "success", "2 geçti")
    ajan.durum_yaz(P, KT, sha, "success", "2 geçti")  # aynı durumun yinelenmesi hata sayılmaz
    assert ajan.durum_oku(P, KT, sha) == "success"

    yeni = g.dosya_yaz(P, KT, dal, dosya, "bir\niki\nüç\n", "kişinin düzenlemesi")  # düzenleyicideki gibi, kişinin adıyla
    assert yeni == g.dal_sha(P, KT, dal) != sha and g.dosya_oku(P, KT, dosya, dal) == "bir\niki\nüç\n"
    assert dosya in g.agac(P, KT, dal) and dosya not in g.agac(P, KT)
    assert g.degisiklik(P, KT, d.numara).eklenen == 3

    assert g.birlestirilebilir(P, KT, d.numara)
    g.birlestir(P, KT, d.numara)
    assert g.degisiklik(P, KT, d.numara).durum == "birlesti" and g.dosya_oku(P, KT, dosya) == "bir\niki\nüç\n"
    adres = g.release_al(P, KT, f"sinama-{secrets.token_hex(3)}", "sınama release'i")
    assert adres.startswith(config.GITLAB_URL) and "/-/releases/" in adres
