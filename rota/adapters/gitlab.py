"""GitLab bağdaştırıcısı: beş kavramın hepsini tek üründen karşılar (GitLab 15.7 ve sonrası, API v4).

Eşleme: proje = en üst düzey grup, iş kayıtları = gruptaki `talepler` projesinin issue'ları,
belgeler = aynı projedeki `belgeler/` klasörü, kod tabanları = grubun diğer projeleri,
değişiklik isteği = merge request, çalıştırma = commit durumları, ortam = release.

Kişinin anahtarı `api` kapsamlı bir kişisel erişim anahtarıdır. Kayıt ve değişiklik numaraları
GitLab'in proje içi numaralarıdır (iid).
"""
from __future__ import annotations

import base64
import copy
import io
import json
import re
import tarfile
import time
from typing import Any
from urllib.parse import quote

import httpx

from .. import config
from .base import OKUMA_ONBELLEGI, AracHatasi, Degisiklik, Kayit, KodTabani

ISARET_BAS = "<!-- rota-durum"
ISARET_SON = "-->"
DURUM_ADI = "rota/test"

_ISTEMCI: dict[tuple[str, str], httpx.Client] = {}
_OKUMA: dict[tuple[str, str, str], tuple[float, Any]] = {}
_AGAC: dict[tuple[str, str, str], tuple[str, dict[str, str]]] = {}
_ARSIV: dict[tuple[str, str, str], tuple[str, dict[str, str]]] = {}
_SAYIM: dict[tuple[str, str, str], tuple[int, int, int]] = {}
_BEN: dict[tuple[str, str], str] = {}


def _k(deger: str) -> str:
    """Yol parçası olarak güvenli biçim: `grup/proje` ve dosya yolları tek parça olarak gider."""
    return quote(deger, safe="")


class GitLab:
    urun = "GitLab"
    yetenekler = {"etiket", "release"}

    def __init__(self, anahtar: str, *, taban: str | None = None, kisi: str = "") -> None:
        self.taban = (taban or config.GITLAB_URL).rstrip("/")
        self.kisi = kisi
        self._anahtar = anahtar
        ortak = _ISTEMCI.get((self.taban, anahtar))
        if ortak is None:  # bağlantı açık tutulur: her sayfada yeniden el sıkışılmaz
            ortak = _ISTEMCI[(self.taban, anahtar)] = httpx.Client(base_url=self.taban + "/api/v4", headers={"PRIVATE-TOKEN": anahtar}, timeout=30)
        self._http = ortak

    # -- yardımcılar ---------------------------------------------------------
    def _is(self, yontem: str, yol: str, **kw: Any) -> Any:
        """Tek istek. Okumalar yalnızca sayfa gösterirken birkaç saniye önbellekte tutulur; herhangi bir yazma önbelleği boşaltır."""
        if yontem != "GET":
            _OKUMA.clear()
        elif OKUMA_ONBELLEGI.get():
            anahtar = (self._anahtar, yol, json.dumps(kw.get("params") or {}, sort_keys=True))
            kayitli = _OKUMA.get(anahtar)
            omur = 60 if yol.startswith("/groups") else 3
            if kayitli and time.monotonic() - kayitli[0] < omur:
                return copy.deepcopy(kayitli[1])
        r = self._http.request(yontem, yol, **kw)
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise AracHatasi(f"{yontem} {yol} -> {r.status_code}: {r.text[:300]}")
        veri = r.json() if r.content else None
        if yontem == "GET" and OKUMA_ONBELLEGI.get():
            if len(_OKUMA) > 2000:
                _OKUMA.clear()
            _OKUMA[anahtar] = (time.monotonic(), copy.deepcopy(veri))
        return veri

    @staticmethod
    def _coz(anahtar: str) -> tuple[str, int]:
        proje, _, no = anahtar.rpartition("-")
        return proje.lower(), int(no)

    @staticmethod
    def _p(proje: str, depo: str) -> str:
        return "/projects/" + _k(f"{proje}/{depo}")

    def _depo(self, proje: str) -> str:
        return self._p(proje, config.TRACKER_REPO)

    def _dis(self, adres: str) -> str:
        """Aracın kendi bildiği adres kullanıcıların gördüğü adresten farklıysa bağlantılar düzeltilir."""
        return (adres or "").replace(config.GITLAB_INTERNAL_URL, config.GITLAB_URL)

    def _kayit(self, proje: str, d: dict) -> Kayit:
        return Kayit(anahtar=f"{proje.upper()}-{d['iid']}", proje=proje, baslik=d["title"], govde=d.get("description") or "",
                     etiketler=sorted(d.get("labels") or []), acik=d["state"] == "opened", url=self._dis(d.get("web_url", "")))

    def _ana_dal(self, proje: str, kod_tabani: str) -> str:
        d = self._is("GET", self._p(proje, kod_tabani))
        if not d:
            raise AracHatasi(f"kod tabanı yok: {proje}/{kod_tabani}")
        return d.get("default_branch") or "main"

    # -- iş ------------------------------------------------------------------
    def _gruplar(self) -> list[dict]:
        return self._is("GET", "/groups", params={"top_level_only": "true", "min_access_level": 20, "per_page": 100}) or []

    def projeler(self) -> list[str]:
        return sorted(g["path"] for g in self._gruplar())

    def proje_adlari(self) -> dict[str, str]:
        return {g["path"]: (g.get("name") or g["path"]) for g in self._gruplar()}

    def kayitlar(self, proje: str, etiket: str | None = None, acik: bool = True, kapali: bool = False) -> list[Kayit]:
        q: dict[str, Any] = {"state": "closed" if kapali else ("opened" if acik else "all"), "per_page": 50}
        if etiket:
            q["labels"] = etiket
        sonuc: list[Kayit] = []  # kapanan kayıtlar birikir; son 200 tanesi taranır
        for sayfa in range(1, 5 if kapali else 2):
            parca = self._is("GET", self._depo(proje) + "/issues", params={**q, "page": sayfa}) or []
            sonuc += [self._kayit(proje, d) for d in parca]
            if len(parca) < 50:
                break
        return sonuc

    def kayit(self, anahtar: str) -> Kayit:
        proje, no = self._coz(anahtar)
        d = self._is("GET", f"{self._depo(proje)}/issues/{no}")
        if d is None:
            raise AracHatasi(f"kayıt yok: {anahtar}")
        return self._kayit(proje, d)

    def kayit_ac(self, proje: str, baslik: str, govde: str, etiketler: list[str]) -> Kayit:
        # olmayan etiketleri araç kendisi oluşturur
        d = self._is("POST", self._depo(proje) + "/issues", json={"title": baslik, "description": govde, "labels": ",".join(etiketler)})
        return self._kayit(proje, d)

    def kayit_guncelle(self, anahtar: str, *, baslik: str | None = None, govde: str | None = None, acik: bool | None = None) -> None:
        proje, no = self._coz(anahtar)
        yuk: dict[str, Any] = {}
        if baslik is not None:
            yuk["title"] = baslik
        if govde is not None:
            yuk["description"] = govde
        if acik is not None:
            yuk["state_event"] = "reopen" if acik else "close"
        if yuk:
            self._is("PUT", f"{self._depo(proje)}/issues/{no}", json=yuk)

    def etiketle(self, anahtar: str, etiketler: list[str]) -> None:
        proje, no = self._coz(anahtar)
        self._is("PUT", f"{self._depo(proje)}/issues/{no}", json={"labels": ",".join(etiketler)})

    def yorum_yaz(self, anahtar: str, metin: str) -> None:
        proje, no = self._coz(anahtar)
        self._is("POST", f"{self._depo(proje)}/issues/{no}/notes", json={"body": metin})

    def yorumlar(self, anahtar: str) -> list[dict]:
        """Kişilerin ve Rota'nın yazdığı yorumlar, eskiden yeniye. Aracın kendi olay kayıtları ("etiket ekledi" gibi) sayılmaz."""
        proje, no = self._coz(anahtar)
        notlar = self._is("GET", f"{self._depo(proje)}/issues/{no}/notes", params={"sort": "asc", "order_by": "created_at", "per_page": 100}) or []
        return [{"id": n["id"], "body": n.get("body") or "", "yazar": (n.get("author") or {}).get("username", ""), "guncellendi": n.get("updated_at") or ""}
                for n in notlar if not n.get("system")]

    # GitLab'de bir yorumu yalnızca yazarı (ya da proje yöneticisi) değiştirebilir. İşin durumunu ise sırayla farklı kişiler ve ajan yazar.
    # Bu yüzden her yazarın kendi durum yorumu olur; geçerli durum en son güncellenendir. Yorum sayısı işe dokunan kişi sayısını aşmaz.
    def _isaret_yorumlari(self, anahtar: str) -> list[dict]:
        return [y for y in self.yorumlar(anahtar) if y["body"].startswith(ISARET_BAS)]

    def isaret_oku(self, anahtar: str) -> dict[str, Any]:
        """İşin durumu iş aracının içinde, Rota'nın yazdığı durum yorumunda durur."""
        hepsi = self._isaret_yorumlari(anahtar)
        if not hepsi:
            return {}
        y = max(hepsi, key=lambda x: (x["guncellendi"], x["id"]))
        m = re.search(re.escape(ISARET_BAS) + r"\s*(\{.*\})\s*" + re.escape(ISARET_SON), y["body"], re.S)
        try:
            return json.loads(m.group(1)) if m else {}
        except json.JSONDecodeError:
            return {}

    def _ben(self) -> str:
        """Anahtarın sahibinin bu araçtaki kullanıcı adı. Rota'daki kimlikle aynı olmak zorunda değildir."""
        if (self.taban, self._anahtar) not in _BEN:
            _BEN[(self.taban, self._anahtar)] = (self._http.get("/user").json() or {}).get("username", "")
        return _BEN[(self.taban, self._anahtar)]

    def isaret_yaz(self, anahtar: str, isaret: dict[str, Any]) -> None:
        proje, no = self._coz(anahtar)
        govde = f"{ISARET_BAS}\n{json.dumps(isaret, ensure_ascii=False)}\n{ISARET_SON}\nBu yorumu Rota yönetir: işin adımı, denemeleri ve kanıtı burada durur. Elle değiştirmeyin. Birden fazla durum yorumu varsa en son güncellenen geçerlidir."
        benim = next((y for y in self._isaret_yorumlari(anahtar) if y["yazar"] == self._ben()), None)
        if benim:
            self._is("PUT", f"{self._depo(proje)}/issues/{no}/notes/{benim['id']}", json={"body": govde})
        else:
            self._is("POST", f"{self._depo(proje)}/issues/{no}/notes", json={"body": govde})

    # -- belge ---------------------------------------------------------------
    # Belgeler iş projesinde `belgeler/<ad>.md` dosyaları olarak durur.
    def _belge_yolu(self, proje: str, ad: str) -> str:
        return f"{self._depo(proje)}/repository/files/{_k(f'belgeler/{ad}.md')}"

    def sayfa_oku(self, proje: str, ad: str) -> str | None:
        d = self._is("GET", self._belge_yolu(proje, ad), params={"ref": "main"})
        return base64.b64decode(d["content"]).decode("utf-8") if d else None

    def sayfa_yaz(self, proje: str, ad: str, icerik: str) -> str:
        var = self._is("GET", self._belge_yolu(proje, ad), params={"ref": "main"})
        self._is("PUT" if var else "POST", self._belge_yolu(proje, ad), json={"branch": "main", "content": icerik, "commit_message": f"Rota: {ad}"})
        return f"{config.GITLAB_URL}/{proje}/{config.TRACKER_REPO}/-/blob/main/belgeler/{ad}.md"

    # -- kod -----------------------------------------------------------------
    def kod_tabanlari(self, proje: str) -> list[KodTabani]:
        return [
            KodTabani(ad=r["path"], aciklama=r.get("description") or "", ana_dal=r.get("default_branch") or "main", url=self._dis(r.get("web_url", "")))
            for r in self._is("GET", f"/groups/{_k(proje)}/projects", params={"per_page": 100, "simple": "true", "archived": "false", "order_by": "path", "sort": "asc"}) or []
            if r["path"] != config.TRACKER_REPO
        ]

    def dosya_oku(self, proje: str, kod_tabani: str, yol: str, dal: str | None = None) -> str | None:
        """Tek bir dosyanın içeriği; dal verilmezse ana daldan. Dosya yoksa None."""
        d = self._is("GET", f"{self._p(proje, kod_tabani)}/repository/files/{_k(yol)}", params={"ref": dal or "HEAD"})
        if not isinstance(d, dict):
            return None
        return base64.b64decode(d.get("content") or "").decode("utf-8", "replace")

    def _dal_ve_sha(self, proje: str, kod_tabani: str, dal: str | None) -> tuple[str, str]:
        dal = dal or self._ana_dal(proje, kod_tabani)
        sha = self.dal_sha(proje, kod_tabani, dal)
        if not sha:
            raise AracHatasi(f"dal yok: {kod_tabani} {dal}")
        return dal, sha

    def agac(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki dosyaların listesi: yol -> içerik özeti (blob kimliği). İçerik indirilmez; iki dalın ağacı
        karşılaştırılarak hangi dosyanın eklendiği, değiştiği ya da silindiği içerik okumadan bulunur."""
        dal, sha = self._dal_ve_sha(proje, kod_tabani, dal)
        anahtar = (proje, kod_tabani, dal)
        if _AGAC.get(anahtar, ("", {}))[0] != sha:
            bulunan: dict[str, str] = {}
            for sayfa in range(1, 101):
                parca = self._is("GET", f"{self._p(proje, kod_tabani)}/repository/tree", params={"ref": sha, "recursive": "true", "per_page": 100, "page": sayfa}) or []
                for e in parca:
                    if e.get("type") == "blob":
                        bulunan[e["path"]] = e.get("id", "")
                if len(parca) < 100:
                    break
            _AGAC[anahtar] = (sha, bulunan)
        return dict(_AGAC[anahtar][1])

    def dosyalar(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki (verilmezse ana daldaki) metin dosyaları (yol -> içerik). Tek istekle arşiv olarak alınır, dalın son commit'ine göre önbellekte tutulur."""
        dal, sha = self._dal_ve_sha(proje, kod_tabani, dal)
        anahtar = (proje, kod_tabani, dal)
        if _ARSIV.get(anahtar, ("", {}))[0] != sha:
            r = self._http.get(f"{self._p(proje, kod_tabani)}/repository/archive.tar.gz", params={"sha": sha})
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
                    bulunan[uye.name.partition("/")[2]] = ham.decode("utf-8", "replace")
            _ARSIV[anahtar] = (sha, bulunan)
        return _ARSIV[anahtar][1]

    def dosya_yaz(self, proje: str, kod_tabani: str, dal: str, yol: str, icerik: str, mesaj: str) -> str:
        """Bir dosyayı dala commit eder (varsa günceller, yoksa oluşturur). Commit, anahtarın sahibi adına atılır. Commit'in kimliğini döner."""
        var = self._is("GET", f"{self._p(proje, kod_tabani)}/repository/files/{_k(yol)}", params={"ref": dal})
        d = self._is("POST", f"{self._p(proje, kod_tabani)}/repository/commits", json={
            "branch": dal, "commit_message": mesaj, "actions": [{"action": "update" if var else "create", "file_path": yol, "content": icerik}]})
        return (d or {}).get("id", "")

    def klon_adresi(self, proje: str, kod_tabani: str, *, ic: bool = False) -> str:
        taban = config.GITLAB_INTERNAL_URL if ic else config.GITLAB_URL
        sema, _, kalan = taban.partition("://")
        return f"{sema}://{self.kisi or 'oauth2'}:{self._anahtar}@{kalan}/{proje}/{kod_tabani}.git"

    def dal_sha(self, proje: str, kod_tabani: str, dal: str) -> str | None:
        d = self._is("GET", f"{self._p(proje, kod_tabani)}/repository/branches/{_k(dal)}")
        return d["commit"]["id"] if d else None

    def _sayim(self, proje: str, kod_tabani: str, hedef: str, sha: str) -> tuple[int, int, int]:
        """Değişikliğin eklenen ve silinen satır sayısı ile dosya sayısı. Araç bunu hazır vermez; dalın hedef dalla farkından sayılır.
        (Değişiklik isteğinin kendi fark listesi arka planda hazırlandığı için açılır açılmaz boş gelebilir.)"""
        anahtar = (f"{proje}/{kod_tabani}", hedef, sha)
        if sha and anahtar not in _SAYIM:
            ekl = sil = 0
            farklar = (self._is("GET", f"{self._p(proje, kod_tabani)}/repository/compare", params={"from": hedef, "to": sha}) or {}).get("diffs") or []
            for f in farklar:
                for satir in (f.get("diff") or "").splitlines():
                    if satir.startswith("+") and not satir.startswith("+++"):
                        ekl += 1
                    elif satir.startswith("-") and not satir.startswith("---"):
                        sil += 1
            if len(_SAYIM) > 500:
                _SAYIM.clear()
            _SAYIM[anahtar] = (ekl, sil, len(farklar))
        return _SAYIM.get(anahtar, (0, 0, 0))

    def _degisiklik(self, proje: str, kod_tabani: str, d: dict) -> Degisiklik:
        durum = {"merged": "birlesti", "closed": "kapali"}.get(d["state"], "acik")
        sha = d.get("sha") or ""
        if durum == "acik":  # değişiklik isteği yeni commit'i arka planda işler; dalın kendisi her zaman günceldir
            sha = self.dal_sha(proje, kod_tabani, d["source_branch"]) or sha
        ekl, sil, dosya = self._sayim(proje, kod_tabani, d.get("target_branch") or "main", sha)
        return Degisiklik(kod_tabani=kod_tabani, numara=d["iid"], dal=d["source_branch"], baslik=d["title"], durum=durum,
                          url=self._dis(d.get("web_url", "")), sha=sha, eklenen=ekl, silinen=sil, dosya=dosya)

    def degisiklik_bul(self, proje: str, kod_tabani: str, dal: str) -> Degisiklik | None:
        for d in self._is("GET", f"{self._p(proje, kod_tabani)}/merge_requests", params={"source_branch": dal, "state": "opened", "per_page": 5}) or []:
            return self._degisiklik(proje, kod_tabani, d)
        return None

    def degisiklik_ac(self, proje: str, kod_tabani: str, dal: str, baslik: str, govde: str) -> Degisiklik:
        d = self._is("POST", f"{self._p(proje, kod_tabani)}/merge_requests", json={
            "source_branch": dal, "target_branch": self._ana_dal(proje, kod_tabani), "title": baslik, "description": govde, "remove_source_branch": True})
        return self._degisiklik(proje, kod_tabani, d)

    def degisiklik(self, proje: str, kod_tabani: str, numara: int) -> Degisiklik:
        d = self._is("GET", f"{self._p(proje, kod_tabani)}/merge_requests/{numara}")
        if d is None:
            raise AracHatasi(f"değişiklik isteği yok: {kod_tabani} !{numara}")
        return self._degisiklik(proje, kod_tabani, d)

    def degisiklik_yorum(self, proje: str, kod_tabani: str, numara: int, metin: str) -> None:
        self._is("POST", f"{self._p(proje, kod_tabani)}/merge_requests/{numara}/notes", json={"body": metin})

    def degisiklik_govde(self, proje: str, kod_tabani: str, numara: int, govde: str) -> None:
        self._is("PUT", f"{self._p(proje, kod_tabani)}/merge_requests/{numara}", json={"description": govde})

    def birlestirilebilir(self, proje: str, kod_tabani: str, numara: int) -> bool:
        """Değişiklik ana dalla çakışmadan birleşebiliyor mu? Araç bunu arka planda hesaplar, kısa süre beklenir.
        Araç dalın son commit'ini henüz işlemediyse sonuç eski hale aittir; o durumda da beklenir."""
        yol = f"{self._p(proje, kod_tabani)}/merge_requests/{numara}"
        for _ in range(15):
            d = self._is("GET", yol) or {}
            guncel = d.get("sha") == self.dal_sha(proje, kod_tabani, d.get("source_branch") or "")
            if guncel and (d.get("has_conflicts") or d.get("merge_status") == "cannot_be_merged"):
                return False
            if guncel and d.get("merge_status") == "can_be_merged":
                return True
            time.sleep(1)
        return False

    def birlestir(self, proje: str, kod_tabani: str, numara: int) -> None:
        """Dalın şu anki son commit'ini birleştirir. Araç o commit'i henüz işlemediyse eski hali birleştirmek yerine reddeder; kısa süre yeniden denenir."""
        yol = f"{self._p(proje, kod_tabani)}/merge_requests/{numara}"
        for deneme in range(15):
            d = self._is("GET", yol)
            if d is None:
                raise AracHatasi(f"değişiklik isteği yok: {kod_tabani} !{numara}")
            sha = self.dal_sha(proje, kod_tabani, d["source_branch"]) or d.get("sha")
            try:
                self._is("PUT", yol + "/merge", json={"should_remove_source_branch": True, "sha": sha})
                return
            except AracHatasi as e:
                if deneme == 14 or not any(k in str(e) for k in ("-> 409", "-> 422", "-> 405")):
                    raise
                time.sleep(1)

    # -- çalıştırma ----------------------------------------------------------
    def durum_yaz(self, proje: str, kod_tabani: str, sha: str, durum: str, aciklama: str) -> None:
        gitlab = {"success": "success", "pending": "pending", "failure": "failed", "error": "failed"}.get(durum, "pending")
        try:
            self._is("POST", f"{self._p(proje, kod_tabani)}/statuses/{sha}", json={"state": gitlab, "name": DURUM_ADI, "description": aciklama[:140]})
        except AracHatasi as e:
            if "Cannot transition" not in str(e):  # aynı durum ikinci kez yazılırsa araç reddeder; durum zaten doğrudur
                raise

    def durum_oku(self, proje: str, kod_tabani: str, sha: str) -> str:
        for d in self._is("GET", f"{self._p(proje, kod_tabani)}/repository/commits/{sha}/statuses", params={"name": DURUM_ADI}) or []:
            return {"success": "success", "failed": "failure", "canceled": "failure"}.get(d.get("status"), "pending")
        return "pending"

    # -- ortam ---------------------------------------------------------------
    def release_al(self, proje: str, kod_tabani: str, etiket: str, not_: str) -> str:
        d = self._is("POST", f"{self._p(proje, kod_tabani)}/releases", json={"tag_name": etiket, "name": etiket, "description": not_, "ref": self._ana_dal(proje, kod_tabani)})
        return self._dis(((d or {}).get("_links") or {}).get("self", ""))
