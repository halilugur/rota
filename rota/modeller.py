"""Model seçimi: sağlayıcının sunduğu modeller, proje varsayılanı ve talep başına seçim.

Sıra: talepte seçilen model, yoksa projenin varsayılanı, o da yoksa kurulumun varsayılanı (ROTA_MODEL_NAME).
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from . import config
from .db import tek

ROLLER = [("analiz", "Konuşma ve spec"), ("kod", "Kod ajanı"), ("test", "Test ajanı")]
_onbellek: dict[str, Any] = {"zaman": 0.0, "liste": []}
_erisim: dict[str, bool] = {}  # model adı -> bu anahtarla çağrılabiliyor mu


def _cagrilabilir(p, model: str) -> bool:
    """Sağlayıcı bir modeli listeleyip yine de abonelik dışında bırakabilir; tek tokenlık bir çağrıyla sınanır."""
    if model == p.model:
        return True
    if model not in _erisim:
        try:
            r = httpx.post(p.base_url + "/v1/messages", timeout=20,
                           headers={"content-type": "application/json", "anthropic-version": "2023-06-01", "authorization": f"Bearer {p.token}", "x-api-key": p.token},
                           json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "."}]})
        except httpx.HTTPError:
            return True  # ağ hatası model hakkında bir şey söylemez; kalıcı olarak işaretlenmez
        _erisim[model] = r.status_code < 400
    return _erisim[model]


def _yenile() -> None:
    p = config.provider()
    bulunan: list[dict[str, str]] = []
    try:
        r = httpx.get(p.base_url + "/v1/models", headers={"x-api-key": p.token, "authorization": f"Bearer {p.token}", "anthropic-version": "2023-06-01"}, timeout=10)
        if r.status_code == 200:
            veri = sorted(r.json().get("data") or [], key=lambda m: m.get("created_at") or "", reverse=True)
            veri = [m for m in veri if m.get("id")]
            with ThreadPoolExecutor(max_workers=8) as havuz:  # sınama modeller için aynı anda yapılır
                acik = list(havuz.map(lambda m: _cagrilabilir(p, m["id"]), veri))
            bulunan = [{"id": m["id"], "ad": m.get("display_name") or m["id"]} for m, a in zip(veri, acik) if a]
    except (httpx.HTTPError, ValueError):
        pass
    finally:
        _onbellek["yenileniyor"] = False
    if p.model not in {m["id"] for m in bulunan}:
        bulunan.insert(0, {"id": p.model, "ad": p.model})
    if len(bulunan) > 1:  # yalnızca başarılı yanıt önbelleğe alınır
        _onbellek.update(zaman=time.time(), liste=bulunan)


def liste() -> list[dict[str, str]]:
    """Sağlayıcının sunduğu ve bu anahtarla çağrılabilen modeller, en yenisi önce.

    Hiçbir sayfa sağlayıcıyı beklemez: eldeki liste hemen döner, süresi dolduysa arka planda yenilenir.
    Henüz liste yoksa (süreç yeni başladıysa) yalnızca kurulumun varsayılanı döner ve liste arka planda dolar."""
    if (not _onbellek["liste"] or time.time() - _onbellek["zaman"] > 600) and not _onbellek.get("yenileniyor"):
        _onbellek["yenileniyor"] = True
        threading.Thread(target=_yenile, daemon=True).start()
    p = config.provider()
    return _onbellek["liste"] or [{"id": p.model, "ad": p.model}]


def varsayilan(proje: str) -> dict[str, str]:
    r = tek("select modeller from proje_ayar where proje = %s", proje) if proje else None
    ayar = (r or {}).get("modeller") or {}
    kullanilir = {m["id"] for m in liste()}
    hazir = len(kullanilir) > 1
    return {rol: ayar[rol] if ayar.get(rol) and (ayar[rol] in kullanilir if hazir else _erisim.get(ayar[rol], True)) else config.provider().model for rol, _ in ROLLER}


def sec(rol: str, secim: dict | None, proje: str) -> str:
    """Bir adımda kullanılacak modelin adı."""
    kullanilir = {m["id"] for m in liste()}
    hazir = len(kullanilir) > 1  # liste henüz dolmadıysa seçim reddedilmez; yalnızca çağrılamadığı bilinen model elenir
    for aday in ((secim or {}).get(rol), varsayilan(proje)[rol]):
        if aday and (aday in kullanilir if hazir else _erisim.get(aday, True)):
            return aday
    return config.provider().model


def gecerli(secim: dict[str, str]) -> dict[str, str]:
    """Formdan gelen seçimden yalnızca bilinen rolleri ve sağlayıcının sunduğu modelleri bırakır."""
    adlar = {m["id"] for m in liste()}
    return {rol: secim[rol] for rol, _ in ROLLER if secim.get(rol) in adlar}
