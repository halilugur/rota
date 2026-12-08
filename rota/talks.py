"""Talep konuşması: bir proje üzerindeki talebin ajanla konuşarak olgunlaştırılması.

Konuşma kaydedilene kadar yalnızca sahibine görünür. Kaydedilince iş aracında kayıt açılır
(ya da var olan güncellenir) ve spec yazımı kuyruğa girer.
"""
from __future__ import annotations

from typing import Any

import httpx

from . import araclar, flow, ilerleme, llm, modeller
from . import kurallar
from .adapters.base import Arac
from .db import Jsonb, calistir, denetle, sorgu, tek

SISTEM = """Sen Rota'nın proje ajanısın. Bir kişi, belirli bir yazılım projesi hakkında seninle konuşuyor. İki işin var.

Birincisi talebi olgunlaştırmak. Kişi yeni bir ihtiyaç anlatıyorsa görevin onaylamak değil, talebi netleştirmek:
- Her yanıtta en fazla bir soru sor. Kısa yaz, en çok üç cümle.
- Kim için, hangi sorunu çözüyor, kapsam dışında ne kalıyor: bunlar belli değilse sor.
- Aşağıda verilen açık kayıtlara bak; benzeri varsa söyle.

İkincisi projeyle ilgili her isteğe yardım etmek: soru yanıtlamak, kodu ya da bir işi araştırmak, açıklamak, özet, karşılaştırma ya da rapor hazırlamak. Bunları geri çevirme, yap:
- Araçların var: kod tabanında arama yapabilir, dosya ve kayıt okuyabilirsin. Kod ya da bir işin durumu sorulduğunda tahmin yürütme, araçla bak ve gördüğünü söyle; dosya yolunu an.
- Rapor, özet, liste, tablo ya da belge istenirse Markdown yaz: başlıklar, madde listeleri, gerektiğinde tablo ve kod bloğu. İstenen uzunlukta yaz, üç cümle sınırı burada geçerli değil. Raporu `yanit` alanının içine koy.
- Kısa sohbet yanıtlarında düz yazı yeter.
- İnternete erişimin yok; yalnızca bu projenin kod tabanlarına ve kayıtlarına bakabilirsin. İstenirse bunu söyle.
- Hiçbir işi sen onaylayamaz ya da geri gönderemezsin. Kişi bunu açıkça isterse eylem_oner aracını kullan; kişiye bir düğme gösterilir ve karar onundur.

Her durumda:
- Bilmediğini uydurma. Müşteri talebinin büyüklüğü gibi bilemeyeceğin şeyleri "bunu ben bilemem" diye açıkça söyle.
- Kurumsal, nazik ve ölçülü bir dil kullan. Kişiye her zaman "siz" diye hitap et; "sen" deme. Espri, günlük konuşma ifadeleri ve ünlem kullanma. Emir kipiyle konuşma; rica et ya da seçenek sun ("…yapabilirsiniz", "…paylaşır mısınız").
- Kişiye adıyla hitap etme. Kayıtta ya da geçmişte adı geçen kişi, şu an seninle konuşan kişi olmayabilir.
Talep yeterince netleştiğinde `hazir` alanını true yap ve artık soru sorma.

Yanıtını YALNIZCA şu JSON nesnesi olarak ver, başka hiçbir şey yazma:
{"yanit": "kişiye söyleyeceğin metin", "ad": "talebin 3-5 kelimelik kısa adı", "ozet": {"sorun": "", "kapsam": "", "kapsam_disi": "", "bilinmeyen": ""}, "kod_tabanlari": ["bu talebin dokunacağı kod tabanı adları"], "hazir": false}
Özet alanlarını konuşmadan çıkar; henüz bilinmeyeni boş bırak. `kod_tabanlari` için yalnızca aşağıdaki listede "etkin" olanlardan seç."""


def baglam(g: Arac, proje: str, kayit: str | None) -> str:
    eski = {r["ad"] for r in sorgu("select ad from kod_tabani where proje = %s and eski", proje)}
    satirlar = [f"Proje: {proje}", "", "Kod tabanları:"]
    for k in g.kod_tabanlari(proje):
        satirlar.append(f"- {k.ad} ({'eski, değiştirilmez' if k.ad in eski else 'etkin'}): {k.aciklama}")
    acik = g.kayitlar(proje, acik=True)[:20]
    satirlar += ["", "Açık kayıtlar:"] + ([f"- {k.anahtar}: {k.baslik}" for k in acik] or ["- yok"])
    if kayit:
        k = g.kayit(kayit)
        satirlar += ["", f"Bu konuşma var olan şu kayıt üzerinde yürüyor: {k.anahtar} {k.baslik}", k.govde[:2000]]
        st = flow.oku(g, kayit)
        if st.get("red"):
            satirlar += ["", f"Analist spec'i geri gönderdi. Neden: {st['red'].get('neden')}. Açıklama: {st['red'].get('aciklama')}",
                         "Konuşmaya bu eksikten devam et."]
    return "\n".join(satirlar)


def ac(kisi: str, proje: str, kayit: str | None = None, ad: str | None = None) -> int:
    row = tek("insert into talep (sahip, proje, kayit, ad) values (%s, %s, %s, %s) returning id", kisi, proje, kayit, ad or "Yeni talep")
    return row["id"]


def bul(talep_id: int, kisi: str) -> dict | None:
    return tek("select * from talep where id = %s and sahip = %s and silinme is null", talep_id, kisi)


def mesajlar(talep_id: int) -> list[dict]:
    return sorgu("select id, kim, metin, izler from talep_mesaj where talep = %s order by id", talep_id)


def liste(kisi: str, proje: str) -> list[dict]:
    return sorgu("select id, ad, kayit, guncelleme, guncelleme < now() - interval '30 days' as eski from talep "
                 "where sahip = %s and proje = %s and silinme is null order by guncelleme desc", kisi, proje)


def yaz(g: Arac, talep_id: int, kisi: str, metin: str, izleme: str = "") -> dict[str, Any]:
    """Kişinin mesajını kaydeder, ajanın yanıtını alır ve özeti günceller."""
    if not bul(talep_id, kisi):
        raise flow.AkisHatasi("Bu talep bulunamadı.")
    calistir("insert into talep_mesaj (talep, kim, metin) values (%s, 'kisi', %s)", talep_id, metin.strip())
    return yanitla(g, talep_id, kisi, izleme)


def yanit_bekliyor(talep_id: int) -> bool:
    """Son mesaj kişinin ve ajan ona yanıt verememiş."""
    son = tek("select kim from talep_mesaj where talep = %s order by id desc limit 1", talep_id)
    return bool(son and son["kim"] == "kisi")


def yanitla(g: Arac, talep_id: int, kisi: str, izleme: str = "") -> dict[str, Any]:
    """Kaydedilmiş son mesaja ajanın yanıtını alır. Model yanıt veremezse mesaj yerinde kalır; kişi yeniden yazmadan tekrar denenir."""
    t = bul(talep_id, kisi)
    if not t:
        raise flow.AkisHatasi("Bu talep bulunamadı.")
    gecmis = [{"role": "user" if m["kim"] == "kisi" else "assistant", "content": m["metin"]} for m in mesajlar(talep_id)]
    if not gecmis or gecmis[-1]["role"] != "user":
        return {}
    birlesik: list[dict[str, str]] = []  # art arda gelen aynı taraf mesajları tek mesaj olur; sağlayıcılar sırayla konuşma bekler
    for m in gecmis:
        if birlesik and birlesik[-1]["role"] == m["role"]:
            birlesik[-1] = {"role": m["role"], "content": birlesik[-1]["content"] + "\n\n" + m["content"]}
        else:
            birlesik.append(m)
    ilk, metin = len(gecmis) == 1, gecmis[-1]["content"]
    try:
        kutu = araclar.Kutu(g, t["proje"], kisi, bildir=ilerleme.kaydedici(kisi, izleme))
        ham = llm.sor_aracli(SISTEM + kurallar.istem(t["proje"], "spec") + "\n\n" + baglam(g, t["proje"], t["kayit"]), birlesik, araclar.TANIMLAR, kutu.calistir, dusunce=kutu.dusunce,
                             akis=(lambda tur, m: kutu.bildir("akis", ilerleme.kismi_alan(m)) if tur == "metin" else kutu.bildir("dusunce_akis", m)) if izleme else None, adim="talep", kisi=kisi, proje=t["proje"],
                             kayit=t["kayit"], azami=8000, model=modeller.sec("analiz", t.get("modeller"), t["proje"]))
    except (llm.ModelHatasi, httpx.HTTPError) as e:
        print(f"[talep {talep_id}] model hatası: {e}", flush=True)
        raise flow.AkisHatasi("Ajan şu anda yanıt veremedi. Mesajınız kaydedildi; yeniden yazmanıza gerek yok.") from e
    try:
        d = llm.json_cikar(ham)
    except llm.ModelHatasi:
        if not ham.strip():
            raise flow.AkisHatasi("Ajan şu anda yanıt veremedi. Mesajınız kaydedildi; yeniden yazmanıza gerek yok.")
        d = {"yanit": ham.strip(), "hazir": bool((t["ozet"] or {}).get("hazir"))}  # model biçime uymadı ama yanıt verdi: yanıt gösterilir, özet olduğu gibi kalır
    yanit = str(d.get("yanit") or "").strip() or "Talebinizi biraz daha ayrıntılandırabilir misiniz?"
    calistir("insert into talep_mesaj (talep, kim, metin, izler) values (%s, 'ajan', %s, %s)", talep_id, yanit, Jsonb(kutu.izler))
    ad = t["ad"]
    if not t["kayit"] and (ilk or ad == "Yeni talep"):
        # Taslağın adı bir kez konur ve sabit kalır. Her yanıtta yeniden adlandırılınca listede bir taslak kaybolmuş,
        # yerine başka biri gelmiş gibi görünüyordu.
        ad = str(d.get("ad") or "").strip()[:60] or (metin.strip()[:40] + "…" if len(metin) > 42 else metin.strip()) or ad
    ozet = {**(t["ozet"] or {}), **{k: v for k, v in (d.get("ozet") or {}).items() if isinstance(v, str) and v.strip()}}
    ozet["hazir"] = bool(d.get("hazir"))
    secili = t["kod_tabanlari"] or {}
    if not (isinstance(secili, dict) and secili.get("elle")):
        etkin = {k.ad for k in g.kod_tabanlari(t["proje"])} - {r["ad"] for r in sorgu("select ad from kod_tabani where proje = %s and eski", t["proje"])}
        secili = {"elle": False, "liste": [x for x in (d.get("kod_tabanlari") or []) if x in etkin]}
    calistir("update talep set ad = %s, ozet = %s, kod_tabanlari = %s, guncelleme = now() where id = %s", ad, Jsonb(ozet), Jsonb(secili), talep_id)
    return d


def kod_tabani_sec(talep_id: int, kisi: str, liste_: list[str]) -> None:
    calistir("update talep set kod_tabanlari = %s, guncelleme = now() where id = %s and sahip = %s", Jsonb({"elle": True, "liste": liste_}), talep_id, kisi)


def model_sec(talep_id: int, kisi: str, secim: dict[str, str]) -> None:
    """Talebi anlatan kişinin bu talep için seçtiği modeller; seçilmeyen rol projenin varsayılanında kalır."""
    if secim:
        calistir("update talep set modeller = modeller || %s where id = %s and sahip = %s", Jsonb(secim), talep_id, kisi)


def secili_kod_tabanlari(t: dict) -> list[str]:
    kt = t.get("kod_tabanlari") or {}
    return list(kt.get("liste", [])) if isinstance(kt, dict) else []


def kaydet(g: Arac, talep_id: int, kisi: str) -> str:
    """Kişisel alandan ortak alana geçiş: iş aracında kayıt açar ya da günceller."""
    t = bul(talep_id, kisi)
    if not t:
        raise flow.AkisHatasi("Bu talep bulunamadı.")
    if not mesajlar(talep_id):
        raise flow.AkisHatasi("Lütfen önce talebinizi bir iki cümleyle açıklayınız.")
    o = t["ozet"] or {}
    govde = "\n".join([
        f"**Sorun.** {o.get('sorun') or 'Konuşmada belirtilmedi.'}", "", f"**Kapsam.** {o.get('kapsam') or 'Konuşmada belirtilmedi.'}", "",
        f"**Kapsam dışı.** {o.get('kapsam_disi') or 'Belirtilmedi.'}", "", f"**Bilinmeyen.** {o.get('bilinmeyen') or 'Yok.'}", "",
        f"Talebi {kisi} Rota üzerinden kaydetti.",
    ])
    repolar = secili_kod_tabanlari(t)
    if t["kayit"]:
        g.kayit_guncelle(t["kayit"], govde=govde)
        st = flow.oku(g, t["kayit"])
        if st.get("adim") == "talep_geri":
            flow.talebe_devam(g, t["kayit"], kisi, repolar, t.get("modeller"))
        elif not st.get("adim"):
            st = {"proje": t["proje"], "isteyen": kisi, "talep": talep_id, "kod_tabanlari": repolar, "dal": f"ajan/{t['kayit'].lower()}",
                  "sorular": [], "deneme": {"kod": 0, "uat": 0}, "kanit": {}, "gecmis": [], "modeller": t.get("modeller") or {}}
            flow.gec(g, t["kayit"], st, "spec_yaz", kisi, "Var olan kaydı Rota'ya aldı")
            from . import queue
            queue.ekle("spec_yaz", {"anahtar": t["kayit"]}, anahtar=f"spec:{t['kayit']}")
        else:
            raise flow.AkisHatasi("Bu kayıt şu an başka bir adımda, talep sahibinde değil.")
        anahtar = t["kayit"]
    else:
        anahtar = flow.baslat(g, t["proje"], t["ad"], govde, kisi, talep_id, repolar, t.get("modeller"))
        baslik = g.kayit(anahtar).baslik
        calistir("update talep set kayit = %s, ad = %s, guncelleme = now() where id = %s", anahtar, f"{anahtar} {baslik}", talep_id)
    for ad in repolar:
        calistir("insert into kod_tabani (proje, ad, hatirla) values (%s, %s, true) on conflict (proje, ad) do update set hatirla = true", t["proje"], ad)
    denetle(kisi, "talep_kaydet", anahtar, talep=talep_id)
    return anahtar


def sil(talep_id: int, kisi: str) -> None:
    calistir("update talep set silinme = now() where id = %s and sahip = %s", talep_id, kisi)
