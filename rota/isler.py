"""Kuyruktaki işlerin yürütülmesi: spec yazma, ajan çalıştırma ve bakım.

Yürütücü bir ajan değildir; adımlar arasındaki geçişler burada düz kodla yapılır.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from . import config, flow, launcher, llm, queue, talks, modeller
from . import kurallar as takim_kurallari
from .adapters.kayit_defteri import ajan_icin
from .db import Jsonb, calistir, denetle, sorgu

SPEC_SISTEM = """Sen Rota'nın spec ajanısın. Bir talebin konuşmasından, şirketin analiz standardına uygun bir spec yazıyorsun.
Kurallar:
- Her gereksinimi numaralı bir madde olarak yaz ve sonuna kaynağını ekle: (Biliniyor: konuşma) ya da (Varsayım).
- Her maddeye sınanabilir bir kabul kriteri yaz.
- Bilmediğin şeyi uydurma. Karar verilmesi gereken ama konuşmada geçmeyen her nokta bir açık sorudur; maddeye yazma, `sorular` listesine koy.
- Daha önce cevaplanmış soruları tekrar sorma, cevapları maddelere işle ve kaynağını (Biliniyor: analist cevabı) yaz.
- Bütün sorularını tek seferde sor. Analist bir kez cevapladıysa yeni soru açma; hâlâ bilmediğin noktayı en sade seçenekle yaz ve (Varsayım) olarak işaretle.
- Kısa ve net yaz. Kapsam dışını ayrı bir bölümde belirt.
Yanıtını tam olarak şu biçimde ver, başka hiçbir şey yazma:
<spec>
markdown metni
</spec>
<sorular>
- kısa, tek cümlelik soru (soru yoksa bu bölümü boş bırak)
</sorular>"""


def spec_ayikla(ham: str) -> tuple[str, list[str]]:
    """Yanıttan spec metnini ve açık soruları çıkarır. Uzun metni JSON içinde taşımak kırılgan olduğu için düz işaretler kullanılır."""
    m = re.search(r"<spec>(.*?)(</spec>|\Z)", ham, re.S)
    spec = (m.group(1) if m else ham).strip()
    s = re.search(r"<sorular>(.*?)(</sorular>|\Z)", ham, re.S)
    sorular = [x.strip(" -*\t") for x in (s.group(1) if s else "").splitlines() if x.strip(" -*\t")]
    return re.sub(r"<sorular>.*", "", spec, flags=re.S).strip(), sorular


def spec_yaz(yuk: dict[str, Any], _nabiz: Callable[[], None]) -> dict[str, Any]:
    g = ajan_icin()
    anahtar = yuk["anahtar"]
    st = flow.oku(g, anahtar)
    if st.get("adim") != "spec_yaz":
        return {"atlandi": st.get("adim")}
    k = g.kayit(anahtar)
    proje = st["proje"]
    konusma = "\n".join(f"{'Kişi' if m['kim'] == 'kisi' else 'Ajan'}: {m['metin']}" for m in talks.mesajlar(st.get("talep") or 0)) or "(konuşma yok)"
    standart = g.sayfa_oku(proje, "analiz-standardi") or "Bölümler: Amaç, Gereksinimler (numaralı, kabul kriterli), Kapsam dışı, Etkilenen kod tabanları, Kararlar ve nedenleri."
    haritalar = [f"{kt}: {((g.dosya_oku(proje, kt, '.rota/proje.toml') or '')[:600])}" for kt in st.get("kod_tabanlari", [])]
    cevaplar = [f"- {s['soru']} Cevap: {s['cevap']}" for s in st.get("sorular", []) if s.get("cevap")]
    istem = "\n\n".join([
        f"Kayıt: {anahtar} {k.baslik}", "Kayıt özeti:\n" + k.govde, "Konuşma:\n" + konusma, "Analiz standardı:\n" + standart,
        "Etkilenen kod tabanları ve haritaları:\n" + ("\n".join(haritalar) or "seçilmedi"),
        "Analistin cevapladığı sorular:\n" + ("\n".join(cevaplar) or "yok"),
    ])
    spec_kurallari = takim_kurallari.gecerli(proje, "spec")
    ham = llm.sor(SPEC_SISTEM + takim_kurallari.istem(proje, "spec"), [{"role": "user", "content": istem}], adim="spec", kisi=st.get("isteyen"), proje=proje, kayit=anahtar, azami=8000,
                  model=modeller.sec("analiz", st.get("modeller"), proje))
    spec, sorular = spec_ayikla(ham)
    if not spec:
        raise RuntimeError("spec boş döndü: " + ham[:200])
    d = {"sorular": sorular, "madde": len(re.findall(r"(?m)^\s*\d+[.)]\s", spec)), "varsayim": len(re.findall(r"\(Varsayım", spec))}
    sayfa = f"spec-{anahtar.lower()}"
    st["spec_sayfa"] = sayfa
    st.setdefault("kurallar", {})["spec"] = spec_kurallari  # onaylayan kişi neye göre bakacağını görsün
    st["spec_url"] = g.sayfa_yaz(proje, sayfa, f"# {anahtar} {k.baslik}\n\n{spec}\n")
    st["spec_madde"], st["spec_varsayim"] = int(d.get("madde") or 0), int(d.get("varsayim") or 0)
    sorulmus = {s["soru"] for s in st.get("sorular", [])}
    yeni = [str(s).strip() for s in (d.get("sorular") or []) if str(s).strip() and str(s).strip() not in sorulmus][:5]
    cevaplanan = sum(1 for s in st.get("sorular", []) if s.get("cevap"))
    if yeni and cevaplanan == 0:  # sorular tek turda sorulur; sonraki turda bilinmeyenler varsayım olarak işaretlenir
        st.setdefault("sorular", []).extend({"soru": s} for s in yeni)
        flow.gec(g, anahtar, st, "acik_soru", config.AGENT_USER, f"Spec taslağını yazdı, {len(yeni)} açık soru sordu")
    else:
        flow.gec(g, anahtar, st, "spec_onayi", config.AGENT_USER, "Spec'i yazdı")
    return {"sayfa": sayfa, "soru": len(yeni)}


def _kanit_govdesi(anahtar: str, kt: str, kod: dict, test: dict) -> str:
    t = test.get("test", {})
    return "\n".join([
        f"## {anahtar}", "", "Bu değişikliği Rota ajanları hazırladı. Kodu ve testleri ayrı ajanlar yazdı.", "",
        "### Kanıt", f"- Testler: {t.get('gecti', 0)} geçti, {t.get('kaldi', 0)} kaldı",
        f"- Değişiklik: {test.get('dosya', 0)} dosya, {test.get('eklenen', 0)} satır eklendi, {test.get('silinen', 0)} satır silindi",
        f"- Test ajanının üretim kodunda geri alınan değişikliği: {len(test.get('geri_alinan', []))}", "",
        "### Kod ajanının özeti", kod.get("ozet", ""), "", "### Test ajanının özeti", test.get("ozet", ""),
    ])


def _adim_yaz(anahtar: str, rol: str, kod_tabani: str, a: dict[str, Any]) -> None:
    """Ajanın bir adımını canlı izleme için saklar. İzleme yardımcıdır: yazılamazsa ajan işi etkilenmez."""
    try:
        tur = str(a.pop("tur", "arac"))[:20]
        calistir("insert into ajan_adim (kayit, rol, kod_tabani, tur, veri) values (%s, %s, %s, %s, %s)", anahtar, rol, kod_tabani, tur, Jsonb(a))
    except Exception:
        pass


def ajan(yuk: dict[str, Any], nabiz: Callable[[], None]) -> dict[str, Any]:
    """Kod ya da test ajanını her kod tabanı için çalıştırır ve sonuca göre sıradaki adımı belirler."""
    g = ajan_icin()
    anahtar, rol = yuk["anahtar"], yuk["rol"]
    st = flow.oku(g, anahtar)
    if st.get("adim") != rol or st.get("devralan"):
        return {"atlandi": st.get("adim")}
    k = g.kayit(anahtar)
    proje = st["proje"]
    spec = g.sayfa_oku(proje, st.get("spec_sayfa", "")) if st.get("spec_sayfa") else k.govde
    kurallar = takim_kurallari.gecerli(proje, "kod")
    st.setdefault("kurallar", {})["kod"] = kurallar
    eski = {r["ad"] for r in sorgu("select ad from kod_tabani where proje = %s and eski", proje)}
    sonuclar: dict[str, dict] = {}
    for kt in st["kod_tabanlari"]:
        if kt in eski:  # eski kod tabanına ajan yazmaz
            sonuclar[kt] = {"tamam": False, "hata": "bu kod tabanı eski olarak işaretli, ajan burada değişiklik yapmaz"}
            continue
        ana = next((x.ana_dal for x in g.kod_tabanlari(proje) if x.ad == kt), "main")
        gorev = {"rol": rol, "anahtar": anahtar, "baslik": k.baslik, "spec": spec, "not": st.get("not", ""), "kurallar": kurallar,
                 "klon": g.klon_adresi(proje, kt, ic=True), "dal": st["dal"], "ana_dal": ana}
        model = modeller.sec(rol, st.get("modeller"), proje)
        calistir("delete from ajan_adim where kayit = %s and rol = %s and kod_tabani = %s", anahtar, rol, kt)  # yalnızca son tur tutulur
        s = launcher.calistir(gorev, model=model, nabiz=nabiz, adim=lambda a, kt=kt: _adim_yaz(anahtar, rol, kt, a))
        h = s.get("harcama") or {}
        llm.harca(f"ajan:{rol}", model, int(h.get("girdi", 0)), int(h.get("cikti", 0)), kisi=st.get("isteyen"), proje=proje, kayit=anahtar)
        denetle(config.AGENT_USER, f"ajan:{rol}", anahtar, kod_tabani=kt, tamam=s.get("tamam"), tur=s.get("tur"), hata=s.get("hata", ""))
        sonuclar[kt] = s

    hata = next((f"{kt}: {s.get('hata')}" for kt, s in sonuclar.items() if not s.get("tamam")), "")
    if rol == "kod" and not hata:
        for kt, s in sonuclar.items():
            st["kanit"].setdefault(kt, {})["kod"] = {"ozet": s.get("ozet", ""), "sha": s.get("sha", "")}
        flow.gec(g, anahtar, st, "test", config.AGENT_USER, "Kodu yazdı")
        queue.ekle("ajan", {"anahtar": anahtar, "rol": "test"}, anahtar=f"ajan:{anahtar}:test")
        return {"sonraki": "test"}
    if rol == "test" and not hata:
        kalan = {kt: s for kt, s in sonuclar.items() if s["test"].get("kaldi", 0) or s["test"].get("kod", 1) != 0 or not s["test"].get("gecti", 0)}
        for kt, s in sonuclar.items():
            if s.get("sha"):
                g.durum_yaz(proje, kt, s["sha"], "failure" if kt in kalan else "success", f"{s['test'].get('gecti', 0)} geçti, {s['test'].get('kaldi', 0)} kaldı")
        if not kalan:
            for kt, s in sonuclar.items():
                kod = st["kanit"].get(kt, {}).get("kod", {})
                pr = g.degisiklik_bul(proje, kt, st["dal"]) or g.degisiklik_ac(proje, kt, st["dal"], f"{anahtar}: {k.baslik}", "")
                g.degisiklik_govde(proje, kt, pr.numara, _kanit_govdesi(anahtar, kt, kod, s))
                st["kanit"][kt] = {"kod": kod, "test": {"gecti": s["test"]["gecti"], "kaldi": s["test"]["kaldi"]}, "dosya": s.get("dosya", 0),
                                   "eklenen": s.get("eklenen", 0), "silinen": s.get("silinen", 0), "ozet": kod.get("ozet", ""), "test_ozet": s.get("ozet", ""),
                                   "sha": s.get("sha", ""), "pr": pr.numara, "pr_url": pr.url, "testler": flow.testleri_sadelestir(s.get("testler") or {})}
            st["not"] = ""
            flow.gec(g, anahtar, st, "kod_onayi", config.AGENT_USER, "Testleri yazdı, hepsi geçti, PR açtı")
            return {"sonraki": "kod_onayi"}
        hata = "; ".join(f"{kt}: testler kaldı\n{s['test'].get('cikti', '')[-1500:]}" for kt, s in kalan.items())
        st["kalan_testler"] = {kt: flow.testleri_sadelestir(s.get("testler") or {}, yalniz_kalan=True) for kt, s in kalan.items()}

    # Başarısızlık: en fazla üç deneme, sonra bir mühendis çağrılır.
    st["deneme"]["kod"] = st["deneme"].get("kod", 0) + 1
    st.setdefault("hatalar", []).append(hata[:300])
    if st["deneme"]["kod"] >= config.MAX_AGENT_TRIES:
        flow.gec(g, anahtar, st, "yardim", config.AGENT_USER, f"{config.MAX_AGENT_TRIES} denemede tamamlayamadı")
        return {"sonraki": "yardim"}
    st["not"] = "Önceki deneme başarısız oldu. Önce bunu düzelt:\n" + hata[:2500]
    flow.gec(g, anahtar, st, "kod", config.AGENT_USER, f"Deneme başarısız, yeniden deniyor ({st['deneme']['kod']}. deneme)")
    queue.ekle("ajan", {"anahtar": anahtar, "rol": "kod"}, anahtar=f"ajan:{anahtar}:kod{st['deneme']['kod']}")
    return {"sonraki": "kod", "hata": hata[:200]}


def bakim(_yuk: dict[str, Any], _nabiz: Callable[[], None]) -> dict[str, Any]:
    """Dakikada bir çalışır: ölen işleri geri alır, süresi dolan devralmaları havuza döndürür, bekleyenleri hatırlatır."""
    geri = queue.olenleri_geri_al()
    g = ajan_icin()
    havuz = hatirlatma = 0
    for k, st in flow.islerim(g, config.AGENT_USER):
        if st.get("devralan") and flow.is_gunu(st.get("devralma_zamani") or flow.simdi()) >= config.TAKEOVER_IDLE_DAYS:
            eski = st["devralan"]
            st["devralan"] = None
            st.setdefault("gecmis", []).append({"zaman": flow.simdi(), "kim": config.AGENT_USER, "ne": f"{eski} işlem yapmadı, iş grubun havuzuna döndü"})
            flow.yaz(g, k.anahtar, st)
            denetle(config.AGENT_USER, "havuza_don", k.anahtar, eski=eski)
            havuz += 1
        elif flow.ADIMLAR[st["adim"]][1] and not st.get("hatirlatildi") and flow.is_gunu(st.get("adim_zamani") or flow.simdi()) >= 3:
            st["hatirlatildi"] = flow.simdi()
            flow.yaz(g, k.anahtar, st)
            denetle(config.AGENT_USER, "hatirlatma", k.anahtar, grup=flow.grup_adi(st["proje"], st["adim"]))
            hatirlatma += 1
    return {"geri_alinan": geri, "havuza_donen": havuz, "hatirlatma": hatirlatma}


def bildirim(yuk: dict[str, Any], _nabiz: Callable[[], None]) -> dict[str, Any]:
    """Sırası gelen gruba haber verir. İşin içeriği gönderilmez, yalnızca sırada iş olduğu ve bağlantı gider."""
    import os

    import httpx

    grup = flow.ADIMLAR[yuk["adim"]][1]
    kisiler = [r["eposta"] or r["id"] for r in sorgu(
        "select k.id, k.eposta from grup_uye u join kisi k on k.id = u.kisi where u.proje = %s and u.adim = %s", yuk["proje"], grup)]
    adres = os.environ.get("ROTA_NOTIFY_WEBHOOK", "")
    metin = f"Rota: {yuk['anahtar']} için onayınızı bekleyen bir iş bulunuyor ({flow.ADIMLAR[yuk['adim']][0]}). {os.environ.get('ROTA_URL', 'http://localhost:4180')}/sirada"
    gitti = False
    if adres and kisiler:
        r = httpx.post(adres, json={"text": metin, "kisiler": kisiler}, timeout=15)
        gitti = r.status_code < 300
    denetle(config.AGENT_USER, "bildirim", yuk["anahtar"], grup=flow.grup_adi(yuk["proje"], yuk["adim"]), kisi_sayisi=len(kisiler), gonderildi=gitti)
    return {"kisi": len(kisiler), "gonderildi": gitti}


def takildi(tur: str, yuk: dict[str, Any], hata: str) -> bool:
    """İşçi bir ajan adımını yeniden denemelere rağmen çalıştıramadı: iş işaretlenir, proje yöneticisinin masasına düşer."""
    if tur not in ("spec_yaz", "ajan") or not yuk.get("anahtar"):
        return False
    return flow.takildi_isaretle(ajan_icin(), yuk["anahtar"], hata)


ISLEYICILER: dict[str, Callable[[dict[str, Any], Callable[[], None]], dict[str, Any]]] = {"spec_yaz": spec_yaz, "ajan": ajan, "bakim": bakim, "bildirim": bildirim}
