"""PostgreSQL erişimi. Sistemin tek durumlu bileşeni budur."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from . import config

MIGRATIONS = Path(__file__).parent / "migrations"


_yerel = threading.local()


def _baglanti() -> psycopg.Connection:
    """İş parçacığı başına tek ve kalıcı bağlantı. Her sorguda yeniden bağlanmak, sayfa başına onlarca el sıkışma demekti."""
    conn = getattr(_yerel, "conn", None)
    if conn is None or conn.closed or getattr(_yerel, "adres", None) != config.DB_URL:
        if conn is not None and not conn.closed:
            conn.close()
        conn = psycopg.connect(config.DB_URL, row_factory=dict_row, autocommit=True)
        _yerel.conn, _yerel.adres = conn, config.DB_URL
    return conn


@contextmanager
def baglan() -> Iterator[psycopg.Connection]:
    """Bir işlem (transaction) içinde bağlantı verir; blok hatasız biterse işlenir. Kopmuş bağlantı bir kez yenilenir."""
    try:
        conn = _baglanti()
        conn.execute("select 1")
    except psycopg.OperationalError:
        _yerel.conn = None
        conn = _baglanti()
    with conn.transaction():
        yield conn


@contextmanager
def ayri_baglanti() -> Iterator[psycopg.Connection]:
    """Paylaşılmayan, taze bir bağlantı. İki ayrı oturumun birbirini nasıl gördüğünü sınamak gibi nadir durumlar için."""
    with psycopg.connect(config.DB_URL, row_factory=dict_row) as conn:
        yield conn


def sorgu(sql: str, *args: Any) -> list[dict]:
    with baglan() as c:
        cur = c.execute(sql, args)
        return cur.fetchall() if cur.description else []


def tek(sql: str, *args: Any) -> dict | None:
    rows = sorgu(sql, *args)
    return rows[0] if rows else None


def calistir(sql: str, *args: Any) -> None:
    with baglan() as c:
        c.execute(sql, args)


def goc() -> None:
    """Göç dosyalarını sırayla uygular. Her dosya tekrar çalıştırılabilir yazılır."""
    with baglan() as c:
        for f in sorted(MIGRATIONS.glob("*.sql")):
            c.execute(f.read_text(encoding="utf-8"))


def denetle(kim: str, eylem: str, konu: str, **ayrinti: Any) -> None:
    calistir("insert into denetim (kim, eylem, konu, ayrinti) values (%s, %s, %s, %s)", kim, eylem, konu, Jsonb(ayrinti))


__all__ = ["Jsonb", "baglan", "calistir", "denetle", "goc", "sorgu", "tek"]
