"""Ajanla denetimli geliştirme: ajan yalnızca önerir, mühendis onaylayınca dala işlenir."""
import pytest

from rota import araclar, db, esli, flow
from rota.adapters.base import Kayit, KodTabani


class Depo:
    """Tek kod tabanlı, tek dallı sahte araç."""

    def __init__(self):
        self.dosya = {"a.py": "def topla(x, y):\n    return x + y\n", "b.py": "x = 1\nx = 1\n"}
        self.commitler = []

    def kod_tabanlari(self, proje):
        return [KodTabani(ad="api")]

    def dosyalar(self, proje, kt, dal=None):
        return dict(self.dosya)

    def dosya_oku(self, proje, kt, yol, dal=None):
        return self.dosya.get(yol)

    def dosya_yaz(self, proje, kt, dal, yol, icerik, mesaj):
        self.dosya[yol] = icerik
        self.commitler.append((dal, yol, mesaj))
        return "abc123"

    def kayit(self, anahtar):
        return Kayit(anahtar=anahtar, proje="p", baslik="Başlık")


ST = {"proje": "p", "dal": "ajan/p-1", "kod_tabanlari": ["api"]}


def test_ajan_dosyaya_yazamaz_yalnizca_onerir():
    g = Depo()
    kutu = araclar.Kutu(g, "p", "zeynep", dal="ajan/p-1")
    sonuc = kutu.calistir("degisiklik_oner", {"kod_tabani": "api", "yol": "a.py", "eski_metin": "return x + y", "yeni_metin": "return x + y + 0", "aciklama": "Deneme"})
    assert "HENÜZ DEĞİŞMEDİ" in sonuc and g.dosya["a.py"].endswith("return x + y\n") and not g.commitler
    assert kutu.izler[0]["durum"] == "bekliyor"
    # Aynı yanıtta ikinci öneri, birincisi uygulanmış gibi değerlendirilir.
    kutu.calistir("degisiklik_oner", {"kod_tabani": "api", "yol": "a.py", "eski_metin": "x + y + 0", "yeni_metin": "x + y + 1"})
    with pytest.raises(ValueError):  # belirsiz parça: iki kez geçiyor
        kutu.calistir("degisiklik_oner", {"kod_tabani": "api", "yol": "b.py", "eski_metin": "x = 1", "yeni_metin": "x = 2"})
    with pytest.raises(ValueError):  # dalın dışına çıkan yol
        kutu.calistir("degisiklik_oner", {"kod_tabani": "api", "yol": "../x.py", "yeni_metin": "x"})
    kutu.calistir("degisiklik_oner", {"kod_tabani": "api", "yol": "yeni/c.py", "yeni_metin": "z = 3\n"})  # yeni dosya
    assert len(kutu.izler) == 3 and not g.commitler


def test_oneri_muhendis_onaylayinca_dala_islenir():
    g = Depo()
    db.calistir("delete from duzenleme_mesaj where kayit = 'P-1'")
    izler = [{"tur": "degisiklik", "kod_tabani": "api", "yol": "a.py", "eski": "return x + y", "yeni": "return y + x", "aciklama": "Sırayı çevir", "durum": "bekliyor"},
             {"tur": "degisiklik", "kod_tabani": "api", "yol": "a.py", "eski": "def topla", "yeni": "def topla2", "aciklama": "", "durum": "bekliyor"}]
    mid = db.tek("insert into duzenleme_mesaj (kayit, kisi, kim, metin, izler) values ('P-1', 'zeynep', 'ajan', 'Öneri', %s) returning id", db.Jsonb(izler))["id"]
    with pytest.raises(flow.AkisHatasi):  # başkasının konuşmasındaki öneri uygulanamaz
        esli.karar(g, "P-1", "can", ST, mid, 0, True)
    assert esli.karar(g, "P-1", "zeynep", ST, mid, 0, True) == "a.py"
    assert "return y + x" in g.dosya["a.py"] and g.commitler == [("ajan/p-1", "a.py", "Sırayı çevir (P-1, ajan önerdi)")]
    with pytest.raises(flow.AkisHatasi):  # aynı öneri ikinci kez uygulanamaz
        esli.karar(g, "P-1", "zeynep", ST, mid, 0, True)
    esli.karar(g, "P-1", "zeynep", ST, mid, 1, False)  # reddedilen dosyaya dokunmaz
    assert "def topla(" in g.dosya["a.py"] and len(g.commitler) == 1
    assert [i["durum"] for i in esli.mesajlar("P-1", "zeynep")[0]["izler"]] == ["uygulandi", "reddedildi"]


def test_dosya_degistiyse_eski_oneri_uygulanmaz():
    g = Depo()
    db.calistir("delete from duzenleme_mesaj where kayit = 'P-2'")
    izler = [{"tur": "degisiklik", "kod_tabani": "api", "yol": "a.py", "eski": "return x + y", "yeni": "return 0", "aciklama": "", "durum": "bekliyor"}]
    mid = db.tek("insert into duzenleme_mesaj (kayit, kisi, kim, metin, izler) values ('P-2', 'zeynep', 'ajan', 'Öneri', %s) returning id", db.Jsonb(izler))["id"]
    g.dosya["a.py"] = "def topla(x, y):\n    return x * y\n"  # mühendis araya kendi değişikliğini kaydetti
    with pytest.raises(flow.AkisHatasi):
        esli.karar(g, "P-2", "zeynep", ST, mid, 0, True)
    assert not g.commitler


def test_anmalar_yalnizca_dalda_olan_dosyalari_alir():
    d = {"siparis/model.py": "a\nb\nc\nd", "README.md": "r"}
    assert esli.anilanlar("şuna bak @siparis/model.py:2-3, bir de @README.md ama @yok.py değil; e-posta a@b.com", d) == [("siparis/model.py", 2, 3), ("README.md", 0, 0)]
    assert "2\tb\n3\tc" in esli._ekler("@siparis/model.py:2-3", d)
