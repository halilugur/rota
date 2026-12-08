"""Model çağrıları. Anthropic'in mesaj biçimini konuşan her sağlayıcıyla çalışır (adres, model, anahtar)."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from . import config
from .db import calistir


class ModelHatasi(RuntimeError):
    pass


def sor(sistem: str, mesajlar: list[dict[str, str]], *, adim: str, kisi: str | None = None, proje: str | None = None,
        kayit: str | None = None, azami: int = 4000, model: str | None = None) -> str:
    """Tek bir model çağrısı yapar, harcamayı kişi ve iş adına kaydeder."""
    p = config.provider()
    model = model or p.model
    r = httpx.post(
        p.base_url + "/v1/messages",
        headers={"content-type": "application/json", "anthropic-version": "2023-06-01", "authorization": f"Bearer {p.token}", "x-api-key": p.token},
        json={"model": model, "max_tokens": azami, "system": sistem, "messages": mesajlar},
        timeout=300,
    )
    if r.status_code >= 400:
        raise ModelHatasi(f"model {r.status_code}: {r.text[:300]}")
    d = r.json()
    u = d.get("usage") or {}
    harca(adim, model, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0)), kisi=kisi, proje=proje, kayit=kayit)
    return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text").strip()


def _akisli_istek(p, govde: dict[str, Any], akis) -> dict[str, Any]:
    """Aynı isteği akışlı yapar: model yazdıkça `akis(tür, şu ana kadarki metin)` çağrılır (tür: "metin" ya da "dusunce").
    Akış bitince, akışsız yanıtla aynı biçimde {"content": [...], "usage": {...}} döner."""
    bloklar: dict[int, dict[str, Any]] = {}
    kullanim = {"input_tokens": 0, "output_tokens": 0}
    with httpx.stream("POST", p.base_url + "/v1/messages", json={**govde, "stream": True}, timeout=httpx.Timeout(300, read=300),
                      headers={"content-type": "application/json", "anthropic-version": "2023-06-01", "authorization": f"Bearer {p.token}", "x-api-key": p.token}) as r:
        if r.status_code >= 400:
            raise ModelHatasi(f"model {r.status_code}: {r.read().decode('utf-8', 'replace')[:300]}")
        for satir in r.iter_lines():
            if not satir.startswith("data:"):
                continue
            try:
                o = json.loads(satir[5:].strip())
            except ValueError:
                continue
            tur = o.get("type")
            if tur == "message_start":
                u = (o.get("message") or {}).get("usage") or {}
                kullanim["input_tokens"] = int(u.get("input_tokens", 0) or 0)
                kullanim["output_tokens"] = int(u.get("output_tokens", 0) or 0)
            elif tur == "content_block_start":
                b = dict(o.get("content_block") or {})
                if b.get("type") == "tool_use":
                    b["_ham"] = ""
                bloklar[o.get("index", len(bloklar))] = b
            elif tur == "content_block_delta":
                b, d = bloklar.setdefault(o.get("index", 0), {"type": "text", "text": ""}), o.get("delta") or {}
                if d.get("type") == "text_delta":
                    b["text"] = b.get("text", "") + d.get("text", "")
                    akis("metin", "".join(x.get("text", "") for x in bloklar.values() if x.get("type") == "text"))
                elif d.get("type") == "thinking_delta":
                    b["thinking"] = b.get("thinking", "") + d.get("thinking", "")
                    akis("dusunce", b["thinking"])
                elif d.get("type") == "signature_delta":
                    b["signature"] = b.get("signature", "") + d.get("signature", "")
                elif d.get("type") == "input_json_delta":
                    b["_ham"] = b.get("_ham", "") + d.get("partial_json", "")
            elif tur == "message_delta":
                u = o.get("usage") or {}
                if u.get("output_tokens") is not None:
                    kullanim["output_tokens"] = int(u["output_tokens"])
                if u.get("input_tokens"):
                    kullanim["input_tokens"] = int(u["input_tokens"])
            elif tur == "error":
                raise ModelHatasi(f"model akışı: {str(o.get('error'))[:300]}")
    icerik = []
    for _, b in sorted(bloklar.items()):
        if b.get("type") == "tool_use":
            ham = b.pop("_ham", "")
            try:
                b["input"] = json.loads(ham) if ham.strip() else (b.get("input") or {})
            except ValueError:
                b["input"] = {}
        icerik.append(b)
    return {"content": icerik, "usage": kullanim}


def sor_aracli(sistem: str, mesajlar: list[dict[str, Any]], araclar: list[dict[str, Any]], calistir_arac, *, adim: str, kisi: str | None = None,
               proje: str | None = None, kayit: str | None = None, azami: int = 4000, model: str | None = None, en_cok_tur: int = 8, dusunce=None, akis=None) -> str:
    """Araç çağırabilen model döngüsü. Model araç isterse `calistir_arac(ad, girdi) -> str` çalışır ve sonucu modele geri verilir;
    model yazıyla yanıt verince döngü biter. Harcama bütün turların toplamı olarak bir kez kaydedilir."""
    p = config.provider()
    model = model or p.model
    konusma = list(mesajlar)
    girdi = cikti = 0
    try:
        for tur in range(en_cok_tur + 1):
            govde: dict[str, Any] = {"model": model, "max_tokens": azami, "system": sistem, "messages": konusma}
            if tur < en_cok_tur:
                govde["tools"] = araclar  # son turda araç verilmez: model elindekiyle yanıtlamak zorunda kalır
            if akis:
                d = _akisli_istek(p, govde, akis)
            else:
                r = httpx.post(p.base_url + "/v1/messages", json=govde, timeout=300,
                               headers={"content-type": "application/json", "anthropic-version": "2023-06-01", "authorization": f"Bearer {p.token}", "x-api-key": p.token})
                if r.status_code >= 400:
                    raise ModelHatasi(f"model {r.status_code}: {r.text[:300]}")
                d = r.json()
            u = d.get("usage") or {}
            girdi, cikti = girdi + int(u.get("input_tokens", 0)), cikti + int(u.get("output_tokens", 0))
            icerik = d.get("content") or []
            istekler = [b for b in icerik if b.get("type") == "tool_use"]
            if not istekler:
                return "".join(b.get("text", "") for b in icerik if b.get("type") == "text").strip()
            if dusunce:  # modelin araç çağırmadan önce yazdığı ara metin ve (sağlayıcı veriyorsa) düşünce blokları
                for b in icerik:
                    ara = b.get("thinking") if b.get("type") == "thinking" else (b.get("text") if b.get("type") == "text" else "")
                    if ara and ara.strip():
                        dusunce(ara.strip())
            if akis:
                akis("metin", "")  # bu turun metni bir ara düşünceydi; asıl yanıt sonraki turda akacak
            konusma.append({"role": "assistant", "content": icerik})
            sonuclar = []
            for b in istekler:
                try:
                    cikan, hata = calistir_arac(b["name"], b.get("input") or {}), False
                except Exception as e:  # aracın hatası modele söylenir; model başka yol dener ya da kişiye anlatır
                    cikan, hata = f"Hata: {e}", True
                sonuclar.append({"type": "tool_result", "tool_use_id": b["id"], "content": str(cikan)[:12000], "is_error": hata})
            konusma.append({"role": "user", "content": sonuclar})
        return ""
    finally:
        if girdi or cikti:
            harca(adim, model, girdi, cikti, kisi=kisi, proje=proje, kayit=kayit)


def harca(adim: str, model: str, girdi: int, cikti: int, *, kisi: str | None = None, proje: str | None = None, kayit: str | None = None) -> None:
    calistir("insert into harcama (kisi, proje, kayit, adim, model, girdi, cikti) values (%s, %s, %s, %s, %s, %s, %s)",
             kisi, proje, kayit, adim, model, girdi, cikti)


def json_cikar(metin: str) -> dict[str, Any]:
    """Yanıttaki JSON nesnesini bulur. Sağlayıcıya özgü yapılandırılmış çıktı özelliğine yaslanmaz."""
    for aday in re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", metin, re.S) + [metin]:
        bas, son = aday.find("{"), aday.rfind("}")
        if bas == -1 or son <= bas:
            continue
        try:
            return json.loads(aday[bas:son + 1])
        except json.JSONDecodeError:
            continue
    raise ModelHatasi("yanıtta geçerli JSON bulunamadı: " + metin[:200])
