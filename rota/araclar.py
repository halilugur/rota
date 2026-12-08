"""Konuşma ajanının araçları: kod tabanına, kayıtlara ve spec'e bakar; bir eylemi yalnızca önerir.

Her araç konuşan kişinin kendi araç anahtarıyla çalışır: ajan, kişinin göremediğini göremez.
Ajan hiçbir işi kendi başına onaylayamaz ya da geri gönderemez. `eylem_oner` yalnızca bir öneri kaydeder;
arayüz bunu bir düğme olarak gösterir ve eylem, kişi düğmeye bastığında kişinin kendi yetkisiyle gerçekleşir.
"""
from __future__ import annotations

from typing import Any

from . import flow
from .adapters.base import Arac
from .db import sorgu

ONERILEBILIR = {
    "spec_onayla": "Spec'i onayla", "kod_onayla": "Kodu onayla ve birleştir", "release_al": "UAT release al", "uat_gecti": "UAT testini onayla",
    "kod_geri": "Kodu notla ajana geri gönder", "uat_hata": "UAT hatasını ajana gönder",
}
NOT_ISTEYEN = {"kod_geri", "uat_hata"}


def _arac(ad: str, aciklama: str, alanlar: dict[str, Any], zorunlu: list[str]) -> dict[str, Any]:
    return {"name": ad, "description": aciklama, "input_schema": {"type": "object", "properties": alanlar, "required": zorunlu}}


_KT = {"type": "string", "description": "Kod tabanının adı"}
TANIMLAR = [
    _arac("dosyalari_listele", "Bir kod tabanındaki dosyaların yollarını listeler. Önce buna bakıp sonra dosya_oku ile oku.",
          {"kod_tabani": _KT, "klasor": {"type": "string", "description": "Yalnızca bu klasörün altı; boşsa hepsi"}}, ["kod_tabani"]),
    _arac("kodda_ara", "Bir kod tabanının bütün dosyalarında bir metni arar (büyük küçük harf ayırmaz) ve geçtiği satırları dosya yolu ve satır numarasıyla döner.",
          {"kod_tabani": _KT, "metin": {"type": "string", "description": "Aranacak metin: bir işlev, sınıf, alan adı ya da kelime"}}, ["kod_tabani", "metin"]),
    _arac("dosya_oku", "Bir kod tabanındaki bir dosyayı satır numaralarıyla okur.",
          {"kod_tabani": _KT, "yol": {"type": "string"}, "bas": {"type": "integer", "description": "İlk satır, 1'den başlar"}, "satir": {"type": "integer", "description": "Kaç satır, en çok 400"}},
          ["kod_tabani", "yol"]),
    _arac("kayitlari_ara", "Projenin iş kayıtlarında (açık ve kapalı) başlık ve gövdede bir metni arar.", {"metin": {"type": "string"}}, ["metin"]),
    _arac("kayit_oku", "Bir iş kaydını okur: başlık, talep metni, spec'in tamamı, şu anki adım, sıranın kimde olduğu, açık sorular, test kanıtı ve geçmiş.",
          {"anahtar": {"type": "string", "description": "Kayıt anahtarı, örnek: SIPARIS-9"}}, ["anahtar"]),
    _arac("eylem_oner", "Kişi senden açıkça bir işi onaylamanı, geri göndermeni ya da release almanı isterse kullan. Eylemi SEN YAPMAZSIN: kişiye bir teyit düğmesi gösterilir "
          "ve eylem ancak kişi basarsa, onun yetkisiyle gerçekleşir. Kişi istemeden önerme.",
          {"anahtar": {"type": "string"}, "eylem": {"type": "string", "enum": sorted(ONERILEBILIR)},
           "not": {"type": "string", "description": "kod_geri ve uat_hata için zorunlu: ajana iletilecek not, kişinin kendi sözleriyle"}}, ["anahtar", "eylem"]),
]


class Kutu:
    """Bir yanıt için araç çalıştırıcı. Çağrıların izini ve önerileri biriktirir."""

    def __init__(self, g: Arac, proje: str, kisi: str, dal: str | None = None, bildir=None) -> None:
        self.bildir = bildir or (lambda tur, metin: None)  # canlı ilerleme: (tür, metin)
        self.g, self.proje, self.kisi, self.dal = g, proje, kisi, dal  # dal verilirse dosyalar o daldan okunur
        self.izler: list[dict[str, Any]] = []
        self.ortu: dict[tuple[str, str], str] = {}  # bu yanıtta önerilen değişiklikler uygulanmış gibi: (kod tabanı, yol) -> içerik

    def _iz(self, metin: str) -> None:
        self.izler.append({"tur": "arac", "metin": metin})
        self.bildir("arac", metin)

    def dusunce(self, metin: str) -> None:
        """Modelin araç çağrıları arasında yazdığı ara metin: iz olarak saklanır ve canlı bildirilir."""
        metin = " ".join(metin.split())[:400]
        self.izler.append({"tur": "dusunce", "metin": metin})
        self.bildir("dusunce", metin)

    def _dosyalar(self, kod_tabani: str) -> dict[str, str]:
        adlar = {k.ad for k in self.g.kod_tabanlari(self.proje)}
        if kod_tabani not in adlar:
            raise ValueError(f"'{kod_tabani}' diye bir kod tabanı yok. Olanlar: {', '.join(sorted(adlar))}")
        return self.g.dosyalar(self.proje, kod_tabani, self.dal)

    def _kayit_projede(self, anahtar: str) -> str:
        anahtar = anahtar.strip().upper()
        if anahtar.rpartition("-")[0].lower() != self.proje.lower():
            raise ValueError(f"{anahtar} bu projenin kaydı değil.")
        return anahtar

    def calistir(self, ad: str, girdi: dict[str, Any]) -> str:
        return getattr(self, "_" + ad)(**girdi) if ad in {t["name"] for t in TANIMLAR} | {"degisiklik_oner"} else f"'{ad}' diye bir araç yok."

    def _degisiklik_oner(self, kod_tabani: str, yol: str, yeni_metin: str, eski_metin: str = "", aciklama: str = "") -> str:
        dosyalar, yol = self._dosyalar(kod_tabani), yol.strip().strip("/")
        if not yol or ".." in yol.split("/") or yol.startswith(".git/"):
            raise ValueError("Bu dosya yolu geçerli değil.")
        simdiki = self.ortu.get((kod_tabani, yol), dosyalar.get(yol))
        if simdiki is None:
            if eski_metin:
                raise ValueError(f"'{yol}' diye bir dosya yok. Yeni dosya için eski_metin boş olmalı.")
            sonuc = yeni_metin
        elif not eski_metin:
            raise ValueError(f"'{yol}' zaten var. Var olan dosyada değiştirilecek yeri eski_metin ile göster.")
        elif simdiki.count(eski_metin) != 1:
            raise ValueError(f"eski_metin dosyada {simdiki.count(eski_metin)} kez geçiyor; tam bir kez geçmeli. Dosyayı oku ve çevresiyle birlikte, harfi harfine aynı bir parça ver.")
        else:
            sonuc = simdiki.replace(eski_metin, yeni_metin)
        self.ortu[(kod_tabani, yol)] = sonuc
        self.bildir("arac", f"{yol} için bir değişiklik önerisi hazırladı")
        self.izler.append({"tur": "degisiklik", "kod_tabani": kod_tabani, "yol": yol, "eski": eski_metin, "yeni": yeni_metin, "aciklama": aciklama.strip()[:200], "durum": "bekliyor"})
        return "Öneri mühendise gösterilecek. Dosya HENÜZ DEĞİŞMEDİ; mühendis onaylarsa dala işlenir. Yanıtında değiştirdiğini söyleme, ne önerdiğini söyle."

    def _dosyalari_listele(self, kod_tabani: str, klasor: str = "") -> str:
        yollar = sorted(y for y in self._dosyalar(kod_tabani) if y.startswith(klasor.strip("/")))
        self._iz(f"{kod_tabani} dosyalarına baktı")
        return "\n".join(yollar[:400]) + (f"\n… {len(yollar) - 400} dosya daha" if len(yollar) > 400 else "") or "Dosya yok."

    def _kodda_ara(self, kod_tabani: str, metin: str) -> str:
        aranan, bulunan = metin.lower(), []
        for yol, icerik in sorted(self._dosyalar(kod_tabani).items()):
            for no, satir in enumerate(icerik.splitlines(), 1):
                if aranan in satir.lower():
                    bulunan.append(f"{yol}:{no}: {satir.strip()[:200]}")
        self._iz(f"{kod_tabani} içinde “{metin}” aradı, {len(bulunan)} satır buldu")
        return "\n".join(bulunan[:60]) + (f"\n… {len(bulunan) - 60} satır daha" if len(bulunan) > 60 else "") or "Eşleşme yok."

    def _dosya_oku(self, kod_tabani: str, yol: str, bas: int = 1, satir: int = 250) -> str:
        dosyalar = self._dosyalar(kod_tabani)
        yol = yol.strip("/")
        if yol not in dosyalar:
            yakin = [y for y in dosyalar if y.endswith(yol.rpartition("/")[2])][:5]
            raise ValueError(f"'{yol}' yok." + (f" Şunlardan biri olabilir: {', '.join(yakin)}" if yakin else " dosyalari_listele ile bak."))
        satirlar = dosyalar[yol].splitlines()
        bas, satir = max(1, int(bas)), max(1, min(400, int(satir)))
        self._iz(f"{kod_tabani}/{yol} dosyasını okudu")
        parca = "\n".join(f"{i}\t{s}" for i, s in enumerate(satirlar[bas - 1:bas - 1 + satir], bas))
        return parca + (f"\n… dosya {len(satirlar)} satır" if bas - 1 + satir < len(satirlar) else "")

    def _kayitlari_ara(self, metin: str) -> str:
        aranan = metin.lower()
        bulunan = [k for k in self.g.kayitlar(self.proje, acik=False) if aranan in (k.baslik + "\n" + k.govde).lower()]
        self._iz(f"kayıtlarda “{metin}” aradı, {len(bulunan)} kayıt buldu")
        return "\n".join(f"{k.anahtar} ({'açık' if k.acik else 'kapalı'}): {k.baslik}" for k in bulunan[:30]) or "Eşleşen kayıt yok."

    def _kayit_oku(self, anahtar: str) -> str:
        anahtar = self._kayit_projede(anahtar)
        k, st = self.g.kayit(anahtar), flow.oku(self.g, anahtar)
        self._iz(f"{anahtar} kaydını okudu")
        adlar = {r["id"]: r["ad"] for r in sorgu("select id, ad from kisi")}
        satirlar = [f"{anahtar}: {k.baslik}", f"Şu an: {flow.durum_cumlesi(st, adlar.get(st.get('devralan') or '', ''))}" if st.get("adim") else "Rota bu kaydı yürütmüyor.",
                    "", "Talep:", k.govde[:3000]]
        if st.get("spec_sayfa"):
            satirlar += ["", "Spec:", (self.g.sayfa_oku(self.proje, st["spec_sayfa"]) or "(spec sayfası okunamadı)")[:6000]]
        acik = [s["soru"] for s in st.get("sorular") or [] if not s.get("cevap")]
        if acik:
            satirlar += ["", "Cevap bekleyen sorular:"] + [f"- {s}" for s in acik]
        if st.get("kanit"):
            satirlar += ["", f"Test kanıtı: {st['kanit']}"]
        if st.get("gecmis"):
            satirlar += ["", "Geçmiş:"] + [f"- {x['zaman'][:16]} {adlar.get(x['kim'], x['kim'])}: {x['ne']}" for x in st["gecmis"][-15:]]
        return "\n".join(satirlar)

    def _eylem_oner(self, anahtar: str, eylem: str, **kw: Any) -> str:
        anahtar, not_ = self._kayit_projede(anahtar), str(kw.get("not") or "").strip()
        if eylem not in ONERILEBILIR:
            raise ValueError(f"Önerilebilen eylemler: {', '.join(sorted(ONERILEBILIR))}")
        if eylem in NOT_ISTEYEN and not not_:
            raise ValueError("Bu eylem için not gerekli. Kişiye neyi düzeltmesini istediğini sor.")
        k = self.g.kayit(anahtar)
        self.izler.append({"tur": "oneri", "anahtar": anahtar, "baslik": k.baslik, "eylem": eylem, "etiket": ONERILEBILIR[eylem], "not": not_})
        return ("Öneri kişiye bir teyit düğmesi olarak gösterilecek. Eylem HENÜZ YAPILMADI; kişi düğmeye basarsa onun yetkisiyle yapılır. "
                "Yanıtında yapıldığını söyleme; düğmeye basmasını beklediğini söyle.")


DEGISIKLIK = _arac(
    "degisiklik_oner", "Bir dosyada değişiklik önerir. Dosyayı SEN DEĞİŞTİRMEZSİN: mühendise eski ve yeni hali yan yana gösterilir, o onaylarsa dala işlenir. "
    "Var olan dosyada: eski_metin dosyada tam bir kez geçen, harfi harfine aynı bir parça olmalı (girintiler dahil); yeni_metin onun yerine geçer. "
    "Yeni dosya için eski_metin boş bırakılır ve yeni_metin dosyanın tamamıdır. Küçük ve tek amaçlı parçalar öner; birden çok yer değişecekse aracı birden çok kez çağır.",
    {"kod_tabani": _KT, "yol": {"type": "string"}, "eski_metin": {"type": "string"}, "yeni_metin": {"type": "string"},
     "aciklama": {"type": "string", "description": "Bu değişikliğin ne yaptığı, bir cümle; commit mesajı olur"}}, ["kod_tabani", "yol", "yeni_metin"])
KOD_ARACLARI = [t for t in TANIMLAR if t["name"] in ("dosyalari_listele", "kodda_ara", "dosya_oku", "kayit_oku")] + [DEGISIKLIK]
