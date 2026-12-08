"""İş kuyruğu ve zamanlayıcı. Podlar birbirine bağlanmaz; bir işi satır kilidiyle tek pod alır."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Jsonb, baglan, calistir, tek


def ekle(tur: str, yuk: dict[str, Any] | None = None, *, anahtar: str | None = None, gecikme: float = 0, deneme: int = 0) -> int | None:
    """Kuyruğa iş ekler. Aynı anahtarla bekleyen ya da çalışan bir iş varsa yenisini eklemez."""
    # Zaman veritabanının saatiyle hesaplanır: işi alan sorgu da o saate bakar, makineler arası saat farkı işi geciktirmez.
    row = tek(
        """insert into is_kuyrugu (tur, yuk, anahtar, calisma_zamani, deneme) values (%s, %s, %s, now() + make_interval(secs => %s), %s)
           on conflict (anahtar) where durum in ('bekliyor', 'calisiyor') do nothing returning id""",
        tur, Jsonb(yuk or {}), anahtar, float(gecikme), deneme,
    )
    return row["id"] if row else None


def al() -> dict | None:
    """Zamanı gelmiş bir işi kilitleyip alır. Başka bir podun aldığı satırı atlar."""
    with baglan() as c:
        row = c.execute(
            """select * from is_kuyrugu where durum = 'bekliyor' and calisma_zamani <= now()
               order by calisma_zamani for update skip locked limit 1"""
        ).fetchone()
        if not row:
            return None
        c.execute(
            "update is_kuyrugu set durum = 'calisiyor', alinma = now(), nabiz = now(), deneme = deneme + 1 where id = %s",
            (row["id"],),
        )
        row["deneme"] += 1
        return row


def nabiz(is_id: int) -> None:
    calistir("update is_kuyrugu set nabiz = now() where id = %s", is_id)


def bitir(is_id: int, sonuc: dict[str, Any] | None = None) -> None:
    calistir("update is_kuyrugu set durum = 'bitti', sonuc = %s where id = %s", Jsonb(sonuc or {}), is_id)


def basarisiz(is_id: int, hata: str) -> None:
    calistir("update is_kuyrugu set durum = 'basarisiz', sonuc = %s where id = %s", Jsonb({"hata": hata[:4000]}), is_id)


def olenleri_geri_al(saniye: int = 180) -> int:
    """Nabzı kesilen çalışan işleri yeniden kuyruğa alır."""
    with baglan() as c:
        cur = c.execute(
            """update is_kuyrugu set durum = 'bekliyor', calisma_zamani = now()
               where durum = 'calisiyor' and nabiz < now() - make_interval(secs => %s)""",
            (saniye,),
        )
        return cur.rowcount


def olay_yeni_mi(olay_id: str) -> bool:
    """Aynı bildirimin ikinci kez işlenmesini önler."""
    return tek("insert into olay (id) values (%s) on conflict do nothing returning id", olay_id) is not None
