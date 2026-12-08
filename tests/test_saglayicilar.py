"""İş, belge ve kod sağlayıcıları bağımsızdır: her çağrı kendi sağlayıcısına gider, her biri kendi anahtarını ister."""
import pytest

from rota import config, db
from rota.adapters import kayit_defteri
from rota.adapters.birlesik import Birlesik


class Kayitci:
    """Kendisine gelen her çağrıyı not eden sahte sağlayıcı."""

    yetenekler: set[str] = set()

    def __init__(self, urun: str) -> None:
        self.urun, self.cagrilar = urun, []

    def __getattr__(self, ad):
        return lambda *a, **k: self.cagrilar.append((ad, a)) or f"{self.urun}:{ad}"


@pytest.fixture
def uclu():
    db.goc()
    db.calistir("delete from proje_esleme")
    yield Kayitci("Jira"), Kayitci("Confluence"), Kayitci("Bitbucket")
    db.calistir("delete from proje_esleme")
    db.calistir("delete from kisi_anahtar where kisi = 't-ayse'")


def test_her_cagri_kendi_saglayicisina_gider(uclu):
    jira, confluence, bitbucket = uclu
    g = Birlesik(jira, confluence, bitbucket)
    assert g.kayit("SIP-1") == "Jira:kayit" and g.isaret_oku("SIP-1") == "Jira:isaret_oku" and g.projeler() == "Jira:projeler"
    assert g.sayfa_yaz("sip", "spec-sip-1", "metin") == "Confluence:sayfa_yaz"
    assert g.degisiklik_ac("sip", "api", "dal", "b", "g") == "Bitbucket:degisiklik_ac" and g.release_al("sip", "api", "v1", "") == "Bitbucket:release_al"
    assert g.durum_yaz("sip", "api", "sha", "success", "") == "Bitbucket:durum_yaz" and g.dosya_oku("sip", "api", "a.py") == "Bitbucket:dosya_oku"
    assert [c[0] for c in jira.cagrilar] == ["kayit", "isaret_oku", "projeler"] and [c[0] for c in confluence.cagrilar] == ["sayfa_yaz"]
    assert (g.urunler, g.urun) == ({"issue": "Jira", "docs": "Confluence", "code": "Bitbucket"}, "Jira, Confluence, Bitbucket")
    assert Birlesik(jira, jira, jira).urun == "Jira"
    with pytest.raises(AttributeError):
        g.olmayan_islem


def test_projenin_adi_saglayiciya_gore_eslenir(uclu):
    jira, confluence, bitbucket = uclu
    db.calistir("insert into proje_esleme (proje, rol, deger) values ('sip', 'docs', 'SIPARIS-ALANI'), ('sip', 'code', 'siparis-ekibi')")
    g = Birlesik(jira, confluence, bitbucket)
    g.sayfa_oku("sip", "spec")
    g.kod_tabanlari("sip")
    g.kod_tabanlari("eslenmemis")
    assert confluence.cagrilar == [("sayfa_oku", ("SIPARIS-ALANI", "spec"))]
    assert bitbucket.cagrilar == [("kod_tabanlari", ("siparis-ekibi",)), ("kod_tabanlari", ("eslenmemis",))]


def test_uc_anahtar_da_tanimli_olmadan_baglanilmaz(uclu, monkeypatch):
    monkeypatch.setattr(config, "PROVIDERS", {"issue": "gitlab", "docs": "gitlab", "code": "gitea"})
    db.calistir("insert into kisi (id, ad) values ('t-ayse', 'Ayşe') on conflict (id) do nothing")
    db.calistir("delete from kisi_anahtar where kisi = 't-ayse'")
    assert kayit_defteri.eksik_anahtarlar("t-ayse") == ["issue", "docs", "code"]
    for rol in ("issue", "code"):
        db.calistir("insert into kisi_anahtar (kisi, arac, anahtar) values ('t-ayse', %s, %s)", rol, "anahtar-" + rol)
    assert kayit_defteri.eksik_anahtarlar("t-ayse") == ["docs"]
    with pytest.raises(kayit_defteri.AnahtarYok):
        kayit_defteri.kisi_icin("t-ayse")
    db.calistir("insert into kisi_anahtar (kisi, arac, anahtar) values ('t-ayse', 'docs', 'anahtar-docs')")
    g = kayit_defteri.kisi_icin("t-ayse")
    assert g.urunler == {"issue": "GitLab", "docs": "GitLab", "code": "Gitea"} and kayit_defteri.urun_adlari() == g.urunler
    assert g._arac["issue"]._anahtar == "anahtar-issue" and g._arac["code"]._anahtar == "anahtar-code"
    monkeypatch.setattr(config, "PROVIDERS", {"issue": "jira", "docs": "gitlab", "code": "gitea"})
    with pytest.raises(RuntimeError, match="tanınmıyor"):
        kayit_defteri.kisi_icin("t-ayse")
