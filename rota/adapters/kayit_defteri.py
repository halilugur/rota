"""Kişiye göre bağdaştırıcı verir.

İş, belge ve kod sağlayıcıları birbirinden bağımsızdır (ROTA_ISSUE_PROVIDER, ROTA_DOCS_PROVIDER, ROTA_CODE_PROVIDER);
her biri için kişinin kendi erişim anahtarı kullanılır, ajan işleri dar yetkili servis hesabıyla yapılır.
Başka bir ürün eklemek, bağdaştırıcısını yazıp URUNLER içine kaydetmek demektir.
"""
from __future__ import annotations

from .. import config
from ..db import sorgu
from .base import Arac
from .birlesik import ROLLER, Birlesik

URUNLER = {"gitea": ("gitea", "Gitea"), "gitlab": ("gitlab", "GitLab"), "jira-dc": ("jira_dc", "JiraDC"), "bitbucket-dc": ("bitbucket_dc", "BitbucketDC"), "confluence-dc": ("confluence_dc", "ConfluenceDC")}  # ayar değeri -> (modül, sınıf)


class AnahtarYok(RuntimeError):
    pass


def sinif(urun: str) -> type:
    if urun not in URUNLER:
        raise RuntimeError(f"Sağlayıcı tanınmıyor: {urun}. Geçerli değerler: {', '.join(sorted(URUNLER))}.")
    modul, ad = URUNLER[urun]
    return getattr(__import__(f"{__package__}.{modul}", fromlist=[ad]), ad)


def urun_adlari() -> dict[str, str]:
    """Rol başına ürünün görünen adı (anahtar tanımlama ekranı için)."""
    return {rol: sinif(config.PROVIDERS[rol]).urun for rol, _ in ROLLER}


def eksik_anahtarlar(kisi: str) -> list[str]:
    var = {r["arac"] for r in sorgu("select arac from kisi_anahtar where kisi = %s", kisi)}
    return [rol for rol, _ in ROLLER if rol not in var]


def kisi_icin(kisi: str) -> Arac:
    anahtar = {r["arac"]: r["anahtar"] for r in sorgu("select arac, anahtar from kisi_anahtar where kisi = %s", kisi)}
    if any(rol not in anahtar for rol, _ in ROLLER):
        raise AnahtarYok(f"{kisi} için araç erişimi eksik")
    return Birlesik(*(sinif(config.PROVIDERS[rol])(anahtar[rol], kisi=kisi) for rol, _ in ROLLER), kisi=kisi)


def ajan_icin() -> Arac:
    return kisi_icin(config.AGENT_USER)
