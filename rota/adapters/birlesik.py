"""Üç bağımsız sağlayıcıyı çekirdeğe tek araç gibi sunar.

  issue : iş kayıtları (talep, durum, yorum)
  docs  : belgeler (spec sayfaları)
  code  : kod tabanları, değişiklik istekleri, test durumu ve release

Her rolün ürünü ve erişim anahtarı ayrıdır; üçü aynı ürün de olabilir, üç ayrı ürün de (Jira, Confluence, Bitbucket gibi).
Projenin kimliği iş sağlayıcısındaki adıdır. Belge ya da kod sağlayıcısında ad farklıysa `proje_esleme` tablosundan çevrilir.
"""
from __future__ import annotations

from typing import Any

from ..db import sorgu

ROLLER = [("issue", "İş kayıtları"), ("docs", "Belgeler"), ("code", "Kod")]
ROL_ADI = dict(ROLLER)

_IS = {"projeler", "proje_adlari", "kayitlar", "kayit", "kayit_ac", "kayit_guncelle", "etiketle", "yorum_yaz", "yorumlar", "isaret_oku", "isaret_yaz"}
_BELGE = {"sayfa_oku", "sayfa_yaz"}
_KOD = {"kod_tabanlari", "dosya_oku", "agac", "dosyalar", "dosya_yaz", "klon_adresi", "dal_sha", "degisiklik_bul", "degisiklik_ac", "degisiklik",
        "degisiklik_yorum", "degisiklik_govde", "birlestirilebilir", "birlestir", "durum_yaz", "durum_oku", "release_al"}


class Birlesik:
    def __init__(self, issue: Any, docs: Any, code: Any, *, kisi: str = "") -> None:
        self._arac = {"issue": issue, "docs": docs, "code": code}
        self.kisi = kisi
        self.urunler = {rol: a.urun for rol, a in self._arac.items()}
        self.urun = ", ".join(dict.fromkeys(self.urunler.values()))  # üçü aynıysa tek ad
        self.yetenekler = set().union(*(getattr(a, "yetenekler", set()) for a in self._arac.values()))
        self._esleme: dict[tuple[str, str], str] | None = None

    def _esle(self, rol: str, proje: str) -> str:
        if self._esleme is None:
            self._esleme = {(r["proje"], r["rol"]): r["deger"] for r in sorgu("select proje, rol, deger from proje_esleme")}
        return self._esleme.get((proje, rol), proje)

    def __getattr__(self, ad: str) -> Any:
        if ad in _IS:
            return getattr(self._arac["issue"], ad)
        rol = "docs" if ad in _BELGE else "code" if ad in _KOD else None
        if rol is None:
            raise AttributeError(ad)
        islev = getattr(self._arac[rol], ad)
        return lambda proje, *a, **k: islev(self._esle(rol, proje), *a, **k)
