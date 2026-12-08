"""Confluence Data Center bağdaştırıcısı: belgeler (spec sayfaları), REST API.

Eşleme: proje = Confluence alanı (space, anahtarı), belge = o alandaki sayfa. Kişinin anahtarı bir kişisel erişim anahtarıdır (Bearer).

Confluence sayfaları Markdown değil kendi depolama biçimiyle (XHTML) tutar. Rota sayfayı okunur biçimde yazar,
Markdown aslını ise sayfanın gizli özelliklerinde saklar; ajanlar belgeyi oradan, kayıpsız okur.
Sayfa Confluence'ta elle düzenlenirse Rota bu değişikliği görmez: asıl metin Rota'nın yazdığıdır.
"""
from __future__ import annotations

import html
import re
from typing import Any
from xml.dom import minidom

from .. import config, md
from .base import AracHatasi
from .ortak import Istemci

OZELLIK = "rota-kaynak"
PARCA = 12000  # JSON içinde kaçışla büyüse de özelliğin 32 KB sınırının altında kalır


def depolama_bicimi(metin: str) -> str:
    """Markdown'ı Confluence'ın depolama biçimine çevirir. Çıktı geçerli XML değilse metin tek bir kod bloğu olarak verilir."""
    def kod(m: re.Match) -> str:
        return ('<ac:structured-macro ac:name="code"><ac:plain-text-body><![CDATA[' + html.unescape(m.group(1)).replace("]]>", "]]]]><![CDATA[>")
                + "]]></ac:plain-text-body></ac:structured-macro>")

    h = re.sub(r'<div class="md__kod">.*?<pre><code>(.*?)</code></pre></div>', kod, md.cevir(metin), flags=re.S)
    h = re.sub(r'<div class="md__tablo">(.*?)</div>', r"\1", h, flags=re.S)
    h = re.sub(r' (?:class|target|rel)="[^"]*"', "", h).replace("<br>", "<br/>").replace("<hr>", "<hr/>")
    try:
        minidom.parseString('<kok xmlns:ac="http://atlassian.com/content">' + h + "</kok>")
    except Exception:  # noqa: BLE001 - biçim bozuksa içerik yine de kaybolmasın
        return kod(re.match(r"(.*)", html.escape(metin), re.S))
    return h


class ConfluenceDC:
    urun = "Confluence"
    yetenekler: set[str] = set()

    def __init__(self, anahtar: str, *, taban: str | None = None, kisi: str = "") -> None:
        self.taban = (taban or config.CONFLUENCE_URL).rstrip("/")
        self.kisi = kisi
        self._anahtar = anahtar
        self._i = Istemci(self.taban, anahtar, baslik={"Authorization": f"Bearer {anahtar}", "X-Atlassian-Token": "no-check"})

    def _is(self, yontem: str, yol: str, **kw: Any) -> Any:
        return self._i.iste(yontem, "/rest/api" + yol, **kw)

    def _sayfa(self, proje: str, ad: str) -> dict | None:
        d = self._is("GET", "/content", params={"spaceKey": proje.upper(), "title": ad, "type": "page", "expand": "version"}) or {}
        return next(iter(d.get("results") or []), None)

    def _ozellik(self, sayfa_id: str, ad: str) -> dict | None:
        return self._is("GET", f"/content/{sayfa_id}/property/{ad}")

    def _ozellik_yaz(self, sayfa_id: str, ad: str, deger: dict) -> None:
        var = self._ozellik(sayfa_id, ad)
        if var:
            self._is("PUT", f"/content/{sayfa_id}/property/{ad}", json={"key": ad, "value": deger, "version": {"number": var["version"]["number"] + 1}})
        else:
            self._is("POST", f"/content/{sayfa_id}/property", json={"key": ad, "value": deger})

    # -- belge ---------------------------------------------------------------
    def sayfa_oku(self, proje: str, ad: str) -> str | None:
        s = self._sayfa(proje, ad)
        if not s:
            return None
        ust = (self._ozellik(s["id"], OZELLIK) or {}).get("value") or {}
        if not ust.get("parca"):
            return None  # Rota'nın yazmadığı bir sayfa
        return "".join(((self._ozellik(s["id"], f"{OZELLIK}-{i}") or {}).get("value") or {}).get("d", "") for i in range(int(ust["parca"])))

    def sayfa_yaz(self, proje: str, ad: str, icerik: str) -> str:
        govde = {"storage": {"value": depolama_bicimi(icerik), "representation": "storage"}}
        s = self._sayfa(proje, ad)
        if s:
            s = self._is("PUT", f"/content/{s['id']}", json={"id": s["id"], "type": "page", "title": ad, "version": {"number": s["version"]["number"] + 1, "message": "Rota"}, "body": govde})
        else:
            s = self._is("POST", "/content", json={"type": "page", "title": ad, "space": {"key": proje.upper()}, "body": govde})
        if not s:
            raise AracHatasi(f"sayfa yazılamadı: {proje} {ad}")
        parcalar = [icerik[i:i + PARCA] for i in range(0, len(icerik), PARCA)] or [""]
        for i, p in enumerate(parcalar):  # önce parçalar, en son kaç parça olduğu
            self._ozellik_yaz(s["id"], f"{OZELLIK}-{i}", {"d": p})
        self._ozellik_yaz(s["id"], OZELLIK, {"parca": len(parcalar), "uzunluk": len(icerik)})
        return self.taban + ((s.get("_links") or {}).get("webui") or f"/pages/viewpage.action?pageId={s['id']}")
