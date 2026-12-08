"""Kimlik. Podlar durumsuzdur: oturum sunucuda tutulmaz, imzalı bir çerezde taşınır.

ROTA_AUTH=dev  : kişi sağ üstteki listeden seçilir (yalnızca geliştirme).
ROTA_AUTH=oidc : OpenID Connect yetkilendirme kodu akışı (Keycloak ve uyumlu her sağlayıcı).

OIDC ayarları:
  ROTA_OIDC_ISSUER           sağlayıcının adresi; Keycloak'ta https://kimlik.ornek.com/realms/<realm>
  ROTA_OIDC_ISSUER_INTERNAL  sunucu sağlayıcıya başka bir adresten erişiyorsa o adres (isteğe bağlı)
  ROTA_OIDC_CLIENT_ID        istemci kimliği (varsayılan: rota)
  ROTA_OIDC_CLIENT_SECRET    gizli istemcinin anahtarı; boşsa açık istemci sayılır, PKCE her iki durumda da kullanılır
  ROTA_OIDC_SCOPE            istenen kapsamlar (varsayılan: openid profile email)
  ROTA_OIDC_USER_CLAIM       kişi kimliğinin okunacağı alan (varsayılan: preferred_username); araçtaki kullanıcı adıyla aynı olmalıdır
  ROTA_OIDC_NAME             giriş düğmesinde görünen ad, ör. "Şirket SSO"; boşsa düğme "Kurum hesabınızla giriş yap" der
  ROTA_OIDC_ROLE             doluysa yalnızca bu role ya da gruba sahip kişiler girebilir
  ROTA_PUBLIC_URL            Rota'nın kullanıcıların gördüğü adresi; ters vekil arkasında gereklidir
  ROTA_SECRET                oturum çerezini imzalayan anahtar; en az 32 karakter
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from . import config
from .db import calistir, tek

MOD = os.environ.get("ROTA_AUTH", "dev")
ISSUER = os.environ.get("ROTA_OIDC_ISSUER", "").rstrip("/")
ISSUER_IC = os.environ.get("ROTA_OIDC_ISSUER_INTERNAL", "").rstrip("/") or ISSUER
CLIENT_ID = os.environ.get("ROTA_OIDC_CLIENT_ID", "rota")
CLIENT_SECRET = os.environ.get("ROTA_OIDC_CLIENT_SECRET", "")
KAPSAM = os.environ.get("ROTA_OIDC_SCOPE", "openid profile email")
KISI_ALANI = os.environ.get("ROTA_OIDC_USER_CLAIM", "preferred_username")
ROL = os.environ.get("ROTA_OIDC_ROLE", "")
SAGLAYICI_ADI = os.environ.get("ROTA_OIDC_NAME", "")  # giriş düğmesinde görünen ad; boşsa "Kurum hesabınızla giriş yap"
DIS_ADRES = os.environ.get("ROTA_PUBLIC_URL", "").rstrip("/")
GIZLI = os.environ.get("ROTA_SECRET", "") or "yalnizca-gelistirme"
CEREZ = "rota_oturum"
DURUM_CEREZI = "rota_durum"
BELIRTEC_CEREZI = "rota_kb"  # çıkışta sağlayıcıya gösterilen kimlik belirteci
OMUR = 8 * 3600
IMZALAR = {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"}  # yalnızca açık anahtarlı imzalar


class GirisHatasi(Exception):
    """Giriş tamamlanamadı; ileti kullanıcıya gösterilir."""


@dataclass(frozen=True)
class Giris:
    kisi: str
    sonra: str
    kimlik_belirteci: str


def ayarlari_denetle() -> None:
    """OIDC modunda eksik ya da güvensiz ayarla başlamayı reddeder."""
    if MOD not in ("dev", "oidc"):
        raise RuntimeError("ROTA_AUTH yalnızca dev ya da oidc olabilir.")
    if MOD != "oidc":
        return
    if not ISSUER:
        raise RuntimeError("ROTA_AUTH=oidc için ROTA_OIDC_ISSUER gereklidir.")
    if len(os.environ.get("ROTA_SECRET", "")) < 32:
        raise RuntimeError("ROTA_AUTH=oidc için ROTA_SECRET en az 32 karakter olmalıdır.")


def imzala(veri: dict) -> str:
    govde = base64.urlsafe_b64encode(json.dumps(veri, separators=(",", ":")).encode()).decode().rstrip("=")
    imza = hmac.new(GIZLI.encode(), govde.encode(), hashlib.sha256).hexdigest()
    return f"{govde}.{imza}"


def dogrula(deger: str | None) -> dict | None:
    if not deger or "." not in deger:
        return None
    govde, imza = deger.rsplit(".", 1)
    if not hmac.compare_digest(imza, hmac.new(GIZLI.encode(), govde.encode(), hashlib.sha256).hexdigest()):
        return None
    try:
        veri = json.loads(base64.urlsafe_b64decode(govde + "=" * (-len(govde) % 4)))
    except (ValueError, json.JSONDecodeError):
        return None
    return veri if veri.get("son", 0) > time.time() else None


def oturum_cerezi(kisi: str) -> str:
    return imzala({"kisi": kisi, "son": int(time.time()) + OMUR})


def kisi_oku(cerezler: dict[str, str]) -> str | None:
    """İstekteki çerezlerden kişiyi bulur. Tanınmıyorsa None döner."""
    if MOD == "dev":
        return cerezler.get("rota_kisi") or "zeynep"
    veri = dogrula(cerezler.get(CEREZ))
    return veri["kisi"] if veri else None


def guvenli_yol(yol: str | None) -> str:
    """Girişten sonra dönülecek yer yalnızca Rota'nın kendi sayfası olabilir."""
    if not yol or not yol.startswith("/") or yol.startswith("//") or "\\" in yol or any(ord(c) < 32 for c in yol) or yol.startswith("/giris") or yol.startswith("/cik"):
        return "/sirada"
    return yol


# -- Sağlayıcı ---------------------------------------------------------------
_KESIF: tuple[float, dict] | None = None
_ANAHTARLAR: jwt.PyJWKClient | None = None


def _ic(adres: str) -> str:
    """Sunucunun sağlayıcıya eriştiği adres."""
    return adres.replace(ISSUER, ISSUER_IC, 1) if adres.startswith(ISSUER) else adres


def _dis(adres: str) -> str:
    """Kullanıcının tarayıcısının gittiği adres."""
    return adres.replace(ISSUER_IC, ISSUER, 1) if adres.startswith(ISSUER_IC) else adres


def _kesif() -> dict:
    global _KESIF
    if _KESIF and time.time() - _KESIF[0] < 3600:
        return _KESIF[1]
    r = httpx.get(ISSUER_IC + "/.well-known/openid-configuration", timeout=10)
    r.raise_for_status()
    k = r.json()
    if _dis(k.get("issuer", "").rstrip("/")) != ISSUER:
        raise GirisHatasi("Kimlik sağlayıcısının adresi ayarlanan adresle uyuşmuyor.")
    _KESIF = (time.time(), k)
    return k


def _imza_anahtari(belirtec: str):
    global _ANAHTARLAR
    if _ANAHTARLAR is None:
        _ANAHTARLAR = jwt.PyJWKClient(_ic(_kesif()["jwks_uri"]), cache_keys=True, lifespan=3600, timeout=10)
    return _ANAHTARLAR.get_signing_key_from_jwt(belirtec).key


def _belirtec_al(veri: dict) -> dict:
    r = httpx.post(_ic(_kesif()["token_endpoint"]), data=veri, timeout=15)
    if r.status_code != 200:
        raise GirisHatasi("Kimlik sağlayıcısı giriş kodunu kabul etmedi.")
    return r.json()


def _kullanici_bilgisi(erisim: str) -> dict:
    uc = _kesif().get("userinfo_endpoint")
    if not uc or not erisim:
        return {}
    r = httpx.get(_ic(uc), headers={"Authorization": f"Bearer {erisim}"}, timeout=15)
    return r.json() if r.status_code == 200 else {}


def _coz(belirtec: str, *, kitle: bool) -> dict:
    """Belirtecin imzasını, sağlayıcısını ve süresini doğrular."""
    algoritmalar = sorted(IMZALAR & set(_kesif().get("id_token_signing_alg_values_supported") or ["RS256"])) or ["RS256"]
    return jwt.decode(belirtec, _imza_anahtari(belirtec), algorithms=algoritmalar, issuer=ISSUER, leeway=30,
                      audience=CLIENT_ID if kitle else None, options={"require": ["exp", "iat", "sub"], "verify_aud": kitle})


def _roller(*kaynaklar: dict) -> set[str]:
    """Keycloak'ın realm ve istemci rolleri ile yaygın `roles` ve `groups` alanları."""
    r: set[str] = set()
    for k in kaynaklar:
        for alan in (k.get("roles"), (k.get("realm_access") or {}).get("roles"), ((k.get("resource_access") or {}).get(CLIENT_ID) or {}).get("roles")):
            if isinstance(alan, list):
                r.update(str(x) for x in alan)
        if isinstance(k.get("groups"), list):
            r.update(str(x).lstrip("/") for x in k["groups"])
    return r


# -- Akış --------------------------------------------------------------------
def giris_adresi(don: str, sonra: str = "/sirada") -> tuple[str, str]:
    """Sağlayıcının giriş adresini ve tarayıcıda saklanacak imzalı durum değerini verir."""
    durum, tek_kullanim, kanit = secrets.token_urlsafe(16), secrets.token_urlsafe(16), secrets.token_urlsafe(48)
    ozet = base64.urlsafe_b64encode(hashlib.sha256(kanit.encode()).digest()).decode().rstrip("=")
    adres = _dis(_kesif()["authorization_endpoint"]) + "?" + urlencode({
        "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": don, "scope": KAPSAM, "state": durum, "nonce": tek_kullanim,
        "code_challenge": ozet, "code_challenge_method": "S256"})
    return adres, imzala({"s": durum, "n": tek_kullanim, "v": kanit, "sonra": guvenli_yol(sonra), "son": int(time.time()) + 600})


def girisi_tamamla(kod: str, durum: str, cerez: str | None, don: str) -> Giris:
    """Kodu belirteçle değiştirir, kimlik belirtecini doğrular, kişiyi kaydeder."""
    bekleyen = dogrula(cerez)
    if not kod or not durum or not bekleyen or not hmac.compare_digest(durum, bekleyen.get("s", "")):
        raise GirisHatasi("Giriş isteği doğrulanamadı ya da süresi doldu.")
    veri = {"grant_type": "authorization_code", "code": kod, "redirect_uri": don, "client_id": CLIENT_ID, "code_verifier": bekleyen["v"]}
    if CLIENT_SECRET:
        veri["client_secret"] = CLIENT_SECRET
    yanit = _belirtec_al(veri)
    kb = yanit.get("id_token") or ""
    try:
        kimlik = _coz(kb, kitle=True)
    except jwt.PyJWTError as e:
        raise GirisHatasi("Kimlik belirteci doğrulanamadı.") from e
    if kimlik.get("nonce") != bekleyen["n"] or kimlik.get("azp", CLIENT_ID) != CLIENT_ID:
        raise GirisHatasi("Kimlik belirteci bu giriş isteğine ait değil.")
    ek: dict = {}
    if not kimlik.get(KISI_ALANI) or ROL:
        ek = _kullanici_bilgisi(yanit.get("access_token", ""))
        if ek.get("sub") not in (None, kimlik["sub"]):
            raise GirisHatasi("Kullanıcı bilgisi kimlik belirteciyle uyuşmuyor.")
    if ROL:
        try:  # Keycloak rolleri erişim belirtecine yazar; o da aynı anahtarla imzalıdır
            erisim = _coz(yanit.get("access_token", ""), kitle=False)
        except jwt.PyJWTError:
            erisim = {}
        if ROL not in _roller(kimlik, ek, erisim):
            raise GirisHatasi("Hesabınızın Rota'yı kullanma yetkisi bulunmuyor. Yetki için yöneticinize başvurabilirsiniz.")
    kisi = str(kimlik.get(KISI_ALANI) or ek.get(KISI_ALANI) or "").strip()
    if not kisi or len(kisi) > 100 or any(c.isspace() or c in "/\\?#%" for c in kisi):
        raise GirisHatasi("Kimlik sağlayıcısı geçerli bir kullanıcı adı bildirmedi.")
    if kisi == config.AGENT_USER:
        raise GirisHatasi("Bu hesapla giriş yapılamaz.")
    calistir("insert into kisi (id, ad, eposta) values (%s, %s, %s) on conflict (id) do update set ad = excluded.ad, eposta = excluded.eposta",
             kisi, kimlik.get("name") or ek.get("name") or kisi, kimlik.get("email") or ek.get("email"))
    return Giris(kisi, guvenli_yol(bekleyen.get("sonra")), kb)


def cikis_adresi(kimlik_belirteci: str | None, don: str) -> str:
    """Sağlayıcıdaki oturumu da kapatan adres; sağlayıcı desteklemiyorsa doğrudan dönüş adresi."""
    try:
        uc = _kesif().get("end_session_endpoint")
    except (httpx.HTTPError, GirisHatasi):
        uc = None
    if not uc:
        return don
    veri = {"client_id": CLIENT_ID, "post_logout_redirect_uri": don}
    if kimlik_belirteci:
        veri["id_token_hint"] = kimlik_belirteci
    return _dis(uc) + "?" + urlencode(veri)


def kisi_var_mi(kisi: str) -> dict | None:
    return tek("select id, ad from kisi where id = %s and id <> %s", kisi, config.AGENT_USER)
