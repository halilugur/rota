"""Ajan yanıtları için küçük ve güvenli bir Markdown çevirici.

Önce bütün metin HTML olarak kaçırılır, sonra yalnızca bilinen yapılar etikete çevrilir; metindeki ham HTML hiçbir zaman çalışmaz.
Desteklenenler: başlık, paragraf, sıralı ve sırasız liste (iç içe), tablo, kod bloğu, alıntı, çizgi, kalın, eğik, satır içi kod, http(s) bağlantısı.
"""
from __future__ import annotations

import html
import re

_KOD = re.compile(r"`([^`\n]+)`")
_KALIN = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_EGIK = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_BAG = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_MADDE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_BASLIK = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
_AYRAC = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


_KOD_ARAC = (
    '<p class="md__kodarac">'
    '<button class="simge" type="button" data-kopya="" data-ipucu="Kopyala" aria-label="Bu bloğu kopyala">'
    '<svg class="simge__ana" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><rect x="7" y="7" width="9" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/>'
    '<path d="M13 7V5a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h1" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>'
    '<svg class="simge__oldu" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    '</button>'
    '<button class="simge" type="button" data-indir="" data-ipucu="Dosya olarak indir" aria-label="Bu bloğu dosya olarak indir">'
    '<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 3.5v9M10 12.5l-3.5-3.5M10 12.5l3.5-3.5M4 16.5h12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    '</button></p>'
)


def _ic(metin: str) -> str:
    """Satır içi biçimler. Girdi kaçırılmış metindir."""
    kodlar: list[str] = []

    def sakla(m: re.Match) -> str:
        kodlar.append(m.group(1))
        return f"\x00{len(kodlar) - 1}\x00"

    metin = _KOD.sub(sakla, metin)
    metin = _BAG.sub(r'<a href="\2" rel="noopener noreferrer" target="_blank">\1</a>', metin)
    metin = _KALIN.sub(r"<strong>\1</strong>", metin)
    metin = _EGIK.sub(r"<em>\1</em>", metin)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{kodlar[int(m.group(1))]}</code>", metin)


def _hucreler(satir: str) -> list[str]:
    return [h.strip() for h in satir.strip().strip("|").split("|")]


def _liste(satirlar: list[str], i: int, girinti: int) -> tuple[str, int]:
    sirali = bool(re.match(r"\d", _MADDE.match(satirlar[i]).group(2)))
    parca = ["<ol>" if sirali else "<ul>"]
    while i < len(satirlar):
        m = _MADDE.match(satirlar[i])
        if not m or len(m.group(1)) < girinti:
            break
        if len(m.group(1)) > girinti:  # iç liste, bir önceki maddeye girer
            ic, i = _liste(satirlar, i, len(m.group(1)))
            parca[-1] = parca[-1].removesuffix("</li>") + ic + "</li>"
            continue
        govde, i = [m.group(3)], i + 1
        while i < len(satirlar) and satirlar[i].strip() and not _MADDE.match(satirlar[i]) and satirlar[i].startswith(" "):
            govde.append(satirlar[i].strip())
            i += 1
        parca.append(f"<li>{_ic(' '.join(govde))}</li>")
    return "".join(parca) + ("</ol>" if sirali else "</ul>"), i


def cevir(metin: str) -> str:
    satirlar = html.escape(metin or "", quote=True).replace("\r\n", "\n").split("\n")
    cikti: list[str] = []
    i = 0
    while i < len(satirlar):
        s = satirlar[i]
        if not s.strip():
            i += 1
        elif s.lstrip().startswith("```"):
            j = i + 1
            while j < len(satirlar) and not satirlar[j].lstrip().startswith("```"):
                j += 1
            cikti.append('<div class="md__kod">' + _KOD_ARAC + "<pre><code>" + "\n".join(satirlar[i + 1:j]) + "</code></pre></div>")
            i = j + 1
        elif _BASLIK.match(s):
            m = _BASLIK.match(s)
            duzey = min(len(m.group(1)) + 2, 6)  # sayfanın kendi başlıklarının altında kalsın
            cikti.append(f"<h{duzey}>{_ic(m.group(2))}</h{duzey}>")
            i += 1
        elif re.match(r"^\s*([-*_])\s*(\1\s*){2,}$", s):
            cikti.append("<hr>")
            i += 1
        elif "|" in s and i + 1 < len(satirlar) and _AYRAC.match(satirlar[i + 1]):
            bas = "".join(f'<th scope="col">{_ic(h)}</th>' for h in _hucreler(s))
            i += 2
            govde = []
            while i < len(satirlar) and "|" in satirlar[i] and satirlar[i].strip():
                govde.append("<tr>" + "".join(f"<td>{_ic(h)}</td>" for h in _hucreler(satirlar[i])) + "</tr>")
                i += 1
            cikti.append(f'<div class="md__tablo"><table><thead><tr>{bas}</tr></thead><tbody>{"".join(govde)}</tbody></table></div>')
        elif _MADDE.match(s):
            parca, i = _liste(satirlar, i, len(_MADDE.match(s).group(1)))
            cikti.append(parca)
        elif s.lstrip().startswith("&gt;"):
            govde = []
            while i < len(satirlar) and satirlar[i].lstrip().startswith("&gt;"):
                govde.append(satirlar[i].lstrip()[4:].strip())
                i += 1
            cikti.append(f"<blockquote><p>{_ic(' '.join(govde))}</p></blockquote>")
        else:
            govde = []
            while i < len(satirlar) and satirlar[i].strip() and not (satirlar[i].lstrip().startswith(("```", "&gt;")) or _BASLIK.match(satirlar[i]) or _MADDE.match(satirlar[i])
                                                                    or ("|" in satirlar[i] and i + 1 < len(satirlar) and _AYRAC.match(satirlar[i + 1]))):
                govde.append(satirlar[i].strip())
                i += 1
            cikti.append("<p>" + "<br>".join(_ic(x) for x in govde) + "</p>")
    return "".join(cikti)


def bicimli(metin: str) -> bool:
    """Metin bir belge gibi mi (başlık, tablo ya da kod bloğu var mı)? İndirme bağlantısı buna göre gösterilir."""
    return bool(re.search(r"^(#{1,6}\s|```|\s*\|.*\|\s*$)", metin or "", re.M))
