"""Bitbucket Data Center bağdaştırıcısının gerçek bir Bitbucket'a karşı sınaması. Çalışmıyorsa atlanır (scripts/dev_setup_atlassian.py bitbucket)."""
import json
import secrets
import subprocess

import httpx
import pytest

from rota import config
from rota.adapters.base import AracHatasi
from rota.adapters.bitbucket_dc import BitbucketDC

P, KT = "siparis", "siparis-api"


def _kasa():
    try:
        if httpx.get(config.BITBUCKET_URL + "/status", timeout=3).json().get("state") != "RUNNING":
            pytest.skip("Bitbucket hazır değil")
    except (httpx.HTTPError, ValueError):
        pytest.skip("Bitbucket çalışmıyor")
    kasa = config.ROOT / ".dev" / "atlassian" / "kasa.json"
    if not kasa.exists() or not json.loads(kasa.read_text()).get("bitbucket"):
        pytest.skip("Bitbucket geliştirme ortamı kurulmamış (scripts/dev_setup_atlassian.py bitbucket)")
    return json.loads(kasa.read_text())["bitbucket"]


@pytest.fixture(scope="module")
def g():
    return BitbucketDC(_kasa()["zeynep"], kisi="zeynep")


@pytest.fixture(scope="module")
def ajan():
    return BitbucketDC(_kasa()[config.AGENT_USER], kisi="rota-daki-baska-ad")  # Rota'daki kimlik araçtaki adla aynı olmayabilir


def test_kod_tabanlari_listelenir(g):
    kt = {k.ad: k for k in g.kod_tabanlari(P)}
    assert set(kt) == {"siparis-api", "siparis-eski"} and kt[KT].ana_dal == "main" and kt[KT].url.startswith(config.BITBUCKET_URL)


def test_dosyalar_okunur(g):
    assert "kurulum" in g.dosya_oku(P, KT, ".rota/proje.toml")
    assert g.dosya_oku(P, KT, "olmayan/dosya.py") is None and g.dosya_oku(P, KT, "siparis") is None
    agac = g.agac(P, KT)
    assert "siparis/model.py" in agac and ".rota/proje.toml" in agac
    assert g.dosyalar(P, KT)["siparis/model.py"] == g.dosya_oku(P, KT, "siparis/model.py")


def test_ana_dala_dogrudan_yazilamaz(g):
    with pytest.raises(AracHatasi):
        g.dosya_yaz(P, KT, "main", "dogrudan.txt", "x", "doğrudan")


def test_dal_degisiklik_istegi_durum_ve_birlestirme(g, ajan, tmp_path):
    """Ajanın yaptığı gibi: klonla, dal aç, gönder; sonra değişiklik isteği, test durumu, kişinin düzenlemesi, birleştirme ve release."""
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
    assert ajan.degisiklik_bul(P, KT, dal).numara == d.numara and d.url.startswith(config.BITBUCKET_URL)
    ajan.degisiklik_yorum(P, KT, d.numara, "kanıt")
    ajan.degisiklik_govde(P, KT, d.numara, "yeni gövde: ığüşöç")
    assert ajan.durum_oku(P, KT, sha) == "pending"
    ajan.durum_yaz(P, KT, sha, "failure", "1 geçti, 1 kaldı")
    assert ajan.durum_oku(P, KT, sha) == "failure"
    ajan.durum_yaz(P, KT, sha, "success", "2 geçti")
    ajan.durum_yaz(P, KT, sha, "success", "2 geçti")
    assert ajan.durum_oku(P, KT, sha) == "success"

    yeni = g.dosya_yaz(P, KT, dal, dosya, "bir\niki\nüç\n", "kişinin düzenlemesi")  # düzenleyicideki gibi, kişinin adıyla
    assert yeni == g.dal_sha(P, KT, dal) != sha and g.dosya_oku(P, KT, dosya, dal) == "bir\niki\nüç\n"
    ek = g.dosya_yaz(P, KT, dal, f"sinama/yeni-{secrets.token_hex(3)}.txt", "yeni\n", "yeni dosya")
    assert ek == g.dal_sha(P, KT, dal)
    assert g.dosya_yaz(P, KT, dal, dosya, "bir\niki\nüç\n", "aynı içerik") == ek  # içerik aynıysa commit atılmaz, hata da olmaz
    dalda, anada = g.agac(P, KT, dal), g.agac(P, KT)
    assert dosya in dalda and dosya not in anada and dalda["siparis/model.py"] == anada["siparis/model.py"]
    g.dosya_yaz(P, KT, dal, "README.md", f"# değişti {secrets.token_hex(3)}\n", "var olan dosya değişti")
    assert g.agac(P, KT, dal)["README.md"] != g.agac(P, KT)["README.md"]  # değişen dosya ana daldakinden farklı özet taşır
    son = g.degisiklik(P, KT, d.numara)
    assert son.sha == g.dal_sha(P, KT, dal) and son.dosya == 3 and son.eklenen >= 5

    assert g.birlestirilebilir(P, KT, d.numara)
    g.birlestir(P, KT, d.numara)
    assert g.degisiklik(P, KT, d.numara).durum == "birlesti" and g.dosya_oku(P, KT, dosya) == "bir\niki\nüç\n"
    assert g.dal_sha(P, KT, dal) is None  # birleşen dal silinir
    adres = g.release_al(P, KT, f"sinama-{secrets.token_hex(3)}", "sınama release'i")
    assert adres.startswith(config.BITBUCKET_URL)
