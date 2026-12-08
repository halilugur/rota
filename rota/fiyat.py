"""Token harcamasının dolar karşılığı.

Fiyatlar sağlayıcının yayımladığı liste fiyatlarıdır (1 milyon token başına dolar: girdi, çıktı).
Kaynak: https://docs.z.ai/guides/overview/pricing, 8 Aralık 2026'da okundu. Sağlayıcı fiyat değiştirirse ya da başka
bir sağlayıcı kullanılırsa ROTA_MODEL_PRICES ortam değişkeniyle ezilir: {"model-adi": [girdi, cikti], ...}

Gösterilen tutar bir tahmindir, fatura değildir:
- Abonelik planında gerçek ödeme token başına değildir.
- Ajan işlerinde önbellekten okunan girdi de tam girdi fiyatıyla sayılır; gerçek tutar daha düşük olabilir.
"""
from __future__ import annotations

import json
import os

from .db import sorgu

LISTE: dict[str, tuple[float, float]] = {
    "glm-5.4": (1.4, 4.4), "glm-5.3": (1.4, 4.4), "glm-5.2": (1.4, 4.4), "glm-5.1": (1.4, 4.4), "glm-5": (1.0, 3.2),
    "glm-5.3-flash": (0.15, 0.50), "glm-5.3-flashx": (0.37, 1.25), "glm-5.3-flashx-legal": (0.37, 1.25),
    "glm-4.7": (0.6, 2.2), "glm-4.6": (0.6, 2.2), "glm-4.5": (0.6, 2.2), "glm-4.5-air": (0.2, 1.1),
}


def fiyatlar() -> dict[str, tuple[float, float]]:
    tablo = dict(LISTE)
    try:
        for model, (girdi, cikti) in json.loads(os.environ.get("ROTA_MODEL_PRICES") or "{}").items():
            tablo[model.lower()] = (float(girdi), float(cikti))
    except (ValueError, TypeError):
        pass
    return tablo


def tutar(satirlar: list[dict]) -> float | None:
    """Model başına girdi ve çıktı toplamlarından dolar tutarı. Fiyatı bilinmeyen bir model varsa None döner: eksik bir tutar göstermek yanıltır."""
    tablo, toplam = fiyatlar(), 0.0
    for s in satirlar:
        f = tablo.get(str(s["model"]).lower())
        if f is None:
            if s["girdi"] or s["cikti"]:
                return None
            continue
        toplam += s["girdi"] / 1_000_000 * f[0] + s["cikti"] / 1_000_000 * f[1]
    return toplam


def kayit_tutari(anahtar: str) -> float | None:
    return tutar(sorgu("select model, coalesce(sum(girdi), 0) as girdi, coalesce(sum(cikti), 0) as cikti from harcama where kayit = %s group by model", anahtar))


def yaz(dolar: float | None) -> str:
    """Tutarı ekranda gösterilecek biçime çevirir; fiyat bilinmiyorsa boş döner."""
    if dolar is None:
        return ""
    if 0 < dolar < 0.01:
        return "0,01 $'dan az"
    return (f"{dolar:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".")) + " $"
