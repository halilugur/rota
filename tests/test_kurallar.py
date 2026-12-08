"""Takım kuralları: hangi ajana hangi kural gider, geçersiz kural reddedilir, fişte uygulanan kurallar görünür."""
import pytest

from rota import db, flow, kurallar

P = "kural-deneme"


@pytest.fixture(autouse=True)
def temiz():
    db.goc()
    db.calistir("delete from kural where sahip = %s", P)
    yield
    db.calistir("delete from kural where sahip = %s", P)


def test_kural_yalnizca_kendi_alanindaki_ajanlara_gider():
    kurallar.ekle(P, "Hata mesajları Türkçe yazılır.", "kod", "t-mert")
    kurallar.ekle(P, "Her gereksinimin kabul ölçütü ayrı satırda yazılır.", "spec", "t-mert")
    kurallar.ekle(P, "Kişisel veri örnek olarak kullanılmaz.", "hepsi", "t-mert")
    assert kurallar.gecerli(P, "kod") == ["Hata mesajları Türkçe yazılır.", "Kişisel veri örnek olarak kullanılmaz."]
    assert kurallar.gecerli(P, "spec") == ["Her gereksinimin kabul ölçütü ayrı satırda yazılır.", "Kişisel veri örnek olarak kullanılmaz."]
    assert kurallar.gecerli("baska-proje", "kod") == [] and kurallar.istem("baska-proje", "kod") == ""
    istem = kurallar.istem(P, "kod")
    assert "- Hata mesajları Türkçe yazılır." in istem and "kabul ölçütü" not in istem and "sessizce atlama" in istem


def test_kural_duzenlenir_ve_kaldirilir():
    kurallar.ekle(P, "  Eski   metin ", "garip-alan", "t-mert")
    k = kurallar.liste(P)[0]
    assert (k["metin"], k["alan"]) == ("Eski metin", "hepsi")
    kurallar.guncelle(P, k["id"], "Yeni metin", "kod")
    assert kurallar.gecerli(P, "spec") == [] and kurallar.gecerli(P, "kod") == ["Yeni metin"]
    kurallar.guncelle("baska-proje", k["id"], "Başkasının değişikliği", "kod")  # başka projenin yöneticisi değiştiremez
    assert kurallar.gecerli(P, "kod") == ["Yeni metin"]
    assert kurallar.sil("baska-proje", k["id"]) == "" and kurallar.sil(P, k["id"]) == "Yeni metin" and kurallar.liste(P) == []


def test_gecersiz_kural_reddedilir():
    kurallar.ekle(P, "Hata mesajları Türkçe yazılır.", "kod", "t-mert")
    for metin in ("", "   ", "x" * 401, "hata mesajları türkçe yazılır."):
        with pytest.raises(kurallar.KuralHatasi):
            kurallar.ekle(P, metin, "kod", "t-mert")
    assert len(kurallar.liste(P)) == 1


def test_fis_adimina_gore_uygulanan_kurallari_gosterir():
    st = {"kurallar": {"spec": ["S"], "kod": ["K1", "K2"]}}
    assert flow.uygulanan_kurallar({**st, "adim": "spec_onayi"}) == ["S"]
    assert flow.uygulanan_kurallar({**st, "adim": "kod_onayi"}) == ["K1", "K2"]
    assert flow.uygulanan_kurallar({"adim": "kod_onayi"}) == []
