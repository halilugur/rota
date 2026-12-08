"""Gitea bağdaştırıcısı: beş kavramın hepsini tek üründen karşılar.

Eşleme: proje = organizasyon, iş kayıtları = `talepler` deposunun issue'ları,
belgeler = aynı depodaki `belgeler/` klasörü, kod tabanları = organizasyonun diğer depoları,
çalıştırma = commit durumları, ortam = release.
"""
from __future__ import annotations

import time
import base64
import copy
import io
import tarfile
import json
import re
from typing import Any

import httpx

from .. import config
from .base import OKUMA_ONBELLEGI, AracHatasi, Degisiklik, Kayit, KodTabani

ISARET_BAS = "<!-- rota-durum"
ISARET_SON = "-->"
ETIKET_RENK = "#8a8177"


_ISTEMCI: dict[tuple[str, str], httpx.Client] = {}
_OKUMA: dict[tuple[str, str, str], tuple[float, Any]] = {}
_YAVAS_DEGISEN = {"/user/orgs"}
_AGAC: dict[tuple[str, str, str], tuple[str, dict[str, str]]] = {}
_ARSIV: dict[tuple[str, str, str], tuple[str, dict[str, str]]] = {}


GiteaHata = AracHatasi  # eski ad; çekirdek AracHatasi yakalar


class Gitea:
    urun = "Gitea"
    yetenekler = {"etiket", "release"}

    def __init__(self, anahtar: str, *, taban: str | None = None, kisi: str = "") -> None:
        self.taban = (taban or config.GITEA_URL).rstrip("/")
        self.kisi = kisi
        self._anahtar = anahtar
        ortak = _ISTEMCI.get((self.taban, anahtar))
        if ortak is None:  # bağlantı açık tutulur: her sayfada yeniden el sıkışılmaz
            ortak = _ISTEMCI[(self.taban, anahtar)] = httpx.Client(base_url=self.taban + "/api/v1", headers={"Authorization": f"token {anahtar}"}, timeout=30)
        self._http = ortak

    # -- yardımcılar ---------------------------------------------------------
    def _is(self, yontem: str, yol: str, **kw: Any) -> Any:
        """Tek istek. Okumalar birkaç saniye önbellekte tutulur: bir sayfa aynı kaydı ve aynı listeyi birkaç kez ister.
        Yalnızca sayfa gösterirken kullanılır (OKUMA_ONBELLEGI). Herhangi bir yazma bütün önbelleği boşaltır;
        başka bir sürecin (işçinin) yazdığı değişiklik ekranda en geç birkaç saniyede görünür."""
        if yontem != "GET":
            _OKUMA.clear()
        elif OKUMA_ONBELLEGI.get():
            anahtar = (self._anahtar, yol, json.dumps(kw.get("params") or {}, sort_keys=True))
            kayitli = _OKUMA.get(anahtar)
            omur = 60 if yol in _YAVAS_DEGISEN or yol.startswith("/orgs/") else 3
            if kayitli and time.monotonic() - kayitli[0] < omur:
                return copy.deepcopy(kayitli[1])
        r = self._http.request(yontem, yol, **kw)
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise GiteaHata(f"{yontem} {yol} -> {r.status_code}: {r.text[:300]}")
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

    def _depo(self, proje: str) -> str:
        return f"/repos/{proje}/{config.TRACKER_REPO}"

    def _kayit(self, proje: str, d: dict) -> Kayit:
        return Kayit(
            anahtar=f"{proje.upper()}-{d['number']}", proje=proje, baslik=d["title"], govde=d.get("body") or "",
            etiketler=[x["name"] for x in d.get("labels") or []], acik=d["state"] == "open",
            url=d.get("html_url", "").replace(config.GITEA_INTERNAL_URL, config.GITEA_URL),
        )

    # -- iş ------------------------------------------------------------------
    def projeler(self) -> list[str]:
        return sorted(o["username"] for o in self._is("GET", "/user/orgs") or [])

    def proje_adlari(self) -> dict[str, str]:
        return {o["username"]: (o.get("full_name") or o["username"]) for o in self._is("GET", "/user/orgs") or []}

    def kayitlar(self, proje: str, etiket: str | None = None, acik: bool = True, kapali: bool = False) -> list[Kayit]:
        q: dict[str, Any] = {"state": "closed" if kapali else ("open" if acik else "all"), "type": "issues", "limit": 50}
        if etiket:
            q["labels"] = etiket
        if not kapali:
            return [self._kayit(proje, d) for d in self._is("GET", self._depo(proje) + "/issues", params=q) or []]
        sonuc: list[Kayit] = []  # kapanan kayıtlar birikir; son 200 tanesi taranır
        for sayfa in range(1, 5):
            parca = self._is("GET", self._depo(proje) + "/issues", params={**q, "page": sayfa}) or []
            sonuc += [self._kayit(proje, d) for d in parca]
            if len(parca) < 50:
                break
        return sonuc

    def kayit(self, anahtar: str) -> Kayit:
        proje, no = self._coz(anahtar)
        d = self._is("GET", f"{self._depo(proje)}/issues/{no}")
        if d is None:
            raise GiteaHata(f"kayıt yok: {anahtar}")
        return self._kayit(proje, d)

    def _etiket_idleri(self, proje: str, adlar: list[str]) -> list[int]:
        var = {x["name"]: x["id"] for x in self._is("GET", self._depo(proje) + "/labels", params={"limit": 100}) or []}
        for ad in adlar:
            if ad not in var:
                var[ad] = self._is("POST", self._depo(proje) + "/labels", json={"name": ad, "color": ETIKET_RENK})["id"]
        return [var[a] for a in adlar]

    def kayit_ac(self, proje: str, baslik: str, govde: str, etiketler: list[str]) -> Kayit:
        d = self._is("POST", self._depo(proje) + "/issues", json={"title": baslik, "body": govde, "labels": self._etiket_idleri(proje, etiketler)})
        return self._kayit(proje, d)

    def kayit_guncelle(self, anahtar: str, *, baslik: str | None = None, govde: str | None = None, acik: bool | None = None) -> None:
        proje, no = self._coz(anahtar)
        yuk: dict[str, Any] = {}
        if baslik is not None:
            yuk["title"] = baslik
        if govde is not None:
            yuk["body"] = govde
        if acik is not None:
            yuk["state"] = "open" if acik else "closed"
        if yuk:
            self._is("PATCH", f"{self._depo(proje)}/issues/{no}", json=yuk)

    def etiketle(self, anahtar: str, etiketler: list[str]) -> None:
        proje, no = self._coz(anahtar)
        self._is("PUT", f"{self._depo(proje)}/issues/{no}/labels", json={"labels": self._etiket_idleri(proje, etiketler)})

    def yorum_yaz(self, anahtar: str, metin: str) -> None:
        proje, no = self._coz(anahtar)
        self._is("POST", f"{self._depo(proje)}/issues/{no}/comments", json={"body": metin})

    def yorumlar(self, anahtar: str) -> list[dict]:
        proje, no = self._coz(anahtar)
        return self._is("GET", f"{self._depo(proje)}/issues/{no}/comments") or []

    def _isaret_yorumu(self, anahtar: str) -> dict | None:
        for y in self.yorumlar(anahtar):
            if (y.get("body") or "").startswith(ISARET_BAS):
                return y
        return None

    def isaret_oku(self, anahtar: str) -> dict[str, Any]:
        """İşin durumu iş aracının içinde, Rota'nın yazdığı tek bir yorumda durur."""
        y = self._isaret_yorumu(anahtar)
        if not y:
            return {}
        m = re.search(re.escape(ISARET_BAS) + r"\s*(\{.*\})\s*" + re.escape(ISARET_SON), y["body"], re.S)
        try:
            return json.loads(m.group(1)) if m else {}
        except json.JSONDecodeError:
            return {}

    def isaret_yaz(self, anahtar: str, isaret: dict[str, Any]) -> None:
        proje, no = self._coz(anahtar)
        govde = f"{ISARET_BAS}\n{json.dumps(isaret, ensure_ascii=False)}\n{ISARET_SON}\nBu yorumu Rota yönetir: işin adımı, denemeleri ve kanıtı burada durur. Elle değiştirmeyin."
        y = self._isaret_yorumu(anahtar)
        if y:
            self._is("PATCH", f"{self._depo(proje)}/issues/comments/{y['id']}", json={"body": govde})
        else:
            self._is("POST", f"{self._depo(proje)}/issues/{no}/comments", json={"body": govde})

    # -- belge ---------------------------------------------------------------
    # Belgeler iş deposunda `belgeler/<ad>.md` dosyaları olarak durur.
    def _belge_yolu(self, proje: str, ad: str) -> str:
        return f"{self._depo(proje)}/contents/belgeler/{ad}.md"

    def sayfa_oku(self, proje: str, ad: str) -> str | None:
        d = self._is("GET", self._belge_yolu(proje, ad))
        return base64.b64decode(d["content"]).decode("utf-8") if d else None

    def sayfa_yaz(self, proje: str, ad: str, icerik: str) -> str:
        yuk = {"content": base64.b64encode(icerik.encode("utf-8")).decode("ascii"), "message": f"Rota: {ad}", "branch": "main"}
        var = self._is("GET", self._belge_yolu(proje, ad))
        if var:
            self._is("PUT", self._belge_yolu(proje, ad), json={**yuk, "sha": var["sha"]})
        else:
            self._is("POST", self._belge_yolu(proje, ad), json=yuk)
        return f"{config.GITEA_URL}/{proje}/{config.TRACKER_REPO}/src/branch/main/belgeler/{ad}.md"

    # -- kod -----------------------------------------------------------------
    def kod_tabanlari(self, proje: str) -> list[KodTabani]:
        return [
            KodTabani(ad=r["name"], aciklama=r.get("description") or "", ana_dal=r.get("default_branch") or "main", url=r.get("html_url", "").replace(config.GITEA_INTERNAL_URL, config.GITEA_URL))
            for r in self._is("GET", f"/orgs/{proje}/repos", params={"limit": 50}) or []
            if r["name"] != config.TRACKER_REPO
        ]

    def dosya_oku(self, proje: str, kod_tabani: str, yol: str, dal: str | None = None) -> str | None:
        """Tek bir dosyanın içeriği; dal verilmezse ana daldan. Dosya yoksa None."""
        d = self._is("GET", f"/repos/{proje}/{kod_tabani}/contents/{yol}", **({"params": {"ref": dal}} if dal else {}))
        if not isinstance(d, dict) or d.get("type") not in (None, "file"):
            return None
        return base64.b64decode(d.get("content") or "").decode("utf-8", "replace")

    def agac(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki dosyaların listesi: yol -> içerik özeti (blob kimliği). İçerik indirilmez, bu yüzden hızlıdır;
        iki dalın ağacı karşılaştırılarak hangi dosyanın eklendiği, değiştiği ya da silindiği içerik okumadan bulunur.
        `dosyalar` ise bütün içeriği arşiv olarak indirir ve araç her yeni commit'te arşivi yeniden üretirken yaklaşık bir saniye bekletir."""
        dal = dal or next((k.ana_dal for k in self.kod_tabanlari(proje) if k.ad == kod_tabani), None)
        sha = self.dal_sha(proje, kod_tabani, dal) if dal else None
        if not sha:
            raise GiteaHata(f"dal yok: {kod_tabani} {dal or ''}")
        anahtar = (proje, kod_tabani, dal)
        if _AGAC.get(anahtar, ("", {}))[0] != sha:
            bulunan: dict[str, str] = {}
            for sayfa in range(1, 21):
                d = self._is("GET", f"/repos/{proje}/{kod_tabani}/git/trees/{sha}", params={"recursive": "true", "per_page": 1000, "page": sayfa}) or {}
                for e in d.get("tree") or []:
                    if e.get("type") == "blob":
                        bulunan[e["path"]] = e.get("sha", "")
                if not d.get("truncated") or not d.get("tree"):
                    break
            _AGAC[anahtar] = (sha, bulunan)
        return dict(_AGAC[anahtar][1])

    def dosyalar(self, proje: str, kod_tabani: str, dal: str | None = None) -> dict[str, str]:
        """Bir daldaki (verilmezse ana daldaki) metin dosyaları (yol -> içerik). Tek istekle arşiv olarak alınır, dalın son commit'ine göre önbellekte tutulur."""
        dal = dal or next((k.ana_dal for k in self.kod_tabanlari(proje) if k.ad == kod_tabani), None)
        sha = self.dal_sha(proje, kod_tabani, dal) if dal else None
        if not sha:
            raise GiteaHata(f"dal yok: {kod_tabani} {dal or ''}")
        anahtar = (proje, kod_tabani, dal)
        if _ARSIV.get(anahtar, ("", {}))[0] != sha:
            r = self._http.get(f"/repos/{proje}/{kod_tabani}/archive/{sha}.tar.gz")
            if r.status_code >= 400:
                raise GiteaHata(f"arşiv alınamadı: {kod_tabani} -> {r.status_code}")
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
        adres = f"/repos/{proje}/{kod_tabani}/contents/{yol}"
        eski = self._is("GET", adres, params={"ref": dal})
        govde = {"content": base64.b64encode(icerik.encode("utf-8")).decode("ascii"), "message": mesaj, "branch": dal}
        if isinstance(eski, dict) and eski.get("sha"):
            d = self._is("PUT", adres, json={**govde, "sha": eski["sha"]})
        else:
            d = self._is("POST", adres, json=govde)
        return ((d or {}).get("commit") or {}).get("sha", "")

    def klon_adresi(self, proje: str, kod_tabani: str, *, ic: bool = False) -> str:
        taban = config.GITEA_INTERNAL_URL if ic else config.GITEA_URL
        sema, _, kalan = taban.partition("://")
        return f"{sema}://{self.kisi or 'rota'}:{self._anahtar}@{kalan}/{proje}/{kod_tabani}.git"

    def dal_sha(self, proje: str, kod_tabani: str, dal: str) -> str | None:
        d = self._is("GET", f"/repos/{proje}/{kod_tabani}/branches/{dal}")
        return d["commit"]["id"] if d else None

    def _degisiklik(self, kod_tabani: str, d: dict) -> Degisiklik:
        durum = "birlesti" if d.get("merged") else ("acik" if d["state"] == "open" else "kapali")
        return Degisiklik(
            kod_tabani=kod_tabani, numara=d["number"], dal=d["head"]["ref"], baslik=d["title"], durum=durum,
            url=d.get("html_url", "").replace(config.GITEA_INTERNAL_URL, config.GITEA_URL), sha=d["head"].get("sha", ""),
            eklenen=d.get("additions") or 0, silinen=d.get("deletions") or 0, dosya=d.get("changed_files") or 0,
        )

    def degisiklik_bul(self, proje: str, kod_tabani: str, dal: str) -> Degisiklik | None:
        for d in self._is("GET", f"/repos/{proje}/{kod_tabani}/pulls", params={"state": "all", "limit": 50}) or []:
            if d["head"]["ref"] == dal and d["state"] == "open":
                return self._degisiklik(kod_tabani, d)
        return None

    def degisiklik_ac(self, proje: str, kod_tabani: str, dal: str, baslik: str, govde: str) -> Degisiklik:
        ana = next((k.ana_dal for k in self.kod_tabanlari(proje) if k.ad == kod_tabani), "main")
        d = self._is("POST", f"/repos/{proje}/{kod_tabani}/pulls", json={"head": dal, "base": ana, "title": baslik, "body": govde})
        return self._degisiklik(kod_tabani, d)

    def degisiklik(self, proje: str, kod_tabani: str, numara: int) -> Degisiklik:
        return self._degisiklik(kod_tabani, self._is("GET", f"/repos/{proje}/{kod_tabani}/pulls/{numara}"))

    def degisiklik_yorum(self, proje: str, kod_tabani: str, numara: int, metin: str) -> None:
        self._is("POST", f"/repos/{proje}/{kod_tabani}/issues/{numara}/comments", json={"body": metin})

    def degisiklik_govde(self, proje: str, kod_tabani: str, numara: int, govde: str) -> None:
        self._is("PATCH", f"/repos/{proje}/{kod_tabani}/pulls/{numara}", json={"body": govde})

    def birlestirilebilir(self, proje: str, kod_tabani: str, numara: int) -> bool:
        """Değişiklik ana dalla çakışmadan birleşebiliyor mu? Araç bunu arka planda hesaplar, kısa süre beklenir."""
        for _ in range(5):
            d = self._is("GET", f"/repos/{proje}/{kod_tabani}/pulls/{numara}")
            if d.get("mergeable"):
                return True
            time.sleep(1)
        return False

    def birlestir(self, proje: str, kod_tabani: str, numara: int) -> None:
        self._is("POST", f"/repos/{proje}/{kod_tabani}/pulls/{numara}/merge", json={"Do": "merge", "delete_branch_after_merge": True})

    # -- çalıştırma ----------------------------------------------------------
    def durum_yaz(self, proje: str, kod_tabani: str, sha: str, durum: str, aciklama: str) -> None:
        self._is("POST", f"/repos/{proje}/{kod_tabani}/statuses/{sha}", json={"state": durum, "context": "rota/test", "description": aciklama[:140]})

    def durum_oku(self, proje: str, kod_tabani: str, sha: str) -> str:
        d = self._is("GET", f"/repos/{proje}/{kod_tabani}/commits/{sha}/status")
        return (d or {}).get("state") or "pending"

    # -- ortam ---------------------------------------------------------------
    def release_al(self, proje: str, kod_tabani: str, etiket: str, not_: str) -> str:
        d = self._is("POST", f"/repos/{proje}/{kod_tabani}/releases", json={"tag_name": etiket, "name": etiket, "body": not_})
        return (d or {}).get("html_url", "").replace(config.GITEA_INTERNAL_URL, config.GITEA_URL)
