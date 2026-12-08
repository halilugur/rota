from datetime import datetime, timezone

import pytest

from rota import config, db, flow
from tests.conftest import PROJE


def _basla(g, repolar=("api",)):
    anahtar = flow.baslat(g, PROJE, "Deneme işi", "gövde", "t-ayse", 0, list(repolar))
    return anahtar


def _kod_onayina_getir(g, anahtar):
    st = flow.oku(g, anahtar)
    st["kanit"] = {"api": {"pr": 7, "test": {"gecti": 5, "kaldi": 0}}}
    flow.gec(g, anahtar, st, "kod_onayi", config.AGENT_USER, "PR açtı")


def test_talep_kaydedilince_spec_yazimi_kuyruga_girer(ortam):
    anahtar = _basla(ortam)
    assert flow.oku(ortam, anahtar)["adim"] == "spec_yaz"
    assert ortam.kayit(anahtar).etiketler == ["rota", "rota:spec_yaz"]
    assert db.tek("select 1 from is_kuyrugu where anahtar = %s and durum = 'bekliyor'", f"spec:{anahtar}")


def test_yalnizca_adimin_grubu_islem_yapabilir(ortam):
    anahtar = _basla(ortam)
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "spec_onayi", config.AGENT_USER, "Spec'i yazdı")
    with pytest.raises(flow.AkisHatasi):
        flow.spec_onayla(ortam, anahtar, "t-zeynep")  # mühendis, analist grubunda değil
    flow.spec_onayla(ortam, anahtar, "t-deniz")
    assert flow.oku(ortam, anahtar)["adim"] == "kod"


def test_yanlis_adimda_islem_reddedilir(ortam):
    anahtar = _basla(ortam)
    with pytest.raises(flow.AkisHatasi):
        flow.kod_onayla(ortam, anahtar, "t-zeynep")


def test_spec_reddi_talep_sahibine_doner_ve_neden_saklanir(ortam):
    anahtar = _basla(ortam)
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "spec_onayi", config.AGENT_USER, "Spec'i yazdı")
    flow.spec_reddet(ortam, anahtar, "t-deniz", "ayrintisiz", "İade nedenleri yazmıyor")
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "talep_geri" and st["red"]["neden"] == "Yeterince ayrıntılı değil"
    assert [f["adim"] for f in flow.bekleyenler(ortam, "t-ayse")] == ["talep_geri"]
    flow.talebe_devam(ortam, anahtar, "t-ayse", ["api"])
    assert flow.oku(ortam, anahtar)["adim"] == "spec_yaz"


def test_acik_sorularin_hepsi_cevaplanmali(ortam):
    anahtar = _basla(ortam)
    st = flow.oku(ortam, anahtar)
    st["sorular"] = [{"soru": "Not zorunlu mu?"}, {"soru": "Üst sınır kaç?"}]
    flow.gec(ortam, anahtar, st, "acik_soru", config.AGENT_USER, "Soru sordu")
    with pytest.raises(flow.AkisHatasi):
        flow.soru_cevapla(ortam, anahtar, "t-deniz", ["Hayır", "  "])
    flow.soru_cevapla(ortam, anahtar, "t-deniz", ["Hayır", "200"])
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "spec_yaz" and [s["cevap"] for s in st["sorular"]] == ["Hayır", "200"]


def test_kod_onayi_insanin_yetkisiyle_birlestirir(ortam):
    anahtar = _basla(ortam)
    _kod_onayina_getir(ortam, anahtar)
    flow.kod_onayla(ortam, anahtar, "t-zeynep")
    assert ortam.birlesen == [("api", 7)]
    assert flow.oku(ortam, anahtar)["adim"] == "release"


def test_geri_gonderme_neden_ister_ve_ajani_yeniden_calistirir(ortam):
    anahtar = _basla(ortam)
    _kod_onayina_getir(ortam, anahtar)
    with pytest.raises(flow.AkisHatasi):
        flow.kod_geri(ortam, anahtar, "t-zeynep", "   ")
    flow.kod_geri(ortam, anahtar, "t-zeynep", "Önbellek kullanma")
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "kod" and st["not"] == "Önbellek kullanma" and ortam.yorumlar
    assert db.tek("select 1 from is_kuyrugu where anahtar = %s and durum = 'bekliyor'", f"ajan:{anahtar}")


def test_devralinan_is_baskasina_gorunmez_ve_geri_verilince_test_calisir(ortam):
    db.calistir("insert into kisi (id, ad) values ('t-can', 't-can') on conflict do nothing")
    db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, 'kod_onayi', 't-can')", PROJE)
    anahtar = _basla(ortam)
    _kod_onayina_getir(ortam, anahtar)
    flow.devral(ortam, anahtar, "t-zeynep")
    assert flow.bekleyenler(ortam, "t-can") == []
    assert flow.bekleyenler(ortam, "t-zeynep")[0]["eylemler"] == [("geri_ver", "Ajana geri ver", "ink")]
    with pytest.raises(flow.AkisHatasi):
        flow.kod_onayla(ortam, anahtar, "t-can")
    flow.geri_ver(ortam, anahtar, "t-zeynep")
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "test" and st["devralan"] is None


def test_uat_hatasi_once_ajana_doner_uc_turdan_sonra_muhendise(ortam):
    anahtar = _basla(ortam)
    for tur in range(1, config.MAX_UAT_ROUNDS + 2):
        st = flow.oku(ortam, anahtar)
        flow.gec(ortam, anahtar, st, "uat", config.AGENT_USER, "release")
        flow.uat_hata(ortam, anahtar, "t-gul", f"hata {tur}")
        st = flow.oku(ortam, anahtar)
        if tur <= config.MAX_UAT_ROUNDS:
            assert st["adim"] == "kod" and st["dal"].endswith(f"-uat{tur}")
            db.calistir("delete from is_kuyrugu where anahtar = %s", f"ajan:{anahtar}")
        else:
            assert st["adim"] == "yardim"


def test_ayni_kisi_butun_adimlari_tek_basina_tamamlayamaz(ortam):
    for adim in ("talep", "spec_onayi", "kod_onayi", "release", "uat"):
        db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, %s, 't-mert') on conflict do nothing", PROJE, adim)
    anahtar = flow.baslat(ortam, PROJE, "Tek kişilik iş", "g", "t-mert", 0, ["api"])
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "uat", "t-mert", "her şeyi kendisi yaptı")
    with pytest.raises(flow.AkisHatasi):
        flow.uat_gecti(ortam, anahtar, "t-mert")
    flow.uat_gecti(ortam, anahtar, "t-gul")
    assert flow.oku(ortam, anahtar)["adim"] == "tamam" and ortam.kayit(anahtar).acik is False


def test_tek_kisi_kurali_kapatilabilir(ortam):
    db.calistir("update proje_ayar set tek_kisi_yasak = false where proje = %s", PROJE)
    db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, 'uat', 't-mert')", PROJE)
    anahtar = flow.baslat(ortam, PROJE, "Deneme kurulumu", "g", "t-mert", 0, ["api"])
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "uat", "t-mert", "kendisi")
    flow.uat_gecti(ortam, anahtar, "t-mert")
    assert flow.oku(ortam, anahtar)["adim"] == "tamam"


def test_release_her_kod_tabani_icin_alinir(ortam):
    anahtar = _basla(ortam, ("api", "mobil"))
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "release", "t-zeynep", "Kodu onayladı, değişiklikler birleştirildi")
    flow.release_al(ortam, anahtar, "t-mert")
    assert len(ortam.releaseler) == 2 and flow.oku(ortam, anahtar)["adim"] == "uat"


def test_bozuk_isaretli_kayit_listeyi_bozmaz(ortam):
    k = ortam.kayit_ac(PROJE, "Bozuk", "", ["rota"])
    ortam.isaret_yaz(k.anahtar, {"adim": "bilinmeyen"})
    assert flow.islerim(ortam, "t-ayse") == []


def test_is_gunu_hafta_sonunu_saymaz():
    cuma = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
    pazartesi = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    assert 0.5 < flow.is_gunu(cuma.isoformat(), pazartesi) < 0.7  # cuma akşamından 6 saat, pazartesiden 9 saat


def test_sira_insana_gecince_gruba_bildirim_kuyruga_girer(ortam):
    anahtar = _basla(ortam)
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "spec_onayi", config.AGENT_USER, "Spec'i yazdı")
    row = db.tek("select yuk from is_kuyrugu where tur = 'bildirim' and yuk->>'anahtar' = %s", anahtar)
    assert row and row["yuk"]["adim"] == "spec_onayi"


def test_bildirim_isin_icerigini_tasimaz(ortam, monkeypatch):
    import httpx

    from rota import isler

    giden = {}
    monkeypatch.setenv("ROTA_NOTIFY_WEBHOOK", "http://ornek.invalid/kanca")
    monkeypatch.setattr(httpx, "post", lambda adres, json, timeout: giden.update(json) or type("Y", (), {"status_code": 200})())
    db.calistir("update kisi set eposta = 't-deniz@example.com' where id = 't-deniz'")
    sonuc = isler.bildirim({"anahtar": "TESTPROJE-9", "proje": PROJE, "adim": "spec_onayi"}, lambda: None)
    assert sonuc == {"kisi": 1, "gonderildi": True}
    assert giden["kisiler"] == ["t-deniz@example.com"]
    assert "TESTPROJE-9" in giden["text"] and "Deneme işi" not in giden["text"]


def test_ajan_eski_kod_tabaninda_calismaz(ortam, monkeypatch):
    from rota import isler

    db.calistir("insert into kod_tabani (proje, ad, eski) values (%s, 'eski-api', true)", PROJE)
    anahtar = _basla(ortam, ("eski-api",))
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "kod", "t-deniz", "Spec'i onayladı")
    ortam.kod_tabanlari = lambda proje: []
    ortam.sayfa_oku = lambda proje, ad: None
    monkeypatch.setattr(isler, "ajan_icin", lambda: ortam)
    monkeypatch.setattr(isler.launcher, "calistir", lambda *a, **k: pytest.fail("eski kod tabanında ajan başlatılmamalı"))
    isler.ajan({"anahtar": anahtar, "rol": "kod"}, lambda: None)
    st = flow.oku(ortam, anahtar)
    assert st["deneme"]["kod"] == 1 and "eski olarak işaretli" in st["hatalar"][0]


def test_ajan_ozeti_fise_sade_ve_cumle_sinirinda_girer():
    ham = "İş tamamlandı; testler geçiyor. **Özet:** - `Siparis` modeline `indirim` alanı eklendi. - `toplam()` artık indirimi düşüyor. " + "Uzun ayrıntı " * 40
    t = flow.sade(ham)
    assert "*" not in t and "`" not in t and len(t) <= 281
    assert t.endswith(".") or t.endswith("…")


def test_ana_dalla_cakisan_onay_birlestirmez_ve_ajana_doner(ortam):
    anahtar = _basla(ortam)
    _kod_onayina_getir(ortam, anahtar)
    ortam.cakisiyor = True
    once = len(ortam.birlesen)
    with pytest.raises(flow.Cakisma):
        flow.kod_onayla(ortam, anahtar, "t-zeynep")
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "kod" and "çakış" in st["not"] and len(ortam.birlesen) == once
    assert db.tek("select 1 from is_kuyrugu where anahtar = %s and durum = 'bekliyor'", f"ajan:{anahtar}")


def test_model_secimi_talep_sonra_proje_sonra_kurulum(ortam, monkeypatch):
    from rota import config, modeller
    kurulum = config.provider().model
    monkeypatch.setattr(modeller, "liste", lambda: [{"id": m, "ad": m} for m in (kurulum, "proje-modeli", "talep-modeli")])
    assert modeller.sec("kod", None, PROJE) == kurulum
    db.calistir("update proje_ayar set modeller = %s where proje = %s", db.Jsonb({"kod": "proje-modeli"}), PROJE)
    assert modeller.sec("kod", {}, PROJE) == "proje-modeli" and modeller.sec("test", {}, PROJE) == kurulum
    assert modeller.sec("kod", {"kod": "talep-modeli"}, PROJE) == "talep-modeli"
    # Sağlayıcının listelediği ama bu anahtarla çağrılamayan model seçilmişse bir sonrakine düşülür.
    assert modeller.sec("kod", {"kod": "abonelikte-yok"}, PROJE) == "proje-modeli"
    anahtar = flow.baslat(ortam, PROJE, "Başlık", "gövde", "t-ayse", 0, ["api"], {"kod": "talep-modeli"})
    assert flow.oku(ortam, anahtar)["modeller"] == {"kod": "talep-modeli"}


def test_model_yanit_veremezse_mesaj_kalir_ve_yeniden_denenir(ortam, monkeypatch):
    from rota import llm, talks
    monkeypatch.setattr(talks, "baglam", lambda *a, **k: "")
    tid = talks.ac("t-ayse", PROJE)
    talks.kod_tabani_sec(tid, "t-ayse", ["api"])  # elle seçim: ajanın önerisi için araca gidilmez

    def bozuk(*a, **k):
        raise llm.ModelHatasi("model 500")
    monkeypatch.setattr(llm, "sor_aracli", bozuk)
    with pytest.raises(flow.AkisHatasi):
        talks.yaz(ortam, tid, "t-ayse", "İndirim alanı ekleyelim")
    assert [m["kim"] for m in talks.mesajlar(tid)] == ["kisi"] and talks.yanit_bekliyor(tid)

    # Yeniden denemede mesaj tekrar yazılmaz; model biçime uymasa da verdiği yanıt gösterilir.
    gelen = {}
    monkeypatch.setattr(llm, "sor_aracli", lambda sistem, mesajlar, *a, **k: gelen.update(m=mesajlar) or "Düz yazıyla bir yanıt.")
    talks.yanitla(ortam, tid, "t-ayse")
    assert [(m["kim"], m["metin"]) for m in talks.mesajlar(tid)] == [("kisi", "İndirim alanı ekleyelim"), ("ajan", "Düz yazıyla bir yanıt.")]
    assert len(gelen["m"]) == 1 and not talks.yanit_bekliyor(tid)


def test_arac_dongusu_araci_calistirir_ve_sonucu_modele_verir(monkeypatch):
    from rota import llm

    class Yanit:
        status_code = 200

        def __init__(self, d):
            self._d = d

        def json(self):
            return self._d

    gelen = []
    sirayla = iter([
        {"content": [{"type": "tool_use", "id": "a1", "name": "kodda_ara", "input": {"metin": "indirim"}}], "usage": {"input_tokens": 10, "output_tokens": 5}},
        {"content": [{"type": "tool_use", "id": "a2", "name": "bozuk", "input": {}}], "usage": {"input_tokens": 10, "output_tokens": 5}},
        {"content": [{"type": "text", "text": "Buldum."}], "usage": {"input_tokens": 10, "output_tokens": 5}},
    ])
    monkeypatch.setattr(llm.httpx, "post", lambda url, json, **k: gelen.append({**json, "messages": list(json["messages"])}) or Yanit(next(sirayla)))
    harcanan = []
    monkeypatch.setattr(llm, "harca", lambda adim, model, girdi, cikti, **k: harcanan.append((girdi, cikti)))

    def arac(ad, girdi):
        if ad == "bozuk":
            raise ValueError("olmadı")
        return "model.py:3: indirim"

    assert llm.sor_aracli("s", [{"role": "user", "content": "indirim nerede"}], [{"name": "kodda_ara"}], arac, adim="talep") == "Buldum."
    ikinci, ucuncu = gelen[1]["messages"], gelen[2]["messages"]
    assert ikinci[-1]["content"][0] == {"type": "tool_result", "tool_use_id": "a1", "content": "model.py:3: indirim", "is_error": False}
    assert ucuncu[-1]["content"][0]["is_error"] and "olmadı" in ucuncu[-1]["content"][0]["content"]  # aracın hatası modele söylenir
    assert harcanan == [(30, 15)]  # bütün turlar tek kayıt


def test_ajan_onaylayamaz_yalnizca_onerir(ortam):
    from rota import araclar
    anahtar = flow.baslat(ortam, PROJE, "Başlık", "gövde", "t-ayse", 0, ["api"])
    once = flow.oku(ortam, anahtar)["adim"]
    kutu = araclar.Kutu(ortam, PROJE, "t-deniz")
    sonuc = kutu.calistir("eylem_oner", {"anahtar": anahtar, "eylem": "spec_onayla"})
    assert "HENÜZ YAPILMADI" in sonuc and flow.oku(ortam, anahtar)["adim"] == once
    assert kutu.izler == [{"tur": "oneri", "anahtar": anahtar, "baslik": "Başlık", "eylem": "spec_onayla", "etiket": "Spec'i onayla", "not": ""}]
    with pytest.raises(ValueError):  # notsuz geri gönderme önerilemez
        kutu.calistir("eylem_oner", {"anahtar": anahtar, "eylem": "kod_geri"})
    with pytest.raises(ValueError):  # başka projenin kaydı
        kutu.calistir("eylem_oner", {"anahtar": "BASKA-1", "eylem": "spec_onayla"})


def test_is_ancak_kisinin_duragina_gelince_onu_ilgilendirir(ortam):
    """Mühendis, spec'i onaylanmamış bir talebi varsayılan listede görmez; talep sahibi ve analist görür."""
    anahtar = flow.baslat(ortam, PROJE, "Başlık", "gövde", "t-ayse", 0, ["api"])
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "spec_yaz"
    assert flow.ilgili(st, "t-ayse")            # kendi talebi
    assert not flow.ilgili(st, "t-zeynep")      # mühendis: iş henüz koda gelmedi
    assert not flow.ilgili(st, "t-deniz")       # analist: spec henüz yazılıyor
    assert flow.ilgili({**st, "adim": "spec_onayi"}, "t-deniz") and not flow.ilgili({**st, "adim": "spec_onayi"}, "t-zeynep")
    assert flow.ilgili({**st, "adim": "kod_onayi"}, "t-zeynep") and flow.ilgili({**st, "adim": "uat"}, "t-zeynep")  # durağına geldi, sonra geçti
    assert not flow.ilgili({**st, "adim": "talep_geri"}, "t-deniz")  # talep sahibine geri döndü
    assert flow.ilgili({**st, "adim": "spec_yaz", "devralan": "t-zeynep"}, "t-zeynep")


def test_test_dokumu_maddeye_gore_gruplar_ve_karsiliksizi_gosterir():
    spec = "## Amaç\n1. bu madde değil\n\n## Gereksinimler\n1. İndirim alanı bulunur. (Biliniyor: konuşma)\n   - Kabul kriteri: x\n2. Aralık doğrulanır. (Varsayım)\n3. Toplam düşülür.\n\n## Kapsam dışı\n1. Kampanya"
    assert [(m["no"], m["metin"], m["varsayim"]) for m in flow.spec_maddeleri(spec)] == [(1, "İndirim alanı bulunur.", False), (2, "Aralık doğrulanır.", True), (3, "Toplam düşülür.", False)]
    ham = {"yeni": [{"ad": "test_alan_bos_kalabilir", "dosya": "tests/t.py", "durum": "gecti", "maddeler": [1]},
                    {"ad": "test_negatif_reddedilir", "dosya": "tests/t.py", "durum": "kaldi", "maddeler": [2, 9], "hata": "x" * 2000},
                    {"ad": "test_yardimci", "dosya": "tests/t.py", "durum": "gecti"}],
           "yeni_toplam": 3, "kalan": [{"ad": "test_eski", "dosya": "tests/e.py", "durum": "kaldi", "hata": "AssertionError"}], "kalan_toplam": 1, "toplam": 40}
    sade = flow.testleri_sadelestir(ham)
    assert len(sade["yeni"][1]["hata"]) == 500  # iş durumu araçta tek yorumda durduğu için hata metni kısaltılır
    d = flow.test_dokumu({"kanit": {"api": {"testler": sade}}}, spec)[0]
    assert [[t["ad"] for t in m["testler"]] for m in d["maddeler"]] == [["test_alan_bos_kalabilir"], ["test_negatif_reddedilir"], []]
    assert d["karsiliksiz"] == 1 and [t["ad"] for t in d["bagsiz"]] == ["test_yardimci"] and d["gecen_yeni"] == 2 and d["kalan_toplam"] == 1
    assert flow.test_dokumu({"kanit": {"api": {"test": {"gecti": 3}}}}, spec) == []  # eski işlerde ayrıntı yok: bölüm gösterilmez
    assert [t["ad"] for t in flow.testleri_sadelestir(ham, yalniz_kalan=True)["yeni"]] == ["test_negatif_reddedilir"]


def test_token_tutari_liste_fiyatiyla_hesaplanir_bilinmeyen_modelde_gosterilmez(monkeypatch):
    from rota import fiyat
    monkeypatch.delenv("ROTA_MODEL_PRICES", raising=False)
    # 1 milyon girdi 1,4 $, 1 milyon çıktı 4,4 $
    assert fiyat.tutar([{"model": "GLM-5.4", "girdi": 1_000_000, "cikti": 500_000}]) == pytest.approx(1.4 + 2.2)
    assert fiyat.tutar([{"model": "glm-5.4", "girdi": 10, "cikti": 0}, {"model": "fiyati-bilinmeyen", "girdi": 5, "cikti": 5}]) is None
    assert fiyat.yaz(15.1) == "15,10 $" and fiyat.yaz(1234.5) == "1.234,50 $" and fiyat.yaz(0.004) == "0,01 $'dan az" and fiyat.yaz(None) == "" and fiyat.yaz(0) == "0,00 $"
    monkeypatch.setenv("ROTA_MODEL_PRICES", '{"fiyati-bilinmeyen": [2, 10]}')
    assert fiyat.tutar([{"model": "fiyati-bilinmeyen", "girdi": 1_000_000, "cikti": 1_000_000}]) == pytest.approx(12)


def test_devralinmis_is_notla_geri_gonderilemez(ortam):
    """Devralınmış iş ajana notla geri gönderilirse adım ilerler ama ajan çalışmaz; iş ortada kalır. Bu yüzden reddedilir."""
    anahtar = flow.baslat(ortam, PROJE, "Başlık", "gövde", "t-ayse", 0, ["api"])
    st = flow.oku(ortam, anahtar)
    st.update(adim="kod_onayi", devralan="t-zeynep", kanit={})
    flow.yaz(ortam, anahtar, st)
    with pytest.raises(flow.AkisHatasi):
        flow.kod_geri(ortam, anahtar, "t-zeynep", "bir not")
    assert flow.oku(ortam, anahtar)["adim"] == "kod_onayi"


def test_taslagin_adi_bir_kez_konur_sonraki_yanitlarda_degismez(ortam, monkeypatch):
    from rota import llm, talks
    monkeypatch.setattr(talks, "baglam", lambda *a, **k: "")
    tid = talks.ac("t-ayse", PROJE)
    talks.kod_tabani_sec(tid, "t-ayse", ["api"])
    adlar = iter(["İndirim alanı", "Bambaşka bir ad", "Üçüncü ad"])
    monkeypatch.setattr(llm, "sor_aracli", lambda *a, **k: '{"yanit": "Anladım.", "ad": "%s"}' % next(adlar))
    for mesaj in ("İndirim alanı ekleyelim", "Yüzde olsun", "0 ile 100 arası"):
        talks.yaz(ortam, tid, "t-ayse", mesaj)
    assert talks.bul(tid, "t-ayse")["ad"] == "İndirim alanı"


def test_ajan_hic_calisamazsa_is_isaretlenir_yoneticiye_duser_ve_yeniden_baslatilir(ortam, monkeypatch):
    """Model ya da ajan ortamı yanıt vermezse işçi birkaç kez dener; yine olmazsa iş sessizce beklemez."""
    from rota import isler, worker

    db.calistir("insert into proje_ayar (proje, yonetici) values (%s, 't-mert') on conflict (proje) do update set yonetici = 't-mert'", PROJE)
    anahtar = _basla(ortam)
    monkeypatch.setattr(isler, "ajan_icin", lambda: ortam)

    def bozuk(yuk, nabiz):
        raise RuntimeError("sağlayıcıya ulaşılamadı: https://kullanici:gizli-parola@ornek.test/v1 Bearer abcdef1234567890\nikinci satır")

    monkeypatch.setitem(worker.ISLEYICILER, "spec_yaz", bozuk)
    for _ in range(12):  # yeniden denemeler gecikmeli kuyruğa girer; beklemeden öne çekilir
        db.calistir("update is_kuyrugu set calisma_zamani = now() where durum = 'bekliyor'")
        if not worker.bir_is():
            break
    st = flow.oku(ortam, anahtar)
    assert st["adim"] == "spec_yaz" and st["takildi"]["adim"] == "spec_yaz"
    assert "gizli-parola" not in st["takildi"]["hata"] and "abcdef1234567890" not in st["takildi"]["hata"] and "ikinci satır" not in st["takildi"]["hata"]
    assert "ulaşılamadı" in st["takildi"]["hata"]
    assert db.tek("select count(*) as n from is_kuyrugu where anahtar = %s", f"spec:{anahtar}")["n"] == worker.AZAMI_DENEME

    assert [f["anahtar"] for f in flow.bekleyenler(ortam, "t-mert")] == [anahtar]  # yöneticinin masasında
    assert anahtar not in [f["anahtar"] for f in flow.bekleyenler(ortam, "t-deniz")]
    f = flow.bekleyenler(ortam, "t-mert")[0]
    assert f["adim_adi"] == "Ajan çalıştırılamadı" and [e[0] for e in f["eylemler"]] == ["yeniden_dene"]
    assert "çalıştırılamadı" in flow.durum_cumlesi(st) and flow.ilgili(st, "t-mert")

    with pytest.raises(flow.AkisHatasi, match="proje yöneticisi"):
        flow.yeniden_dene(ortam, anahtar, "t-deniz")
    flow.yeniden_dene(ortam, anahtar, "t-mert")
    st = flow.oku(ortam, anahtar)
    assert "takildi" not in st and st["gecmis"][-1]["ne"] == "Ajanı yeniden başlattı"
    assert db.tek("select count(*) as n from is_kuyrugu where anahtar = %s and durum = 'bekliyor'", f"spec:{anahtar}")["n"] == 1
    assert flow.bekleyenler(ortam, "t-mert") == []
    with pytest.raises(flow.AkisHatasi):
        flow.yeniden_dene(ortam, anahtar, "t-mert")  # takılı olmayan iş yeniden başlatılmaz


def test_takilma_is_ilerleyince_kalkar_ve_ilerlemis_is_isaretlenmez(ortam):
    anahtar = _basla(ortam)
    assert flow.takildi_isaretle(ortam, anahtar, "hata")
    assert not flow.takildi_isaretle(ortam, anahtar, "ikinci hata")  # zaten işaretli
    st = flow.oku(ortam, anahtar)
    flow.gec(ortam, anahtar, st, "spec_onayi", "rota-ajan", "Spec'i yazdı")
    assert "takildi" not in flow.oku(ortam, anahtar)
    assert not flow.takildi_isaretle(ortam, anahtar, "geç gelen hata")  # insan adımındaki iş takılmış sayılmaz
