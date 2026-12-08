"""Bağdaştırıcı sözleşmesi.

Çekirdek yalnızca beş kavramı bilir: iş, belge, kod değişikliği, çalıştırma ve ortam.
Her ürün (Gitea, GitLab, GitHub, Jira, Confluence, Bitbucket) bu sözleşmeyi uygulayan bir bağdaştırıcıdır.
Çekirdek hiçbir ürünün adını bilmez: `Arac` türüyle çalışır, hatayı `AracHatasi` olarak yakalar.
Zorunlu yetenekler Protocol içinde, isteğe bağlı olanlar `yetenekler` kümesinde durur.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, field
from typing import Any, Protocol


class AracHatasi(RuntimeError):
    """Aracın reddettiği ya da karşılayamadığı istek."""


# Okuma önbelleği yalnızca sayfa gösterirken açılır. Bir işi değiştiren adımlar (onay, geri gönderme, işçinin yazdıkları)
# durumu her zaman araçtan taze okur; yoksa eski bir okumanın üstüne yazıp başkasının değişikliğini ezebilirdi.
OKUMA_ONBELLEGI: contextvars.ContextVar[bool] = contextvars.ContextVar("rota_okuma_onbellegi", default=False)


@dataclass
class Kayit:
    """İş aracındaki bir kayıt."""

    anahtar: str
    proje: str
    baslik: str
    govde: str = ""
    etiketler: list[str] = field(default_factory=list)
    acik: bool = True
    url: str = ""


@dataclass
class KodTabani:
    ad: str
    aciklama: str = ""
    ana_dal: str = "main"
    url: str = ""


@dataclass
class Degisiklik:
    """Kod aracındaki bir değişiklik isteği (PR)."""

    kod_tabani: str
    numara: int
    dal: str
    baslik: str
    durum: str  # acik | birlesti | kapali
    url: str = ""
    sha: str = ""
    eklenen: int = 0
    silinen: int = 0
    dosya: int = 0


class IsAraci(Protocol):
    urun: str
    yetenekler: set[str]

    def projeler(self) -> list[str]: ...
    def proje_adlari(self) -> dict[str, str]: ...
    def kayitlar(self, proje: str, etiket: str | None = None, acik: bool = True, kapali: bool = False) -> list[Kayit]: ...
    def kayit(self, anahtar: str) -> Kayit: ...
    def kayit_ac(self, proje: str, baslik: str, govde: str, etiketler: list[str]) -> Kayit: ...
    def kayit_guncelle(self, anahtar: str, *, baslik: str | None = None, govde: str | None = None, acik: bool | None = None) -> None: ...
    def etiketle(self, anahtar: str, etiketler: list[str]) -> None: ...
    def yorum_yaz(self, anahtar: str, metin: str) -> None: ...
    def yorumlar(self, anahtar: str) -> list[dict]: ...
    def isaret_oku(self, anahtar: str) -> dict[str, Any]: ...
    def isaret_yaz(self, anahtar: str, isaret: dict[str, Any]) -> None: ...


class BelgeAraci(Protocol):
    urun: str

    def sayfa_oku(self, proje: str, ad: str) -> str | None: ...
    def sayfa_yaz(self, proje: str, ad: str, icerik: str) -> str: ...


class KodAraci(Protocol):
    urun: str

    def kod_tabanlari(self, proje: str) -> list[KodTabani]: ...
    def dosya_oku(self, proje: str, kod_tabani: str, yol: str, dal: str | None = None) -> str | None: ...
    def agac(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]: ...
    def dosyalar(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]: ...
    def dosya_yaz(self, proje: str, kod_tabani: str, dal: str, yol: str, icerik: str, mesaj: str) -> str: ...
    def klon_adresi(self, proje: str, kod_tabani: str, *, ic: bool = False) -> str: ...
    def dal_sha(self, proje: str, kod_tabani: str, dal: str) -> str | None: ...
    def degisiklik_bul(self, proje: str, kod_tabani: str, dal: str) -> Degisiklik | None: ...
    def degisiklik_ac(self, proje: str, kod_tabani: str, dal: str, baslik: str, govde: str) -> Degisiklik: ...
    def degisiklik(self, proje: str, kod_tabani: str, numara: int) -> Degisiklik: ...
    def degisiklik_yorum(self, proje: str, kod_tabani: str, numara: int, metin: str) -> None: ...
    def degisiklik_govde(self, proje: str, kod_tabani: str, numara: int, govde: str) -> None: ...
    def birlestirilebilir(self, proje: str, kod_tabani: str, numara: int) -> bool: ...
    def birlestir(self, proje: str, kod_tabani: str, numara: int) -> None: ...


class CalistirmaAraci(Protocol):
    urun: str

    def durum_yaz(self, proje: str, kod_tabani: str, sha: str, durum: str, aciklama: str) -> None: ...
    def durum_oku(self, proje: str, kod_tabani: str, sha: str) -> str: ...


class OrtamAraci(Protocol):
    urun: str

    def release_al(self, proje: str, kod_tabani: str, etiket: str, not_: str) -> str: ...


class Arac(IsAraci, BelgeAraci, KodAraci, CalistirmaAraci, OrtamAraci, Protocol):
    """Beş kavramı tek üründen karşılayan bağdaştırıcı (Gitea, GitLab). Çekirdek bu türle çalışır."""
