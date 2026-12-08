"""Jira Data Center bağdaştırıcısı: iş kayıtları (REST API v2, Jira 8.14 ve sonrası).

Eşleme: proje = Jira projesi (anahtarı), iş kaydı = issue. Kişinin anahtarı bir kişisel erişim anahtarıdır (Bearer).
Kayıt, tamamlandığında "Bitti" sınıfındaki ilk duruma geçirilir; hangi durum olduğu projenin iş akışına bağlıdır.

İşin durumu yorumda değil, kaydın gizli özelliklerinde (issue property) durur: Jira'da başkasının yorumu değiştirilemez,
özellikleri ise kaydı düzenleyebilen herkes yazabilir. Bir özellik en fazla 32 KB olduğundan durum parçalara bölünür.

Jira Data Center açıklamaları Markdown değil kendi wiki biçimiyle gösterir; Rota'nın yazdığı Markdown düz metin olarak görünür.
"""
from __future__ import annotations

import json
import os
from typing import Any

from .. import config
from .base import AracHatasi, Kayit
from .ortak import Istemci

OZELLIK = "rota.durum"
PARCA = 12000  # JSON içinde kaçışla büyüse de 32 KB sınırının altında kalır
ALANLAR = "summary,description,labels,status"
KAYIT_TURU = os.environ.get("ROTA_JIRA_ISSUE_TYPE", "Task")


class JiraDC:
    urun = "Jira"
    yetenekler = {"etiket"}

    def __init__(self, anahtar: str, *, taban: str | None = None, kisi: str = "") -> None:
        self.taban = (taban or config.JIRA_URL).rstrip("/")
        self.kisi = kisi
        self._anahtar = anahtar
        self._i = Istemci(self.taban, anahtar, baslik={"Authorization": f"Bearer {anahtar}"}, yavas=("/rest/api/2/project",))

    def _is(self, yontem: str, yol: str, **kw: Any) -> Any:
        return self._i.iste(yontem, "/rest/api/2" + yol, **kw)

    @staticmethod
    def _coz(anahtar: str) -> tuple[str, int]:
        proje, _, no = anahtar.rpartition("-")
        return proje.lower(), int(no)

    def _kayit(self, d: dict) -> Kayit:
        a = d.get("fields") or {}
        proje = d["key"].rpartition("-")[0]
        bitti = ((a.get("status") or {}).get("statusCategory") or {}).get("key") == "done"
        return Kayit(anahtar=d["key"], proje=proje.lower(), baslik=a.get("summary") or "", govde=a.get("description") or "",
                     etiketler=sorted(a.get("labels") or []), acik=not bitti, url=f"{self.taban}/browse/{d['key']}")

    # -- iş ------------------------------------------------------------------
    def _projeler(self) -> list[dict]:
        return self._is("GET", "/project") or []

    def projeler(self) -> list[str]:
        return sorted(p["key"].lower() for p in self._projeler())

    def proje_adlari(self) -> dict[str, str]:
        return {p["key"].lower(): (p.get("name") or p["key"]) for p in self._projeler()}

    def kayitlar(self, proje: str, etiket: str | None = None, acik: bool = True, kapali: bool = False) -> list[Kayit]:
        kosul = [f'project = "{proje.upper()}"']
        if etiket:
            kosul.append(f'labels = "{etiket}"')
        if kapali:
            kosul.append("statusCategory = Done")
        elif acik:
            kosul.append("statusCategory != Done")
        sonuc: list[Kayit] = []
        for bas in range(0, 200 if kapali else 50, 50):
            d = self._is("GET", "/search", params={"jql": " AND ".join(kosul) + " ORDER BY created DESC", "fields": ALANLAR, "maxResults": 50, "startAt": bas}) or {}
            parca = d.get("issues") or []
            sonuc += [self._kayit(x) for x in parca]
            if len(parca) < 50:
                break
        return sonuc

    def kayit(self, anahtar: str) -> Kayit:
        d = self._is("GET", f"/issue/{anahtar.upper()}", params={"fields": ALANLAR})
        if d is None:
            raise AracHatasi(f"kayıt yok: {anahtar}")
        return self._kayit(d)

    def kayit_ac(self, proje: str, baslik: str, govde: str, etiketler: list[str]) -> Kayit:
        d = self._is("POST", "/issue", json={"fields": {"project": {"key": proje.upper()}, "summary": baslik[:250], "description": govde,
                                                         "issuetype": {"name": KAYIT_TURU}, "labels": etiketler}})
        return self.kayit(d["key"])

    def _gecir(self, anahtar: str, acik: bool) -> None:
        """Kaydı "Bitti" sınıfındaki bir duruma (ya da oradan geri) geçirir; iş akışında böyle bir geçiş yoksa hata verir."""
        if self.kayit(anahtar).acik == acik:
            return
        gecisler = (self._is("GET", f"/issue/{anahtar.upper()}/transitions") or {}).get("transitions") or []
        uygun = [g for g in gecisler if (((g.get("to") or {}).get("statusCategory") or {}).get("key") == "done") != acik]
        if not uygun:
            raise AracHatasi(f"{anahtar}: iş akışında {'yeniden açma' if acik else 'tamamlama'} geçişi bulunmuyor")
        self._is("POST", f"/issue/{anahtar.upper()}/transitions", json={"transition": {"id": uygun[0]["id"]}})

    def kayit_guncelle(self, anahtar: str, *, baslik: str | None = None, govde: str | None = None, acik: bool | None = None) -> None:
        alan: dict[str, Any] = {}
        if baslik is not None:
            alan["summary"] = baslik[:250]
        if govde is not None:
            alan["description"] = govde
        if alan:
            self._is("PUT", f"/issue/{anahtar.upper()}", json={"fields": alan})
        if acik is not None:
            self._gecir(anahtar, acik)

    def etiketle(self, anahtar: str, etiketler: list[str]) -> None:
        self._is("PUT", f"/issue/{anahtar.upper()}", json={"fields": {"labels": etiketler}})

    def yorum_yaz(self, anahtar: str, metin: str) -> None:
        self._is("POST", f"/issue/{anahtar.upper()}/comment", json={"body": metin})

    def yorumlar(self, anahtar: str) -> list[dict]:
        d = self._is("GET", f"/issue/{anahtar.upper()}/comment") or {}
        return [{"id": y["id"], "body": y.get("body") or "", "yazar": (y.get("author") or {}).get("name", ""), "guncellendi": y.get("updated") or ""} for y in d.get("comments") or []]

    def _ozellik(self, anahtar: str, ad: str) -> Any:
        d = self._is("GET", f"/issue/{anahtar.upper()}/properties/{ad}")
        return (d or {}).get("value")

    def isaret_oku(self, anahtar: str) -> dict[str, Any]:
        """İşin durumu iş aracının içinde, kaydın gizli özelliklerinde durur."""
        ust = self._ozellik(anahtar, OZELLIK)
        if not isinstance(ust, dict) or not ust.get("parca"):
            return {}
        try:
            return json.loads("".join((self._ozellik(anahtar, f"{OZELLIK}.{i}") or {}).get("d", "") for i in range(int(ust["parca"]))))
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}

    def isaret_yaz(self, anahtar: str, isaret: dict[str, Any]) -> None:
        metin = json.dumps(isaret, ensure_ascii=False)
        parcalar = [metin[i:i + PARCA] for i in range(0, len(metin), PARCA)] or [""]
        for i, p in enumerate(parcalar):  # önce parçalar, en son kaç parça olduğu: yarım yazılmış durum okunmaz
            self._is("PUT", f"/issue/{anahtar.upper()}/properties/{OZELLIK}.{i}", json={"d": p})
        self._is("PUT", f"/issue/{anahtar.upper()}/properties/{OZELLIK}", json={"parca": len(parcalar), "uzunluk": len(metin)})
