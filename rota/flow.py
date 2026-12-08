"""Süreç: bir talebin adımları, geçişleri ve karar fişleri.

İşin durumu iş aracında durur (etiket ve Rota'nın yönettiği tek bir yorum). Buradaki her işlev
durumu araçtan okur, geçişi yapar ve geri yazar; Rota'da iş durumu saklanmaz.
"""
from __future__ import annotations

import re

from datetime import datetime, timedelta, timezone
from typing import Any

from . import config, queue
from .adapters.base import Arac
from .db import denetle, sorgu, tek

ETIKET = "rota"

# adım -> (görünen ad, sorumlu grubun bağlı olduğu adım; None ise ajan yürütür)
ADIMLAR: dict[str, tuple[str, str | None]] = {
    "spec_yaz": ("Spec yazılıyor", None),
    "acik_soru": ("Açık soru", "spec_onayi"),
    "spec_onayi": ("Spec onayı", "spec_onayi"),
    "talep_geri": ("Spec geri döndü", "talep"),
    "kod": ("Kod yazılıyor", None),
    "test": ("Test yazılıyor", None),
    "kod_onayi": ("Kod onayı", "kod_onayi"),
    "yardim": ("Ajan tamamlayamadı", "kod_onayi"),
    "release": ("UAT release", "release"),
    "uat": ("UAT testi", "uat"),
    "tamam": ("Tamamlandı", None),
}
RED_NEDENLERI = {"yapilmis": "Zaten yapılmış", "uygunsuz": "Uygun değil", "ayrintisiz": "Yeterince ayrıntılı değil"}


class AkisHatasi(RuntimeError):
    """Kullanıcıya gösterilebilecek, kurala dayalı bir ret."""


class Cakisma(AkisHatasi):
    """Onay verildi ama değişiklik ana dalla çakışıyor; iş ajana döndü."""


def simdi() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_gunu(bas: str, son: datetime | None = None) -> float:
    """İki an arasındaki iş günü sayısı (hafta sonları sayılmaz)."""
    a = datetime.fromisoformat(bas)
    b = son or datetime.now(timezone.utc)
    gun, t = 0.0, a
    while t < b:
        adim = min(timedelta(hours=1), b - t)
        if t.weekday() < 5:
            gun += adim.total_seconds() / 86400
        t += adim
    return gun


def bekleme_metni(bas: str) -> str:
    sn = (datetime.now(timezone.utc) - datetime.fromisoformat(bas)).total_seconds()
    if sn < 3600:
        return f"{max(1, int(sn // 60))} dakikadır"
    if sn < 86400:
        return f"{int(sn // 3600)} saattir"
    return f"{int(sn // 86400)} gündür"


# -- durum -------------------------------------------------------------------
def oku(g: Arac, anahtar: str) -> dict[str, Any]:
    return g.isaret_oku(anahtar)


def yaz(g: Arac, anahtar: str, st: dict[str, Any]) -> None:
    g.isaret_yaz(anahtar, st)
    g.etiketle(anahtar, [ETIKET, f"{ETIKET}:{st['adim']}"])


def gec(g: Arac, anahtar: str, st: dict[str, Any], adim: str, kim: str, ne: str) -> None:
    st["adim"] = adim
    st["adim_zamani"] = simdi()
    st.setdefault("gecmis", []).append({"zaman": simdi(), "kim": kim, "ne": ne})
    st.pop("hatirlatildi", None)
    st.pop("takildi", None)  # iş ilerledi; önceki takılma geçersiz
    yaz(g, anahtar, st)
    denetle(kim, "adim:" + adim, anahtar, ne=ne)
    if ADIMLAR[adim][1]:  # sıra bir insana geçti: grubuna haber ver
        queue.ekle("bildirim", {"anahtar": anahtar, "proje": st["proje"], "adim": adim}, anahtar=f"bildirim:{anahtar}:{adim}:{st['adim_zamani']}")


def grup_uyesi(proje: str, adim: str, kisi: str) -> bool:
    grup = ADIMLAR[adim][1]
    return bool(grup and tek("select 1 from grup_uye where proje = %s and adim = %s and kisi = %s", proje, grup, kisi))


def _yetki(st: dict, anahtar: str, kisi: str, *adimlar: str) -> None:
    if st.get("adim") not in adimlar:
        raise AkisHatasi("Bu iş artık bu adımda değil. Sayfayı yenileyerek güncel durumu görebilirsiniz.")
    if not grup_uyesi(st["proje"], st["adim"], kisi):
        raise AkisHatasi("Bu adım, üyesi olduğunuz bir gruba ait değil.")
    if st.get("devralan") and st["devralan"] != kisi:
        raise AkisHatasi("Bu iş, grubunuzdan başka bir kişi tarafından devralındı.")


def _tek_kisi_kontrol(st: dict, kisi: str) -> None:
    """Aynı kişi bir işin bütün insan adımlarını tek başına tamamlayamaz."""
    ayar = tek("select tek_kisi_yasak from proje_ayar where proje = %s", st["proje"])
    if ayar and not ayar["tek_kisi_yasak"]:
        return
    insanlar = {x["kim"] for x in st.get("gecmis", []) if x["kim"] != config.AGENT_USER}
    if insanlar == {kisi}:
        raise AkisHatasi("Bu işin önceki bütün adımları sizin tarafınızdan tamamlandı. Son adımın grubunuzdan başka bir kişi tarafından onaylanması gerekiyor.")


# -- takılma: ajan hiç çalışamadığında -----------------------------------------
# Kod ya da test başarısız olursa ajan yeniden dener, üç denemeden sonra iş mühendise gider (yardim adımı).
# Buradaki durum farklıdır: ajan işe hiç başlayamamıştır (model sağlayıcısına ulaşılamadı, ajan ortamı açılamadı, araç isteği reddetti).
# İşçi birkaç kez yeniden dener; yine olmazsa iş sessizce beklemesin diye işaretlenir ve proje yöneticisinin masasına düşer.
AJAN_ADIMLARI = ("spec_yaz", "kod", "test")
_GIZLI = (re.compile(r"://[^/@\s]+@"), re.compile(r"(?i)(bearer\s+|token[=:]\s*|glpat-|BBDC-|sk-)[A-Za-z0-9._~+/=-]{6,}"))


def hata_ozeti(hata: str) -> str:
    """Ekranda gösterilecek kısa hata: ilk satır, içindeki anahtarlar ve parolalar gizlenmiş."""
    t = " ".join(str(hata).strip().splitlines()[0].split()) if str(hata).strip() else "bilinmeyen hata"
    t = _GIZLI[0].sub("://***@", t)
    t = _GIZLI[1].sub(lambda m: m.group(1) + "***", t)
    return t[:300]


def olasi_neden(hata: str) -> str:
    """Teknik hatanın, yöneticinin anlayacağı dille en olası açıklaması."""
    h = hata.lower()
    if any(x in h for x in ("connecterror", "connection refused", "timeout", "timed out", "name or service not known", "connecttimeout", "readtimeout")):
        return "Model sağlayıcısına ya da araca bağlanılamadı; ağ ya da adres ayarı denetlenebilir."
    if any(x in h for x in ("-> 401", "-> 403", "unauthorized", "forbidden", "yetki")):
        return "Araç ya da model sağlayıcısı isteği yetkisiz buldu; ajanın erişim anahtarı ve proje yetkileri denetlenebilir."
    if any(x in h for x in ("-> 429", "rate limit", "quota", "kota", "1311")):
        return "Model sağlayıcısı kullanım sınırına takıldı; bir süre sonra yeniden denenebilir ya da başka bir model seçilebilir."
    if any(x in h for x in ("docker", "konteyner", "no such image", "ajan işi")):
        return "Ajanın çalışma ortamı başlatılamadı."
    if "spec boş" in h:
        return "Model geçerli bir spec üretmedi; yeniden denemek çoğu zaman yeterlidir."
    return "Neden kendiliğinden belirlenemedi; ayrıntı işçi günlüğünde yer alır."


def yonetici(proje: str) -> str | None:
    r = tek("select yonetici from proje_ayar where proje = %s", proje)
    return r["yonetici"] if r else None


def takilma_sorumlusu(st: dict[str, Any]) -> str | None:
    """Takılan işi yeniden başlatabilecek kişi: proje yöneticisi; yönetici atanmamışsa talebi açan kişi."""
    return yonetici(st["proje"]) or st.get("isteyen")


def takildi_isaretle(g: Arac, anahtar: str, hata: str) -> bool:
    """Ajan adımı çalıştırılamadı. İş aynı adımda kalır, ama takıldığı işaretlenir. Zaten ilerlemişse dokunulmaz."""
    st = oku(g, anahtar)
    if st.get("adim") not in AJAN_ADIMLARI or st.get("devralan") or st.get("takildi"):
        return False
    st["takildi"] = {"zaman": simdi(), "adim": st["adim"], "hata": hata_ozeti(hata)}
    st.setdefault("gecmis", []).append({"zaman": simdi(), "kim": config.AGENT_USER, "ne": "Ajan çalıştırılamadı, iş bekliyor"})
    yaz(g, anahtar, st)
    denetle(config.AGENT_USER, "takildi", anahtar, adim=st["adim"], hata=st["takildi"]["hata"])
    return True


def yeniden_dene(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    if not st.get("takildi"):
        raise AkisHatasi("Bu iş için yeniden başlatma gerekmiyor. Sayfayı yenileyerek güncel durumu görebilirsiniz.")
    if kisi != takilma_sorumlusu(st):
        raise AkisHatasi("Takılan bir işi yalnızca proje yöneticisi yeniden başlatabilir.")
    adim = st["adim"]
    st.pop("takildi", None)
    st["adim_zamani"] = simdi()
    st.setdefault("gecmis", []).append({"zaman": simdi(), "kim": kisi, "ne": "Ajanı yeniden başlattı"})
    yaz(g, anahtar, st)
    denetle(kisi, "yeniden_dene", anahtar, adim=adim)
    if adim == "spec_yaz":
        queue.ekle("spec_yaz", {"anahtar": anahtar}, anahtar=f"spec:{anahtar}")
    else:
        queue.ekle("ajan", {"anahtar": anahtar, "rol": adim}, anahtar=f"ajan:{anahtar}")


# -- geçişler ----------------------------------------------------------------
def baslat(g: Arac, proje: str, baslik: str, govde: str, kisi: str, talep_id: int, kod_tabanlari: list[str], modeller: dict | None = None) -> str:
    kayit = g.kayit_ac(proje, baslik, govde, [ETIKET])
    st = {"proje": proje, "isteyen": kisi, "talep": talep_id, "kod_tabanlari": kod_tabanlari, "dal": f"ajan/{kayit.anahtar.lower()}",
          "sorular": [], "deneme": {"kod": 0, "uat": 0}, "kanit": {}, "gecmis": [], "modeller": modeller or {}}
    gec(g, kayit.anahtar, st, "spec_yaz", kisi, "Talebi kaydetti")
    queue.ekle("spec_yaz", {"anahtar": kayit.anahtar}, anahtar=f"spec:{kayit.anahtar}")
    return kayit.anahtar


def talebe_devam(g: Arac, anahtar: str, kisi: str, kod_tabanlari: list[str], modeller: dict | None = None) -> None:
    st = oku(g, anahtar)
    if st.get("adim") != "talep_geri":
        raise AkisHatasi("Bu kayıt şu an talep sahibinde değil.")
    st["kod_tabanlari"] = kod_tabanlari or st.get("kod_tabanlari", [])
    st["sorular"] = []
    if modeller:
        st["modeller"] = {**st.get("modeller", {}), **modeller}
    gec(g, anahtar, st, "spec_yaz", kisi, "Talebi güncelledi")
    queue.ekle("spec_yaz", {"anahtar": anahtar}, anahtar=f"spec:{anahtar}")


def soru_cevapla(g: Arac, anahtar: str, kisi: str, cevaplar: list[str]) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "acik_soru")
    acik = [s for s in st["sorular"] if not s.get("cevap")]
    if len(cevaplar) != len(acik) or not all(c.strip() for c in cevaplar):
        raise AkisHatasi("Lütfen bütün soruları yanıtlayınız; boş bırakılan soru bulunuyor.")
    for s, c in zip(acik, cevaplar):
        s["cevap"], s["cevaplayan"] = c.strip(), kisi
    gec(g, anahtar, st, "spec_yaz", kisi, "Açık soruları cevapladı")
    queue.ekle("spec_yaz", {"anahtar": anahtar}, anahtar=f"spec:{anahtar}")


def spec_onayla(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "spec_onayi")
    if not st.get("kod_tabanlari"):
        raise AkisHatasi("Bu talep için kod tabanı seçilmemiş. Talep sahibinin bir kod tabanı seçmesi gerekiyor.")
    st["deneme"]["kod"] = 0
    st["not"] = ""
    gec(g, anahtar, st, "kod", kisi, "Spec'i onayladı")
    queue.ekle("ajan", {"anahtar": anahtar, "rol": "kod"}, anahtar=f"ajan:{anahtar}")


def spec_reddet(g: Arac, anahtar: str, kisi: str, neden: str, aciklama: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "spec_onayi", "acik_soru")
    if neden not in RED_NEDENLERI:
        raise AkisHatasi("Lütfen bir neden seçiniz.")
    st["red"] = {"neden": RED_NEDENLERI[neden], "aciklama": aciklama.strip(), "kim": kisi}
    gec(g, anahtar, st, "talep_geri", kisi, f"Spec'i geri gönderdi: {RED_NEDENLERI[neden]}")


def kod_onayla(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "kod_onayi")
    if any(k.get("pr") and not g.birlestirilebilir(st["proje"], kt, k["pr"]) for kt, k in st["kanit"].items()):
        # Ana dal bu arada değişmiş: hiçbir şey birleştirilmez, ajan dalı günceller ve iş yeniden onaya gelir.
        st["not"] = "Mühendis onay verdi ama dal ana dalla çakışıyor. Dalı ana dalla birleştir, çakışmaları çöz, davranışı değiştirme."
        st["deneme"]["kod"] = 0
        st["devralan"] = None
        gec(g, anahtar, st, "kod", kisi, "Onayladı, ama dal ana dalla çakıştığı için birleşmedi; ajan dalı güncelliyor")
        queue.ekle("ajan", {"anahtar": anahtar, "rol": "kod"}, anahtar=f"ajan:{anahtar}")
        raise Cakisma("Onayınız alındı, ancak değişiklik birleştirilemedi: inceleme sırasında ana dala başka bir iş girmiş ve bu değişiklikle çakışıyor. "
                      "İş ajana iletildi; dal güncellenip testler yeniden çalıştırıldıktan sonra tekrar onayınıza sunulacaktır.")
    for kt, k in st["kanit"].items():
        if k.get("pr"):
            g.birlestir(st["proje"], kt, k["pr"])  # merge insanın kendi yetkisiyle yapılır
    st["devralan"] = None
    gec(g, anahtar, st, "release", kisi, "Kodu onayladı, değişiklikler birleştirildi")


def kod_geri(g: Arac, anahtar: str, kisi: str, not_: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "kod_onayi")
    if st.get("devralan"):  # devralınmış iş nota bağlı geri gönderilmez; devralan kişi işi "Ajana geri ver" ile bırakır
        raise AkisHatasi("Bu iş şu anda devralınmış durumda. Devralan kişi düzeltmesini tamamlayıp işi ajana geri verdiğinde süreç devam eder.")
    if not not_.strip():
        raise AkisHatasi("Lütfen kısa bir açıklama yazınız; ajan düzeltilecek noktayı bu açıklamadan anlar.")
    for kt, k in st["kanit"].items():
        if k.get("pr"):
            g.degisiklik_yorum(st["proje"], kt, k["pr"], f"Geri gönderildi ({kisi}): {not_.strip()}")
    st["not"] = not_.strip()
    st["deneme"]["kod"] = 0
    gec(g, anahtar, st, "kod", kisi, "Kodu ajana geri gönderdi")
    queue.ekle("ajan", {"anahtar": anahtar, "rol": "kod"}, anahtar=f"ajan:{anahtar}")


def devral(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "kod_onayi", "yardim")
    st["devralan"], st["devralma_zamani"] = kisi, simdi()
    st.setdefault("gecmis", []).append({"zaman": simdi(), "kim": kisi, "ne": "İşi devraldı"})
    yaz(g, anahtar, st)
    denetle(kisi, "devral", anahtar)


def geri_ver(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    if st.get("devralan") != kisi:
        raise AkisHatasi("Bu iş sizin üzerinizde değil.")
    st["devralan"] = None
    onceki = (st.get("not") or "").strip()  # devralmadan önce ajana bırakılmış bir not varsa kaybolmaz
    st["not"] = "Bir mühendis dalda elle değişiklik yaptı. Onun yazdığı satırlara dokunma." + (f"\n\nAyrıca: {onceki}" if onceki and "elle değişiklik yaptı" not in onceki else "")
    gec(g, anahtar, st, "test", kisi, "İşi ajana geri verdi")
    queue.ekle("ajan", {"anahtar": anahtar, "rol": "test"}, anahtar=f"ajan:{anahtar}")


def release_al(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "release")
    tur = st["deneme"].get("uat", 0) + 1
    st["release"] = {}
    for kt in st["kod_tabanlari"]:
        st["release"][kt] = g.release_al(st["proje"], kt, f"{anahtar.lower()}-uat{tur}", f"{anahtar} için UAT release")
    gec(g, anahtar, st, "uat", kisi, "UAT release aldı")


def uat_gecti(g: Arac, anahtar: str, kisi: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "uat")
    _tek_kisi_kontrol(st, kisi)
    gec(g, anahtar, st, "tamam", kisi, "UAT testini geçirdi")
    g.kayit_guncelle(anahtar, acik=False)


def uat_hata(g: Arac, anahtar: str, kisi: str, not_: str) -> None:
    st = oku(g, anahtar)
    _yetki(st, anahtar, kisi, "uat")
    if not not_.strip():
        raise AkisHatasi("Lütfen tespit ettiğiniz hatayı kısaca yazınız.")
    st["deneme"]["uat"] = st["deneme"].get("uat", 0) + 1
    tur = st["deneme"]["uat"]
    st["not"] = f"UAT'ta bulunan hata ({tur}. tur): {not_.strip()}"
    st["dal"] = f"ajan/{anahtar.lower()}-uat{tur}"
    st["kanit"] = {}
    st["deneme"]["kod"] = 0
    if tur > config.MAX_UAT_ROUNDS:
        gec(g, anahtar, st, "yardim", kisi, f"UAT'ta {tur}. kez hata bulundu, iş mühendise geçti")
        return
    gec(g, anahtar, st, "kod", kisi, f"UAT'ta hata buldu ({tur}. tur)")
    queue.ekle("ajan", {"anahtar": anahtar, "rol": "kod"}, anahtar=f"ajan:{anahtar}")


# -- karar fişi --------------------------------------------------------------
def harcama(anahtar: str) -> int:
    r = tek("select coalesce(sum(girdi + cikti), 0) as t from harcama where kayit = %s", anahtar)
    return int(r["t"]) if r else 0


def sayi(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} milyon".replace(".", ",")
    return f"{n / 1000:.0f} bin" if n >= 1000 else str(n)


def sade(metin: str, azami: int = 280) -> str:
    """Ajanın özetini fişe sığacak hale getirir: biçim işaretlerini atar, cümle sınırında keser."""
    import re

    t = re.sub(r"[*`#>]+", "", metin or "")
    t = re.sub(r"(?i)\bözet\s*:\s*", "", t)
    t = re.sub(r"\s*\n\s*[-•]\s*", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= azami:
        return t
    kesik = t[:azami]
    son = max(kesik.rfind(". "), kesik.rfind("; "))
    return (kesik[:son + 1] if son > 80 else kesik.rsplit(" ", 1)[0] + "…").strip()


def uygulanan_kurallar(st: dict[str, Any]) -> list[str]:
    """Bu adımın işinde ajana verilen takım kuralları: spec adımlarında spec kuralları, sonrasında kod kuralları."""
    alan = "spec" if st.get("adim") in ("spec_yaz", "acik_soru", "spec_onayi", "talep_geri") else "kod"
    return list((st.get("kurallar") or {}).get(alan) or [])


def fis(anahtar: str, baslik: str, st: dict[str, Any], kisi: str) -> dict[str, Any]:
    """Bir işin şu anki adımı için karar fişini üretir."""
    adim = st["adim"]
    f: dict[str, Any] = {
        "anahtar": anahtar, "baslik": baslik, "proje": st["proje"], "adim": adim, "adim_adi": ADIMLAR[adim][0],
        "bekliyor": bekleme_metni(st.get("adim_zamani") or simdi()), "zaman": st.get("adim_zamani") or simdi(), "token": sayi(harcama(anahtar)),
        "kanit": [], "eylemler": [], "sorular": [], "devralan": st.get("devralan"), "dal": st.get("dal", ""),
        "kod_tabanlari": st.get("kod_tabanlari", []), "spec_url": st.get("spec_url", ""), "devreden": "Ajan",
    }
    if st.get("takildi"):
        t = st["takildi"]
        f.update(adim_adi="Ajan çalıştırılamadı", devreden={"spec_yaz": "Spec ajanı", "kod": "Kod ajanı", "test": "Test ajanı"}.get(adim, "Ajan"),
                 ozet=f"Ajan bu adımda işe başlayamadı ve birkaç denemeden sonra durdu. İş \"{ADIMLAR[adim][0]}\" adımında bekliyor; şu ana kadar yapılanlar yerinde duruyor.",
                 sonrasi="Yeniden başlatmanız halinde ajan aynı adımı baştan dener. Hata sürüyorsa önce nedenin giderilmesi gerekir.",
                 eylemler=[("yeniden_dene", "Yeniden dene", "ink")])
        f["kanit"] = [("Bekleyen adım", ADIMLAR[adim][0]), ("Olası neden", olasi_neden(t.get("hata", ""))), ("Hata", t.get("hata", "")), ("Durduğu zaman", (t.get("zaman") or "")[:16].replace("T", " "))]
        return f
    if st.get("devralan") == kisi:
        f.update(ozet="İş sizin üzerinizde; ajan bu işte beklemede. Değişikliklerinizi tamamladıktan sonra işi ajana geri verebilirsiniz; testler yeniden çalıştırılır.",
                 sonrasi=f"İş {config.TAKEOVER_IDLE_DAYS} iş günü işlem görmezse grubunuzun havuzuna döner.",
                 eylemler=[("geri_ver", "Ajana geri ver", "ink")])
        f["kanit"] = [("Dal", st.get("dal", "")), ("Kod tabanı", ", ".join(st.get("kod_tabanlari", [])))]
        return f
    if adim == "acik_soru":
        f["sorular"] = [s["soru"] for s in st["sorular"] if not s.get("cevap")]
        f.update(devreden="Spec ajanı", ozet="Spec taslağı hazırlandı. Aşağıdaki noktalar belirlenemediği için görüşünüze sunulmuştur.",
                 sonrasi="Yanıtlarınız spec'e işlenir; ardından spec onayınıza sunulur.", eylemler=[("soru_cevapla", "Yanıtları gönder", "ink")])
    elif adim == "spec_onayi":
        varsayim = st.get("spec_varsayim", 0)
        f.update(devreden="Spec ajanı", ozet="Spec şirket standardına göre yazıldı. Varsayımlar sayfada işaretli.",
                 sonrasi="Onaylamanız halinde kodlama başlar. Geri göndermeniz halinde talep, belirttiğiniz nedenle birlikte talep sahibine döner.", eylemler=[("spec_onayla", "Onayla", "ink"), ("spec_reddet", "Geri gönder", "link")])
        f["kanit"] = [("Madde", str(st.get("spec_madde", 0))), ("Varsayım", f"{varsayim}, işaretli"),
                      ("Cevaplanan soru", str(sum(1 for s in st["sorular"] if s.get("cevap")))), ("Kod tabanı", ", ".join(st.get("kod_tabanlari", [])) or "Seçilmedi")]
    elif adim == "talep_geri":
        red = st.get("red", {})
        f.update(devreden="Analist grubu", ozet=f"{red.get('kim', 'Analist')} spec'i geri gönderdi. {red.get('aciklama', '')}".strip(),
                 sonrasi="Görüşmeye devam etmeniz halinde ajan eksik noktayı sorar, spec güncellenir ve analiste yeniden iletilir.",
                 eylemler=[("talebe_git", "Görüşmeye devam et", "ink")])
        f["kanit"] = [("Neden", red.get("neden", ""))]
    elif adim == "kod_onayi":
        ozetler = [k.get("ozet", "") for k in st["kanit"].values() if k.get("ozet")]
        f.update(devreden="Kod ajanı, test ajanı", ozet=sade(ozetler[0]) if ozetler else "Kod ve testler hazır.",
                 sonrasi="Onaylamanız halinde değişiklikler ana dala birleştirilir ve iş tech lead'e geçer. Düzeltmeyi kendiniz yapmak isterseniz ajan durur ve dal size devredilir. Geri göndermeniz halinde ajan, notunuza göre düzeltme yapar.",
                 eylemler=[("kod_onayla", "Onayla", "ink"), ("devral", "İşi devral", "card"), ("kod_geri", "Geri gönder", "link")])
        for kt, k in st["kanit"].items():
            t = k.get("test", {})
            f["kanit"] += [(f"{kt}: testler", f"{t.get('gecti', 0)} geçti, {t.get('kaldi', 0)} kaldı"),
                           (f"{kt}: değişiklik", f"{k.get('dosya', 0)} dosya, {k.get('eklenen', 0)} satır eklendi"),
                           (f"{kt}: PR", f"#{k.get('pr', '?')}")]
        f["pr_url"] = next((k.get("pr_url") for k in st["kanit"].values() if k.get("pr_url")), "")
    elif adim == "yardim":
        f.update(devreden="Kod ajanı", ozet=f"Ajan bu işi {config.MAX_AGENT_TRIES} denemede tamamlayamadı ve durdu. Yaptığı değişiklikler dalda duruyor.",
                 sonrasi="Devralmanız halinde ajan bu işte durur ve dal size devredilir.", eylemler=[("devral", "İşi devral", "ink")])
        f["kanit"] = [(f"{i + 1}. deneme", h[:80]) for i, h in enumerate(st.get("hatalar", [])[-3:])] + [("Dal", st.get("dal", ""))]
    elif adim == "release":
        f.update(devreden="Mühendis grubu", ozet="Kod onaylandı ve ana dala birleşti.",
                 sonrasi="Release almanız halinde UAT dağıtımı başlar ve iş test grubuna iletilir.", eylemler=[("release_al", "Release al", "ink")])
        f["kanit"] = [("Kod onayı", next((x["kim"] for x in reversed(st.get("gecmis", [])) if x["ne"].startswith("Kodu onayladı")), "")),
                      ("Kod tabanı", ", ".join(st.get("kod_tabanlari", [])))]
    elif adim == "uat":
        f.update(devreden="Tech lead grubu", ozet="Release alındı. Değişikliği UAT ortamında test edebilirsiniz.",
                 sonrasi="Testin başarılı olduğunu bildirmeniz halinde iş tamamlanır. Hata bildirmeniz halinde iş önce ajana döner.",
                 eylemler=[("uat_gecti", "Testi onayla", "ink"), ("uat_hata", "Hata bildir", "link")])
        f["kanit"] = [("UAT turu", str(st["deneme"].get("uat", 0) + 1))] + [(kt, "release alındı") for kt in st.get("release", {})]
    return f


DURAKLAR = [("Talep", "talep"), ("Spec", None), ("Spec onayı", "spec_onayi"), ("Kod", None), ("Test", None),
            ("Kod onayı", "kod_onayi"), ("UAT release", "release"), ("UAT testi", "uat")]
DURAK_SIRASI = {"talep_geri": 0, "spec_yaz": 1, "acik_soru": 2, "spec_onayi": 2, "kod": 3, "test": 4, "kod_onayi": 5, "yardim": 5, "release": 6, "uat": 7, "tamam": 8}
DURAK_AJANI = {1: "Spec ajanı", 3: "Kod ajanı", 4: "Test ajanı"}


def testleri_sadelestir(t: dict[str, Any], yalniz_kalan: bool = False) -> dict[str, Any]:
    """Çalıştırıcının test ayrıntısını iş durumunda saklanacak kadar küçültür (durum, araçta tek bir yorumda durur)."""
    def kisa(k: dict) -> dict:
        c = {"ad": str(k.get("ad", ""))[:120], "dosya": str(k.get("dosya", ""))[:160], "durum": k.get("durum", "")}
        if k.get("maddeler"):
            c["maddeler"] = [int(x) for x in k["maddeler"]][:8]
        if k.get("hata"):
            c["hata"] = str(k["hata"])[-500:]
        return c
    yeni = [kisa(k) for k in t.get("yeni") or []]
    if yalniz_kalan:
        yeni = [k for k in yeni if k["durum"] == "kaldi"]
    return {"yeni": yeni[:120], "yeni_toplam": int(t.get("yeni_toplam") or len(yeni)), "kalan": [kisa(k) for k in (t.get("kalan") or [])][:20],
            "kalan_toplam": int(t.get("kalan_toplam") or 0), "toplam": int(t.get("toplam") or 0)}


_MADDE = re.compile(r"^\s{0,3}(\d+)[.)]\s+(.+)$")


def spec_maddeleri(spec: str) -> list[dict[str, Any]]:
    """Spec'in "Gereksinimler" bölümündeki numaralı maddeler: numara, metin, varsayım mı."""
    maddeler, icinde = [], False
    for satir in (spec or "").splitlines():
        if satir.lstrip().startswith("#"):
            icinde = "gereksinim" in satir.lower()
            continue
        m = _MADDE.match(satir) if icinde else None
        if m:
            metin = re.sub(r"\s*\((Biliniyor|Varsayım)[^)]*\)\s*$", "", m.group(2)).strip()
            maddeler.append({"no": int(m.group(1)), "metin": metin[:220], "varsayim": "(Varsayım" in m.group(2)})
    return maddeler


def test_dokumu(st: dict[str, Any], spec: str) -> list[dict[str, Any]]:
    """Kod onayında gösterilecek test dökümü, kod tabanı başına: spec maddesi başına testler, maddeye bağlanmamış yeni testler, kalanlar.
    Madde eşleştirmesi test ajanının beyanıdır; geçti ya da kaldı bilgisi çalıştırıcının ölçümüdür."""
    maddeler = spec_maddeleri(spec)
    dokum = []
    for kt, k in (st.get("kanit") or {}).items():
        t = k.get("testler") if isinstance(k, dict) else None
        if not t or not (t.get("yeni") or t.get("kalan")):
            continue
        yeni = t.get("yeni") or []
        satirlar = [{**m, "testler": [x for x in yeni if m["no"] in (x.get("maddeler") or [])]} for m in maddeler]
        bilinen = {m["no"] for m in maddeler}
        dokum.append({"kod_tabani": kt, "maddeler": satirlar, "karsiliksiz": sum(1 for m in satirlar if not m["testler"]),
                      "bagsiz": [x for x in yeni if not set(x.get("maddeler") or []) & bilinen], "kalan": t.get("kalan") or [],
                      "yeni_toplam": t.get("yeni_toplam", len(yeni)), "gosterilen": len(yeni), "kalan_toplam": t.get("kalan_toplam", 0), "toplam": t.get("toplam", 0),
                      "gecen_yeni": sum(1 for x in yeni if x.get("durum") == "gecti")})
    return dokum


def ilgili(st: dict[str, Any], kisi: str) -> bool:
    """Bu iş kişiyi ilgilendiriyor mu: kendi talebi, devraldığı, üzerinde bir adım attığı ya da grubunun durağına gelmiş (veya oradan geçmiş) bir iş.
    Henüz grubunun durağına ulaşmamış işler, örneğin mühendis için spec'i onaylanmamış bir talep, ilgili sayılmaz."""
    if st.get("takildi") and takilma_sorumlusu(st) == kisi:
        return True
    if kisi in (st.get("isteyen"), st.get("devralan")) or any(x.get("kim") == kisi for x in st.get("gecmis", [])):
        return True
    gruplarim = {r["adim"] for r in sorgu("select adim from grup_uye where proje = %s and kisi = %s", st["proje"], kisi)}
    duraklarim = [i for i, (_, grup) in enumerate(DURAKLAR) if grup in gruplarim]
    return bool(duraklarim) and DURAK_SIRASI.get(st.get("adim", ""), 0) >= min(duraklarim)


def yol(st: dict[str, Any]) -> list[dict[str, str]]:
    """İşin baştan sona durakları: hangisi bitti, hangisinde, hangisi önde."""
    su_an = DURAK_SIRASI.get(st.get("adim", ""), 0)
    sonuc = []
    for i, (ad, grup) in enumerate(DURAKLAR):
        r = tek("select ad from grup where proje = %s and adim = %s", st["proje"], grup) if grup else None
        sonuc.append({"ad": ad, "kim": r["ad"] if r else DURAK_AJANI.get(i, grup or ""), "hal": "bitti" if i < su_an else ("simdi" if i == su_an else "onde")})
    return sonuc


def durum_cumlesi(st: dict[str, Any], devralan_adi: str = "") -> str:
    """İşin şu an nerede olduğunu ve sırada ne olduğunu tek cümleyle söyler."""
    adim, p = st.get("adim", ""), st["proje"]
    if st.get("takildi"):
        return "Ajan bu adımda çalıştırılamadı ve iş bekliyor. Proje yöneticisi nedeni giderdikten sonra yeniden başlatabilir."
    if st.get("devralan"):
        return f"{devralan_adi or 'Bir mühendis'} işi devraldı ve düzeltmeyi kendisi yapıyor. Tamamlandığında iş ajana geri verilir ve testler yeniden çalıştırılır."
    return {
        "spec_yaz": f"Spec ajanı spec'i hazırlıyor. Tamamlandığında {grup_adi(p, 'spec_onayi')} tarafından incelenecek.",
        "acik_soru": f"Spec ajanının belirleyemediği noktalar bulunuyor. {grup_adi(p, 'acik_soru')} yanıtladığında spec tamamlanır.",
        "spec_onayi": f"Spec hazır; {grup_adi(p, 'spec_onayi')} onayı bekleniyor. Onaylandığında kodlama başlar.",
        "talep_geri": "Spec talep sahibine iade edildi. Görüşme sürdürüldüğünde yeniden hazırlanır.",
        "kod": "Kod ajanı kodu hazırlıyor. Ardından test ajanı testleri yazacak.",
        "test": f"Test ajanı testleri yazıp çalıştırıyor. Testler başarılı olursa iş {grup_adi(p, 'kod_onayi')} onayına sunulur.",
        "kod_onayi": f"Kod ve testler hazır; {grup_adi(p, 'kod_onayi')} onayı bekleniyor. Onaylandığında ana dala birleştirilir.",
        "yardim": f"Ajan bu işi tamamlayamadı. {grup_adi(p, 'yardim')} üyelerinden birinin işi devralması gerekiyor.",
        "release": f"Kod ana dalda. {grup_adi(p, 'release')} UAT release aldığında iş teste geçer.",
        "uat": f"İş UAT ortamında; {grup_adi(p, 'uat')} tarafından test ediliyor. Test başarılı olursa iş tamamlanır.",
        "tamam": "İş tamamlandı.",
    }.get(adim, "")


def islerim(g: Arac, kisi: str) -> list[tuple[Any, dict[str, Any]]]:
    """Kişinin üyesi olduğu projelerdeki Rota işleri, durumlarıyla."""
    sonuc = []
    for proje in g.projeler():
        for k in g.kayitlar(proje, ETIKET, acik=True):
            st = oku(g, k.anahtar)
            if st.get("adim") in ADIMLAR and st.get("proje"):  # elle bozulmuş ya da tanınmayan işaret atlanır
                sonuc.append((k, st))
    return sonuc


def bitenler(g: Arac, proje: str) -> list[tuple[Any, dict[str, Any]]]:
    """Projede UAT'ı geçip kapanmış Rota işleri, en son biten önce."""
    sonuc = []
    for k in g.kayitlar(proje, ETIKET, kapali=True):
        if any(e != ETIKET and e.startswith(ETIKET + ":") and e.endswith("test") for e in k.etiketler):  # bağdaştırıcı sınamalarının kayıtları
            continue
        st = oku(g, k.anahtar)
        if st.get("adim") == "tamam" and st.get("proje") == proje:
            sonuc.append((k, st))
    return sorted(sonuc, key=lambda x: x[1].get("adim_zamani") or "", reverse=True)


def bekleyenler(g: Arac, kisi: str) -> list[dict[str, Any]]:
    """Kişiden karar bekleyen işlerin fişleri, en uzun bekleyen önce."""
    fisler = []
    for k, st in islerim(g, kisi):
        if st.get("takildi"):  # ajanın çalışamadığı iş, yeniden başlatabilecek kişinin masasına düşer
            if takilma_sorumlusu(st) == kisi:
                fisler.append(fis(k.anahtar, k.baslik, st, kisi))
            continue
        if not ADIMLAR[st["adim"]][1] or not grup_uyesi(st["proje"], st["adim"], kisi):
            continue
        if st.get("devralan") and st["devralan"] != kisi:
            continue
        fisler.append(fis(k.anahtar, k.baslik, st, kisi))
    return sorted(fisler, key=lambda f: f["zaman"])  # en uzun bekleyen önce


def grup_adi(proje: str, adim: str) -> str:
    grup = ADIMLAR[adim][1]
    if not grup:
        return "Ajan"
    r = tek("select ad from grup where proje = %s and adim = %s", proje, grup)
    return r["ad"] if r else grup


def uyeler(proje: str) -> list[dict]:
    return sorgu("select g.adim, g.ad, coalesce(array_agg(u.kisi order by u.kisi) filter (where u.kisi is not null), '{}') as kisiler "
                 "from grup g left join grup_uye u on u.proje = g.proje and u.adim = g.adim where g.proje = %s group by g.adim, g.ad", proje)
