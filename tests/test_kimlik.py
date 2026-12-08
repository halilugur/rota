"""OIDC girişi: sahte bir sağlayıcıya karşı, gerçek imzalı belirteçlerle."""
from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from rota import auth, db

ISSUER = "https://kimlik.ornek.test/realms/rota"
DON = "https://rota.ornek.test/giris/don"
ANAHTAR = rsa.generate_private_key(public_exponent=65537, key_size=2048)
YABANCI = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def saglayici(monkeypatch):
    """Sağlayıcının yerine geçer; `durum` sözlüğü ile dönen belirteçler değiştirilebilir."""
    durum = {"kimlik": {}, "erisim": {}, "imza": ANAHTAR, "alg": "RS256", "istek": None, "bilgi": {}}
    monkeypatch.setattr(auth, "ISSUER", ISSUER)
    monkeypatch.setattr(auth, "ISSUER_IC", ISSUER)
    monkeypatch.setattr(auth, "CLIENT_ID", "rota")
    monkeypatch.setattr(auth, "ROL", "")
    monkeypatch.setattr(auth, "_kesif", lambda: {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/auth", "token_endpoint": ISSUER + "/token",
                                                 "end_session_endpoint": ISSUER + "/logout", "id_token_signing_alg_values_supported": ["RS256", "HS256", "none"]})
    monkeypatch.setattr(auth, "_imza_anahtari", lambda b: ANAHTAR.public_key())
    monkeypatch.setattr(auth, "_kullanici_bilgisi", lambda e: durum["bilgi"])

    def belirtec(veri):
        durum["istek"] = veri
        simdi = int(time.time())
        taban = {"iss": ISSUER, "sub": "u-1", "aud": "rota", "iat": simdi, "exp": simdi + 300, "nonce": durum["nonce"],
                 "preferred_username": "oidc-deneme", "name": "Deneme Kişisi", "email": "deneme@example.com"}
        kimlik = {k: v for k, v in {**taban, **durum["kimlik"]}.items() if v is not None}
        erisim = {"iss": ISSUER, "sub": "u-1", "aud": "account", "iat": simdi, "exp": simdi + 300, **durum["erisim"]}
        if durum["alg"] == "none":
            kb = jwt.encode(kimlik, None, algorithm="none")
        elif durum["alg"] == "HS256":
            kb = jwt.encode(kimlik, "tahmin-edilen-anahtar-tahmin-edilen-anahtar", algorithm="HS256")
        else:
            kb = jwt.encode(kimlik, durum["imza"], algorithm="RS256")
        return {"id_token": kb, "access_token": jwt.encode(erisim, ANAHTAR, algorithm="RS256")}

    monkeypatch.setattr(auth, "_belirtec_al", belirtec)
    yield durum
    db.calistir("delete from kisi where id = 'oidc-deneme'")


def basla(durum, sonra="/isler?f=bende"):
    adres, cerez = auth.giris_adresi(DON, sonra)
    q = {k: v[0] for k, v in parse_qs(urlparse(adres).query).items()}
    durum["nonce"] = q["nonce"]
    return q, cerez


def test_giris_kisiyi_kaydeder_ve_kaldigi_yere_doner(saglayici):
    q, cerez = basla(saglayici)
    assert q["code_challenge_method"] == "S256" and q["redirect_uri"] == DON and "openid" in q["scope"]
    sonuc = auth.girisi_tamamla("kod", q["state"], cerez, DON)
    assert (sonuc.kisi, sonuc.sonra) == ("oidc-deneme", "/isler?f=bende")
    assert db.tek("select ad, eposta from kisi where id = 'oidc-deneme'") == {"ad": "Deneme Kişisi", "eposta": "deneme@example.com"}
    assert saglayici["istek"]["code_verifier"] and saglayici["istek"]["grant_type"] == "authorization_code"
    veri = auth.dogrula(auth.oturum_cerezi(sonuc.kisi))
    assert veri and veri["kisi"] == "oidc-deneme"


@pytest.mark.parametrize("degisiklik", [
    {"kimlik": {"aud": "baska-uygulama"}},
    {"kimlik": {"iss": "https://sahte.ornek.test/realms/rota"}},
    {"kimlik": {"exp": int(time.time()) - 600}},
    {"kimlik": {"nonce": "baska-istek"}},
    {"kimlik": {"azp": "baska-uygulama"}},
    {"kimlik": {"preferred_username": "rota-ajan"}},
    {"kimlik": {"preferred_username": "../yol"}},
    {"kimlik": {"preferred_username": None}},
    {"imza": YABANCI},
    {"alg": "none"},
    {"alg": "HS256"},
])
def test_gecersiz_belirtec_reddedilir(saglayici, degisiklik):
    q, cerez = basla(saglayici)
    saglayici.update(degisiklik)
    with pytest.raises(auth.GirisHatasi):
        auth.girisi_tamamla("kod", q["state"], cerez, DON)
    assert db.tek("select 1 from kisi where id = 'oidc-deneme'") is None


def test_durum_uyusmazsa_ya_da_cerez_yoksa_reddedilir(saglayici):
    q, cerez = basla(saglayici)
    for durum, c in (("baska", cerez), (q["state"], None), (q["state"], cerez[:-2] + "00"), ("", cerez)):
        with pytest.raises(auth.GirisHatasi):
            auth.girisi_tamamla("kod", durum, c, DON)
    assert saglayici["istek"] is None  # sağlayıcıya hiç gidilmedi


def test_rol_istenirse_yalnizca_role_sahip_kisi_girer(saglayici, monkeypatch):
    monkeypatch.setattr(auth, "ROL", "rota-kullanici")
    q, cerez = basla(saglayici)
    with pytest.raises(auth.GirisHatasi, match="yetkisi"):
        auth.girisi_tamamla("kod", q["state"], cerez, DON)
    for kaynak in ({"erisim": {"realm_access": {"roles": ["rota-kullanici"]}}}, {"erisim": {"resource_access": {"rota": {"roles": ["rota-kullanici"]}}}},
                   {"kimlik": {"groups": ["/rota-kullanici"]}}, {"bilgi": {"sub": "u-1", "roles": ["rota-kullanici"]}}):
        q, cerez = basla(saglayici)
        saglayici.update({"erisim": {}, "kimlik": {}, "bilgi": {}} | kaynak)
        assert auth.girisi_tamamla("kod", q["state"], cerez, DON).kisi == "oidc-deneme"


def test_donus_yolu_yalnizca_rota_icinde_olabilir():
    assert auth.guvenli_yol("/is/SIPARIS-9?x=1") == "/is/SIPARIS-9?x=1"
    for kotu in ("https://kotu.ornek.test", "//kotu.ornek.test", "/\\kotu", "", None, "is/1", "/giris", "/cikis"):
        assert auth.guvenli_yol(kotu) == "/sirada"


def test_cikis_saglayicidaki_oturumu_da_kapatir(saglayici):
    q = parse_qs(urlparse(auth.cikis_adresi("kb", "https://rota.ornek.test/cikildi")).query)
    assert q == {"client_id": ["rota"], "post_logout_redirect_uri": ["https://rota.ornek.test/cikildi"], "id_token_hint": ["kb"]}


def test_oturum_cerezi_degistirilirse_gecersizdir():
    c = auth.oturum_cerezi("zeynep")
    govde, imza = c.rsplit(".", 1)
    assert auth.dogrula(c)["kisi"] == "zeynep"
    assert auth.dogrula(govde + "." + "0" * len(imza)) is None
    assert auth.dogrula(auth.imzala({"kisi": "zeynep", "son": int(time.time()) - 1})) is None
