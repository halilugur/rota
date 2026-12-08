"""Bitbucket Data Center bağdaştırıcısı: kod tabanları, değişiklik istekleri, test durumu ve release (REST API 1.0).

Eşleme: proje = Bitbucket projesi (anahtarı), kod tabanı = depo, değişiklik isteği = pull request,
test durumu = commit'in derleme durumu (build status). Kişinin anahtarı bir HTTP erişim anahtarıdır (Bearer).

Bitbucket'ta "release" kavramı yoktur; UAT release bir etiket (tag) olarak alınır.
Dosya listesi içerik özeti vermez; bu yüzden bir dalın ağacında yalnızca ana dala göre değişen dosyalar özet taşır.
"""
from __future__ import annotations

import io
import re
import tarfile
from typing import Any
from urllib.parse import quote

from .. import config
from .base import AracHatasi, Degisiklik, KodTabani
from .ortak import Istemci

DURUM_ANAHTARI = "rota-test"
_KLASOR = re.compile(r"(?:\d{6} (?:blob|tree|commit) [0-9a-f]{40}\t[^\n]*\n)+")
_SAYIM: dict[tuple[str, int, str], tuple[int, int, int]] = {}
_ARSIV: dict[tuple[str, str, str], tuple[str, dict[str, str]]] = {}
_BEN: dict[tuple[str, str], str] = {}


class BitbucketDC:
    urun = "Bitbucket"
    yetenekler: set[str] = set()

    def __init__(self, anahtar: str, *, taban: str | None = None, kisi: str = "") -> None:
        self.taban = (taban or config.BITBUCKET_URL).rstrip("/")
        self.kisi = kisi
        self._anahtar = anahtar
        self._i = Istemci(self.taban, anahtar, baslik={"Authorization": f"Bearer {anahtar}", "X-Atlassian-Token": "no-check"}, yavas=("/rest/api/1.0/projects",))

    # -- yardımcılar ---------------------------------------------------------
    def _is(self, yontem: str, yol: str, **kw: Any) -> Any:
        return self._i.iste(yontem, yol, **kw)

    @staticmethod
    def _d(proje: str, kod_tabani: str) -> str:
        return f"/rest/api/1.0/projects/{proje.upper()}/repos/{kod_tabani}"

    def _sayfalar(self, yol: str, params: dict | None = None, azami: int = 20) -> list:
        """Bitbucket'ın sayfalı yanıtlarını birleştirir."""
        sonuc, bas = [], 0
        for _ in range(azami):
            d = self._is("GET", yol, params={**(params or {}), "limit": 1000, "start": bas}) or {}
            sonuc += d.get("values") or []
            if d.get("isLastPage", True) or d.get("nextPageStart") is None:
                break
            bas = d["nextPageStart"]
        return sonuc

    def _ben(self) -> str:
        """Anahtarın sahibinin Bitbucket'taki kullanıcı adı. Rota'daki kimlikle aynı olmak zorunda değildir."""
        if (self.taban, self._anahtar) not in _BEN:
            # Bitbucket, isteği yapanın adını her yanıtın başlığında bildirir
            _BEN[(self.taban, self._anahtar)] = self._i.http.get("/rest/api/1.0/application-properties").headers.get("X-AUSERNAME", "")
        return _BEN[(self.taban, self._anahtar)]

    def _ana_dal(self, proje: str, kod_tabani: str) -> str:
        d = self._is("GET", self._d(proje, kod_tabani) + "/default-branch") or self._is("GET", self._d(proje, kod_tabani) + "/branches/default")
        return (d or {}).get("displayId") or "main"

    # -- kod -----------------------------------------------------------------
    def kod_tabanlari(self, proje: str) -> list[KodTabani]:
        sonuc = []
        for r in self._sayfalar(f"/rest/api/1.0/projects/{proje.upper()}/repos"):
            if r["slug"] == config.TRACKER_REPO:
                continue
            adres = next((x["href"] for x in (r.get("links") or {}).get("self") or []), "")
            sonuc.append(KodTabani(ad=r["slug"], aciklama=r.get("description") or "", ana_dal=self._ana_dal(proje, r["slug"]), url=adres.replace(config.BITBUCKET_INTERNAL_URL, config.BITBUCKET_URL)))
        return sorted(sonuc, key=lambda k: k.ad)

    def dosya_oku(self, proje: str, kod_tabani: str, yol: str, dal: str | None = None) -> str | None:
        """Tek bir dosyanın içeriği; dal verilmezse ana daldan. Dosya yoksa None."""
        try:
            metin = self._is("GET", f"{self._d(proje, kod_tabani)}/raw/{quote(yol)}", ham=True, **({"params": {"at": f"refs/heads/{dal}"}} if dal else {}))
        except AracHatasi as e:
            if "-> 400" in str(e):  # dal yoksa
                return None
            raise
        if metin and _KLASOR.fullmatch(metin):  # yol bir klasörse Bitbucket içeriğin yerine klasörün dökümünü verir
            return None
        return metin

    def dal_sha(self, proje: str, kod_tabani: str, dal: str) -> str | None:
        for b in self._sayfalar(self._d(proje, kod_tabani) + "/branches", {"filterText": dal}, azami=2):
            if b.get("displayId") == dal:
                return b.get("latestCommit")
        return None

    def _dal_ve_sha(self, proje: str, kod_tabani: str, dal: str | None) -> tuple[str, str]:
        dal = dal or self._ana_dal(proje, kod_tabani)
        sha = self.dal_sha(proje, kod_tabani, dal)
        if not sha:
            raise AracHatasi(f"dal yok: {kod_tabani} {dal}")
        return dal, sha

    def agac(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki dosyaların listesi: yol -> içerik özeti. Bitbucket dosya listesinde özet vermez; özet yalnızca
        ana dala göre değişen dosyalarda doludur. İki dalın ağacı karşılaştırıldığında eklenen, değişen ve silinen dosyalar yine doğru çıkar."""
        ana = self._ana_dal(proje, kod_tabani)
        dal, sha = self._dal_ve_sha(proje, kod_tabani, dal)
        bulunan = {yol: "" for yol in self._sayfalar(self._d(proje, kod_tabani) + "/files", {"at": sha})}
        if dal != ana:
            for d in self._sayfalar(self._d(proje, kod_tabani) + "/compare/changes", {"from": f"refs/heads/{dal}", "to": f"refs/heads/{ana}"}):
                yol = (d.get("path") or {}).get("toString", "")
                if yol in bulunan:
                    bulunan[yol] = d.get("contentId") or d.get("type") or "degisti"
        return bulunan

    def dosyalar(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki (verilmezse ana daldaki) metin dosyaları (yol -> içerik). Tek istekle arşiv olarak alınır, dalın son commit'ine göre önbellekte tutulur."""
        dal, sha = self._dal_ve_sha(proje, kod_tabani, dal)
        anahtar = (proje, kod_tabani, dal)
        if _ARSIV.get(anahtar, ("", {}))[0] != sha:
            r = self._i.http.get(f"/rest/api/latest/projects/{proje.upper()}/repos/{kod_tabani}/archive", params={"at": sha, "format": "tgz"})
            if r.status_code >= 400:
                raise AracHatasi(f"arşiv alınamadı: {kod_tabani} -> {r.status_code}")
            bulunan: dict[str, str] = {}
            with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
                for uye in tar:
                    if not uye.isfile() or uye.size > 200_000 or len(bulunan) >= 2000:
                        continue
                    ham = tar.extractfile(uye).read()
                    if b"\0" in ham[:2000]:
                        continue  # ikili dosya
                    bulunan[uye.name.removeprefix("./")] = ham.decode("utf-8", "replace")
            _ARSIV[anahtar] = (sha, bulunan)
        return _ARSIV[anahtar][1]

    def dosya_yaz(self, proje: str, kod_tabani: str, dal: str, yol: str, icerik: str, mesaj: str) -> str:
        """Bir dosyayı dala commit eder (varsa günceller, yoksa oluşturur). Commit, anahtarın sahibi adına atılır. Commit'in kimliğini döner."""
        alanlar: dict[str, Any] = {"content": (None, icerik), "message": (None, mesaj), "branch": (None, dal)}
        if self.dosya_oku(proje, kod_tabani, yol, dal) is not None:
            alanlar["sourceCommitId"] = (None, self.dal_sha(proje, kod_tabani, dal) or "")
        try:
            d = self._is("PUT", f"{self._d(proje, kod_tabani)}/browse/{quote(yol)}", files=alanlar)
        except AracHatasi as e:
            if "FileContentUnmodifiedException" in str(e):  # içerik aynıysa Bitbucket commit atmaz; dal olduğu gibi kalır
                return self.dal_sha(proje, kod_tabani, dal) or ""
            raise
        return (d or {}).get("id", "")

    def klon_adresi(self, proje: str, kod_tabani: str, *, ic: bool = False) -> str:
        taban = config.BITBUCKET_INTERNAL_URL if ic else config.BITBUCKET_URL
        sema, _, kalan = taban.partition("://")
        return f"{sema}://{quote(self._ben(), safe='')}:{quote(self._anahtar, safe='')}@{kalan}/scm/{proje.lower()}/{kod_tabani}.git"

    # -- değişiklik isteği ----------------------------------------------------
    def _sayim(self, proje: str, kod_tabani: str, numara: int, sha: str) -> tuple[int, int, int]:
        """Değişikliğin eklenen ve silinen satır sayısı ile dosya sayısı; farktan sayılır."""
        anahtar = (f"{proje}/{kod_tabani}", numara, sha)
        if anahtar not in _SAYIM:
            fark = (self._is("GET", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}/diff", params={"contextLines": 0, "whitespace": "show"}) or {}).get("diffs") or []
            ekl = sil = 0
            for f in fark:
                for parca in f.get("hunks") or []:
                    for s in parca.get("segments") or []:
                        if s.get("type") == "ADDED":
                            ekl += len(s.get("lines") or [])
                        elif s.get("type") == "REMOVED":
                            sil += len(s.get("lines") or [])
            if len(_SAYIM) > 500:
                _SAYIM.clear()
            _SAYIM[anahtar] = (ekl, sil, len(fark))
        return _SAYIM[anahtar]

    def _degisiklik(self, proje: str, kod_tabani: str, d: dict) -> Degisiklik:
        durum = {"MERGED": "birlesti", "DECLINED": "kapali"}.get(d.get("state"), "acik")
        sha = (d.get("fromRef") or {}).get("latestCommit") or ""
        ekl, sil, dosya = self._sayim(proje, kod_tabani, d["id"], sha)
        adres = next((x["href"] for x in (d.get("links") or {}).get("self") or []), "")
        return Degisiklik(kod_tabani=kod_tabani, numara=d["id"], dal=(d.get("fromRef") or {}).get("displayId", ""), baslik=d.get("title", ""), durum=durum,
                          url=adres.replace(config.BITBUCKET_INTERNAL_URL, config.BITBUCKET_URL), sha=sha, eklenen=ekl, silinen=sil, dosya=dosya)

    def _pr(self, proje: str, kod_tabani: str, numara: int) -> dict:
        d = self._is("GET", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}")
        if d is None:
            raise AracHatasi(f"değişiklik isteği yok: {kod_tabani} #{numara}")
        return d

    def degisiklik_bul(self, proje: str, kod_tabani: str, dal: str) -> Degisiklik | None:
        for d in self._sayfalar(self._d(proje, kod_tabani) + "/pull-requests", {"state": "OPEN", "direction": "OUTGOING", "at": f"refs/heads/{dal}"}, azami=1):
            return self._degisiklik(proje, kod_tabani, d)
        return None

    def degisiklik_ac(self, proje: str, kod_tabani: str, dal: str, baslik: str, govde: str) -> Degisiklik:
        depo = {"slug": kod_tabani, "project": {"key": proje.upper()}}
        d = self._is("POST", self._d(proje, kod_tabani) + "/pull-requests", json={
            "title": baslik[:250], "description": govde, "fromRef": {"id": f"refs/heads/{dal}", "repository": depo},
            "toRef": {"id": f"refs/heads/{self._ana_dal(proje, kod_tabani)}", "repository": depo}})
        return self._degisiklik(proje, kod_tabani, d)

    def degisiklik(self, proje: str, kod_tabani: str, numara: int) -> Degisiklik:
        return self._degisiklik(proje, kod_tabani, self._pr(proje, kod_tabani, numara))

    def degisiklik_yorum(self, proje: str, kod_tabani: str, numara: int, metin: str) -> None:
        self._is("POST", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}/comments", json={"text": metin})

    def degisiklik_govde(self, proje: str, kod_tabani: str, numara: int, govde: str) -> None:
        d = self._pr(proje, kod_tabani, numara)
        self._is("PUT", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}", json={"version": d["version"], "title": d["title"], "description": govde[:32000], "reviewers": d.get("reviewers") or []})

    def birlestirilebilir(self, proje: str, kod_tabani: str, numara: int) -> bool:
        """Değişiklik ana dalla çakışmadan birleşebiliyor mu?"""
        d = self._is("GET", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}/merge") or {}
        return not d.get("conflicted") and d.get("outcome") != "CONFLICTED"

    def birlestir(self, proje: str, kod_tabani: str, numara: int) -> None:
        d = self._pr(proje, kod_tabani, numara)
        self._is("POST", f"{self._d(proje, kod_tabani)}/pull-requests/{numara}/merge", params={"version": d["version"]})
        try:  # birleşen dal silinir; silinemezse birleştirme yine de tamamdır
            self._is("DELETE", f"/rest/branch-utils/1.0/projects/{proje.upper()}/repos/{kod_tabani}/branches", json={"name": d["fromRef"]["id"], "dryRun": False})
        except AracHatasi:
            pass

    # -- çalıştırma ----------------------------------------------------------
    def durum_yaz(self, proje: str, kod_tabani: str, sha: str, durum: str, aciklama: str) -> None:
        bb = {"success": "SUCCESSFUL", "pending": "INPROGRESS"}.get(durum, "FAILED")
        self._is("POST", f"/rest/build-status/1.0/commits/{sha}", json={"state": bb, "key": DURUM_ANAHTARI, "name": "rota/test", "url": config.PUBLIC_URL, "description": aciklama[:250]})

    def durum_oku(self, proje: str, kod_tabani: str, sha: str) -> str:
        for d in self._sayfalar(f"/rest/build-status/1.0/commits/{sha}", azami=1):
            if d.get("key") == DURUM_ANAHTARI:
                return {"SUCCESSFUL": "success", "FAILED": "failure"}.get(d.get("state"), "pending")
        return "pending"

    # -- ortam ---------------------------------------------------------------
    def release_al(self, proje: str, kod_tabani: str, etiket: str, not_: str) -> str:
        _, sha = self._dal_ve_sha(proje, kod_tabani, None)
        self._is("POST", self._d(proje, kod_tabani) + "/tags", json={"name": etiket, "startPoint": sha, "message": not_ or etiket})
        return f"{self.taban}/projects/{proje.upper()}/repos/{kod_tabani}/commits?until={quote('refs/tags/' + etiket, safe='')}"
