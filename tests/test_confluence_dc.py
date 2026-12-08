"""Confluence Data Center bağdaştırıcısının gerçek bir Confluence'a karşı sınaması. Çalışmıyorsa atlanır (scripts/dev_setup_atlassian.py confluence)."""
import json
import secrets

import httpx
import pytest

from rota import config
from rota.adapters.confluence_dc import ConfluenceDC, depolama_bicimi

P = "siparis"
SPEC = """## Amaç

Sipariş **iptal** edilebilsin; neden `zorunlu` olsun & <etiket> gibi işaretler bozulmasın.

## Gereksinimler

1. Servis iptal işlevi sunar.
   Kabul: iptal sonrası durum "iptal" olur.
2. Boş neden reddedilir. (Varsayım: boşluk da boş sayılır.)

```python
if neden.strip() == "" and a < b:
    raise SiparisHatasi("İptal nedeni boş olamaz.")
```

| Alan | Tür |
|---|---|
| neden | metin |

Türkçe: ığüşöç İĞÜŞÖÇ
"""


def _kasa():
    try:
        if httpx.get(config.CONFLUENCE_URL + "/status", timeout=3).json().get("state") != "RUNNING":
            pytest.skip("Confluence hazır değil")
    except (httpx.HTTPError, ValueError):
        pytest.skip("Confluence çalışmıyor")
    kasa = config.ROOT / ".dev" / "atlassian" / "kasa.json"
    if not kasa.exists() or not json.loads(kasa.read_text()).get("confluence"):
        pytest.skip("Confluence geliştirme ortamı kurulmamış (scripts/dev_setup_atlassian.py confluence)")
    return json.loads(kasa.read_text())["confluence"]


def test_bicim_cevirisi_gecerli_ve_kod_bloklari_korunur():
    h = depolama_bicimi(SPEC)
    assert "<h" in h and "<strong>iptal</strong>" in h and "&lt;etiket&gt;" in h and 'ac:name="code"' in h and "a < b" in h and "<table>" in h


def test_belge_yazilir_markdown_asli_kayipsiz_okunur_ve_baskasi_guncelleyebilir():
    kasa = _kasa()
    g, ajan = ConfluenceDC(kasa["zeynep"], kisi="zeynep"), ConfluenceDC(kasa[config.AGENT_USER], kisi=config.AGENT_USER)
    ad = f"sinama-belgesi-{secrets.token_hex(3)}"
    assert g.sayfa_oku(P, ad) is None
    adres = ajan.sayfa_yaz(P, ad, SPEC)  # ajan yazar
    assert adres.startswith(config.CONFLUENCE_URL) and g.sayfa_oku(P, ad) == SPEC
    g.sayfa_yaz(P, ad, "ikinci: ığüşöç")  # kişi günceller
    assert ajan.sayfa_oku(P, ad) == "ikinci: ığüşöç"
    buyuk = "# Uzun belge\n\n" + "\n".join(f"{i}. Gereksinim {i}: ığüşöç \"tırnak\" \\ ters bölü" for i in range(1500))
    assert len(buyuk) > 60000  # tek özelliğe sığmayan belge parçalara bölünür
    ajan.sayfa_yaz(P, ad, buyuk)
    assert g.sayfa_oku(P, ad) == buyuk
    g.sayfa_yaz(P, ad, "kısa")
    assert ajan.sayfa_oku(P, ad) == "kısa"
