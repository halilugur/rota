"""Bağdaştırıcıların paylaştığı HTTP istemcisi: açık tutulan bağlantı ve yalnızca sayfa gösterirken kullanılan kısa ömürlü okuma önbelleği."""
from __future__ import annotations

import copy
import json
import time
from typing import Any

import httpx

from .base import OKUMA_ONBELLEGI, AracHatasi

_ISTEMCI: dict[tuple[str, str], httpx.Client] = {}
_OKUMA: dict[tuple[str, str, str], tuple[float, Any]] = {}


class Istemci:
    def __init__(self, taban: str, anahtar: str, *, baslik: dict[str, str], yavas: tuple[str, ...] = ()) -> None:
        self.taban, self.anahtar, self.yavas = taban.rstrip("/"), anahtar, yavas
        ortak = _ISTEMCI.get((self.taban, anahtar))
        if ortak is None:  # bağlantı açık tutulur: her sayfada yeniden el sıkışılmaz
            ortak = _ISTEMCI[(self.taban, anahtar)] = httpx.Client(base_url=self.taban, headers=baslik, timeout=30, follow_redirects=True)
        self.http = ortak

    def iste(self, yontem: str, yol: str, *, ham: bool = False, **kw: Any) -> Any:
        """Tek istek. 404 için None döner, diğer hatalarda AracHatasi. Okumalar yalnızca sayfa gösterirken birkaç saniye saklanır;
        herhangi bir yazma önbelleği boşaltır. `ham` verilirse gövde metin olarak döner."""
        if yontem != "GET":
            _OKUMA.clear()
        elif OKUMA_ONBELLEGI.get():
            anahtar = (self.taban + self.anahtar, yol, json.dumps(kw.get("params") or {}, sort_keys=True) + str(ham))
            kayitli = _OKUMA.get(anahtar)
            if kayitli and time.monotonic() - kayitli[0] < (60 if yol.startswith(self.yavas) and self.yavas else 3):
                return copy.deepcopy(kayitli[1])
        r = self.http.request(yontem, yol, **kw)
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise AracHatasi(f"{yontem} {yol} -> {r.status_code}: {r.text[:300]}")
        veri = r.text if ham else (r.json() if r.content else None)
        if yontem == "GET" and OKUMA_ONBELLEGI.get():
            if len(_OKUMA) > 2000:
                _OKUMA.clear()
            _OKUMA[anahtar] = (time.monotonic(), copy.deepcopy(veri))
        return veri
