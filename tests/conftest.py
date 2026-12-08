"""Testler gerçek bir PostgreSQL'e karşı çalışır (scripts/dev_up.sh). Araç yerine bellekte duran bir sahte kullanılır.

Testler kendi veritabanını (`<ad>_test`) kullanır; geliştirme verisine dokunmaz.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import config as _config  # noqa: E402

_ASIL = _config.DB_URL
_TEST = _ASIL + "_test"
with psycopg.connect(_ASIL, autocommit=True) as _b:
    if not _b.execute("select 1 from pg_database where datname = %s", (_TEST.rsplit("/", 1)[1],)).fetchone():
        _b.execute(f'create database "{_TEST.rsplit("/", 1)[1]}"')
os.environ["ROTA_DB"] = _TEST
_config.DB_URL = _TEST
_config.TEST = True

from rota import db  # noqa: E402
from rota.adapters.base import Kayit  # noqa: E402

PROJE = "testproje"
KISILER = ["t-ayse", "t-deniz", "t-zeynep", "t-mert", "t-gul"]
GRUPLAR = {"talep": ["t-ayse"], "spec_onayi": ["t-deniz"], "kod_onayi": ["t-zeynep"], "release": ["t-mert"], "uat": ["t-gul"]}


class SahteArac:
    """İş, kod ve ortam aracının süreç için gereken kısmı, bellekte."""

    urun = "Sahte"

    def __init__(self) -> None:
        self.kayitlar_: dict[str, Kayit] = {}
        self.isaretler: dict[str, dict] = {}
        self.birlesen: list[tuple[str, int]] = []
        self.yorumlar: list[str] = []
        self.releaseler: list[str] = []

    def projeler(self):
        return [PROJE]

    def kayit_ac(self, proje, baslik, govde, etiketler):
        k = Kayit(anahtar=f"{proje.upper()}-{len(self.kayitlar_) + 1}", proje=proje, baslik=baslik, govde=govde, etiketler=list(etiketler))
        self.kayitlar_[k.anahtar] = k
        return k

    def kayit(self, anahtar):
        return self.kayitlar_[anahtar]

    def kayitlar(self, proje, etiket=None, acik=True):
        return [k for k in self.kayitlar_.values() if (not acik or k.acik) and (not etiket or etiket in k.etiketler)]

    def kayit_guncelle(self, anahtar, *, baslik=None, govde=None, acik=None):
        k = self.kayitlar_[anahtar]
        if acik is not None:
            k.acik = acik
        if govde is not None:
            k.govde = govde

    def etiketle(self, anahtar, etiketler):
        self.kayitlar_[anahtar].etiketler = list(etiketler)

    def isaret_oku(self, anahtar):
        return dict(self.isaretler.get(anahtar, {}))

    def isaret_yaz(self, anahtar, isaret):
        import json
        self.isaretler[anahtar] = json.loads(json.dumps(isaret))

    cakisiyor = False

    def birlestirilebilir(self, proje, kod_tabani, numara):
        return not self.cakisiyor

    def birlestir(self, proje, kod_tabani, numara):
        self.birlesen.append((kod_tabani, numara))

    def degisiklik_yorum(self, proje, kod_tabani, numara, metin):
        self.yorumlar.append(metin)

    def release_al(self, proje, kod_tabani, etiket, not_):
        self.releaseler.append(etiket)
        return f"http://ornek/{etiket}"


def _temizle() -> None:
    db.calistir("delete from is_kuyrugu where anahtar like %s or yuk->>'anahtar' like %s", "%TESTPROJE%", "TESTPROJE%")
    for tablo in ("grup_uye", "grup", "proje_ayar", "kod_tabani"):
        db.calistir(f"delete from {tablo} where proje = %s", PROJE)


@pytest.fixture(scope="session", autouse=True)
def sema():
    db.goc()


@pytest.fixture()
def ortam():
    _temizle()
    for k in KISILER:
        db.calistir("insert into kisi (id, ad) values (%s, %s) on conflict (id) do nothing", k, k)
    for adim, uyeler in GRUPLAR.items():
        db.calistir("insert into grup (proje, adim, ad) values (%s, %s, %s)", PROJE, adim, adim + " grubu")
        for u in uyeler:
            db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, %s, %s)", PROJE, adim, u)
    db.calistir("insert into proje_ayar (proje, yonetici) values (%s, 't-mert')", PROJE)
    yield SahteArac()
    _temizle()
