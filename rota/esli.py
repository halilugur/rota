"""Ajanla denetimli geliştirme: devralan mühendis düzenleme ekranında ajanla konuşur.

Ajan dalı okur ve değişiklik önerir; hiçbir dosyaya kendisi yazmaz. Her öneri mühendise eski ve yeni haliyle gösterilir,
mühendis onaylarsa değişiklik dala mühendisin adıyla commit olur.
"""
from __future__ import annotations

import difflib
import re
from typing import Any

import httpx

from . import araclar, flow, ilerleme, llm, modeller
from . import kurallar
from .adapters.base import Arac
from .db import Jsonb, calistir, denetle, sorgu, tek

SISTEM = """Sen Rota'nın kod ajanısın. Bir mühendis bu işi devraldı ve işin dalını seninle birlikte düzeltiyor. Kumanda onda.
- Dalı okuyabilirsin: dosyaları listele, kodda ara, dosya oku. Bir şey söylemeden önce ilgili dosyayı oku; tahmin yürütme.
- Hiçbir dosyayı sen değiştiremezsin. Değişiklik gerekiyorsa degisiklik_oner aracını kullan; mühendis her öneriyi görür ve onaylarsa dala işlenir.
- Yalnızca istenen yeri değiştir. İstenmeyen yeniden düzenleme, yeniden adlandırma ya da biçim değişikliği önerme.
- Üretim kodunu değiştiren bir öneri testleri etkiliyorsa ilgili testi de öner.
- Mühendis bir soru soruyorsa (bu ne yapıyor, neden böyle) değişiklik önermeden yanıtla.
- Kısa yaz. Ne önerdiğini ve nedenini bir iki cümleyle söyle; kodu yanıtta tekrar etme, öneride zaten görünüyor. Düz yazı ya da Markdown kullanabilirsin.
- Mühendisin mesajında @ ile andığı dosyalar ve seçtiği satırlar mesajın altında sana verilir.
- Kişiye adıyla hitap etme. Kurumsal, nazik ve ölçülü bir dil kullan; her zaman "siz" diye hitap et, "sen" deme. Espri ve günlük konuşma ifadeleri kullanma; emir kipiyle konuşma."""

_ANMA = re.compile(r"(?<![\w@])@([\w./\-]+?\.[\w]+|[\w./\-]+/)(?::(\d+)(?:-(\d+))?)?(?![\w/])")


def mesajlar(kayit: str, kisi: str) -> list[dict]:
    return sorgu("select id, kim, metin, izler from duzenleme_mesaj where kayit = %s and kisi = %s order by id", kayit, kisi)


def anilanlar(metin: str, dosyalar: dict[str, str]) -> list[tuple[str, int, int]]:
    """Mesajdaki @yol ve @yol:10-20 anmaları. Yalnızca dalda var olan dosyalar sayılır."""
    bulunan = []
    for m in _ANMA.finditer(metin):
        yol = m.group(1).strip("/")
        if yol in dosyalar:
            bas = int(m.group(2) or 0)
            bulunan.append((yol, bas, int(m.group(3) or bas)))
    return bulunan


def _ekler(metin: str, dosyalar: dict[str, str]) -> str:
    parcalar = []
    for yol, bas, son in anilanlar(metin, dosyalar)[:6]:
        satirlar = dosyalar[yol].splitlines()
        if bas:
            secim = "\n".join(f"{i}\t{s}" for i, s in enumerate(satirlar[bas - 1:son], bas))
            parcalar.append(f"[{yol}, {bas}-{son}. satırlar]\n{secim}")
        else:
            parcalar.append(f"[{yol}, {len(satirlar)} satır]\n" + "\n".join(f"{i}\t{s}" for i, s in enumerate(satirlar[:400], 1)))
    return ("\n\n--- Mühendisin andığı yerler ---\n" + "\n\n".join(parcalar)) if parcalar else ""


def yaz(g: Arac, anahtar: str, kisi: str, st: dict[str, Any], kod_tabani: str, metin: str, acik_dosya: str = "", model: str = "", izleme: str = "") -> None:
    """Mühendisin mesajını kaydeder ve ajanın yanıtını (önerileriyle birlikte) alır."""
    calistir("insert into duzenleme_mesaj (kayit, kisi, kim, metin) values (%s, %s, 'kisi', %s)", anahtar, kisi, metin.strip())
    yanitla(g, anahtar, kisi, st, kod_tabani, acik_dosya, model, izleme)


def yanit_bekliyor(kayit: str, kisi: str) -> bool:
    son = tek("select kim from duzenleme_mesaj where kayit = %s and kisi = %s order by id desc limit 1", kayit, kisi)
    return bool(son and son["kim"] == "kisi")


def yanitla(g: Arac, anahtar: str, kisi: str, st: dict[str, Any], kod_tabani: str, acik_dosya: str = "", model: str = "", izleme: str = "") -> None:
    dosyalar = g.dosyalar(st["proje"], kod_tabani, st["dal"])
    konusma: list[dict[str, str]] = []
    for m in mesajlar(anahtar, kisi):
        rol = "user" if m["kim"] == "kisi" else "assistant"
        icerik = m["metin"]
        if rol == "assistant":  # ajan önceki önerilerinin akıbetini bilsin
            for i in m["izler"] or []:
                if i.get("tur") == "degisiklik":
                    icerik += f"\n[{i['yol']} için önerim: {dict(bekliyor='mühendis henüz karar vermedi', uygulandi='mühendis onayladı, dala işlendi', reddedildi='mühendis reddetti').get(i.get('durum'), '')}]"
        if konusma and konusma[-1]["role"] == rol:
            konusma[-1]["content"] += "\n\n" + icerik
        else:
            konusma.append({"role": rol, "content": icerik})
    if not konusma or konusma[-1]["role"] != "user":
        return
    konusma[-1]["content"] += _ekler(konusma[-1]["content"], dosyalar)
    k = g.kayit(anahtar)
    spec = (g.sayfa_oku(st["proje"], st["spec_sayfa"]) or "")[:5000] if st.get("spec_sayfa") else ""
    baglam = "\n".join([f"İş: {anahtar} {k.baslik}", f"Kod tabanı: {kod_tabani}", f"Dal: {st['dal']}", f"Mühendisin açık tuttuğu dosya: {acik_dosya or 'yok'}", "", "Spec:", spec or "(yok)"])
    kutu = araclar.Kutu(g, st["proje"], kisi, dal=st["dal"], bildir=ilerleme.kaydedici(kisi, izleme))
    try:
        yanit = llm.sor_aracli(SISTEM + kurallar.istem(st["proje"], "kod") + "\n\n" + baglam, konusma, araclar.KOD_ARACLARI, kutu.calistir, dusunce=kutu.dusunce,
                               akis=(lambda tur, m: kutu.bildir("akis" if tur == "metin" else "dusunce_akis", m)) if izleme else None, adim="esli", kisi=kisi, proje=st["proje"], kayit=anahtar,
                               azami=8000, model=modeller.sec("kod", {**(st.get("modeller") or {}), **({"kod": model} if model else {})}, st["proje"]), en_cok_tur=12)
    except (llm.ModelHatasi, httpx.HTTPError) as e:
        print(f"[esli {anahtar}] model hatası: {e}", flush=True)
        raise flow.AkisHatasi("Ajan şu anda yanıt veremedi. Mesajınız kaydedildi; yeniden yazmanıza gerek yok.") from e
    if not yanit.strip() and not kutu.izler:
        raise flow.AkisHatasi("Ajan şu anda yanıt veremedi. Mesajınız kaydedildi; yeniden yazmanıza gerek yok.")
    calistir("insert into duzenleme_mesaj (kayit, kisi, kim, metin, izler) values (%s, %s, 'ajan', %s, %s)", anahtar, kisi,
             yanit.strip() or "Önerilerim aşağıda yer almaktadır.", Jsonb(kutu.izler))


def karar(g: Arac, anahtar: str, kisi: str, st: dict[str, Any], mesaj_id: int, sira: int, uygula: bool) -> str:
    """Bir öneriyi dala işler ya da reddeder. İşlerken dosyanın önerinin yazıldığı andan beri değişmediğini yeniden denetler."""
    m = tek("select izler from duzenleme_mesaj where id = %s and kayit = %s and kisi = %s and kim = 'ajan'", mesaj_id, anahtar, kisi)
    izler = (m or {}).get("izler") or []
    if not (0 <= sira < len(izler)) or izler[sira].get("tur") != "degisiklik":
        raise flow.AkisHatasi("Bu öneri bulunamadı.")
    o = izler[sira]
    if o.get("durum") != "bekliyor":
        raise flow.AkisHatasi("Bu öneri için daha önce karar verilmiş.")
    if o["kod_tabani"] not in st["kod_tabanlari"]:
        raise flow.AkisHatasi("Bu kod tabanı bu işin parçası değil.")
    if uygula:
        simdiki = g.dosya_oku(st["proje"], o["kod_tabani"], o["yol"], st["dal"])
        if o["eski"]:
            if simdiki is None or simdiki.count(o["eski"]) != 1:
                raise flow.AkisHatasi("Dosya, öneri hazırlandıktan sonra değiştirilmiş; bu öneri artık uygulanamıyor. Ajandan yeni bir öneri isteyebilirsiniz.")
            yeni = simdiki.replace(o["eski"], o["yeni"])
        elif simdiki is not None:
            raise flow.AkisHatasi("Bu dosya artık var; öneri yeni dosya içindi.")
        else:
            yeni = o["yeni"]
        sha = g.dosya_yaz(st["proje"], o["kod_tabani"], st["dal"], o["yol"], yeni, (o.get("aciklama") or f"{o['yol']} düzeltildi") + f" ({anahtar}, ajan önerdi)")
        denetle(kisi, "oneri_uygula", anahtar, kod_tabani=o["kod_tabani"], yol=o["yol"], commit=sha[:12])
    else:
        denetle(kisi, "oneri_reddet", anahtar, kod_tabani=o["kod_tabani"], yol=o["yol"])
    izler[sira] = {**o, "durum": "uygulandi" if uygula else "reddedildi"}
    calistir("update duzenleme_mesaj set izler = %s where id = %s", Jsonb(izler), mesaj_id)
    return o["yol"]


def fark(eski: str, yeni: str) -> list[tuple[str, str]]:
    """Önerinin satır satır farkı: ('-', satır) çıkan, ('+', satır) giren, (' ', satır) değişmeyen."""
    if not eski:
        return [("+", s) for s in yeni.splitlines()]
    return [(s[0], s[2:]) for s in difflib.ndiff(eski.splitlines(), yeni.splitlines()) if s[0] in "+- "]
