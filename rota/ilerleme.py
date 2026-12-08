"""Ajan yanıt hazırlarken attığı adımların canlı kaydı: hangi dosyaya baktı, arada ne düşündü.

Yanıt gelene kadar ekran bu kaydı saniyede bir sorar ve adımları gösterir. Kayıt süreç belleğinde durur ve kısa ömürlüdür;
kalıcı iz, yanıtla birlikte mesajın `izler` alanına yazılır."""
from __future__ import annotations

import threading
import time
from typing import Callable

_kilit = threading.Lock()
_kayit: dict[tuple[str, str], dict] = {}


def kaydedici(kisi: str, izleme: str) -> Callable[[str, str], None]:
    """(tür, metin) alan bir işlev döner; tür "arac" ya da "dusunce". İzleme kimliği yoksa hiçbir şey kaydetmez."""
    if not izleme:
        return lambda tur, metin: None
    anahtar = (kisi, izleme[:64])
    with _kilit:
        simdi = time.time()
        for eski in [k for k, v in _kayit.items() if simdi - v["zaman"] > 900]:
            del _kayit[eski]
        _kayit[anahtar] = {"zaman": simdi, "adimlar": [], "metin": "", "dusunce": ""}

    def ekle(tur: str, metin: str) -> None:
        if tur in ("akis", "dusunce_akis"):  # model yazarken: şu ana kadarki metin, her seferinde yenisiyle değişir
            with _kilit:
                if anahtar in _kayit:
                    _kayit[anahtar]["metin" if tur == "akis" else "dusunce"] = metin or ""
            return
        metin = " ".join((metin or "").split())[:400]
        if metin:
            with _kilit:
                if anahtar in _kayit:
                    _kayit[anahtar]["adimlar"].append({"tur": tur, "metin": metin})
    return ekle


def oku(kisi: str, izleme: str) -> dict:
    with _kilit:
        k = _kayit.get((kisi, izleme[:64])) or {}
        return {"adimlar": list(k.get("adimlar", [])), "metin": k.get("metin", ""), "dusunce": k.get("dusunce", "")[-300:]}


def kismi_alan(ham: str, alan: str = "yanit") -> str:
    """Henüz tamamlanmamış bir JSON metninden bir dizgi alanının şu ana kadar yazılmış kısmını çıkarır.
    Talep ajanı yanıtını {"yanit": "..."} içinde verir; ekranda yalnızca yanıt metni akmalıdır."""
    i = ham.find(f'"{alan}"')
    if i == -1:
        return "" if ham.lstrip().startswith(("{", "```")) or not ham.strip() else ham  # JSON değilse (model düz yazdıysa) olduğu gibi
    i = ham.find(":", i)
    i = ham.find('"', i + 1) if i != -1 else -1
    if i == -1:
        return ""
    cikti, j, n = [], i + 1, len(ham)
    kacis = {"n": "\n", "t": "\t", "r": "", '"': '"', "\\": "\\", "/": "/", "b": "", "f": ""}
    while j < n:
        c = ham[j]
        if c == '"':
            break
        if c == "\\":
            if j + 1 >= n:
                break
            e = ham[j + 1]
            if e == "u":
                if j + 6 > n:
                    break
                try:
                    cikti.append(chr(int(ham[j + 2:j + 6], 16)))
                except ValueError:
                    pass
                j += 6
                continue
            cikti.append(kacis.get(e, e))
            j += 2
            continue
        cikti.append(c)
        j += 1
    return "".join(cikti)
