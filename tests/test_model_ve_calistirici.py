import importlib.util
from pathlib import Path

import pytest

from rota import llm

_spec = importlib.util.spec_from_file_location("entry", Path(__file__).resolve().parent.parent / "runner" / "entry.py")
entry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(entry)


@pytest.mark.parametrize("metin", [
    '{"yanit": "merhaba", "hazir": false}',
    'İşte yanıt:\n```json\n{"yanit": "merhaba", "hazir": false}\n```',
    'Önce düşündüm. {"yanit": "merhaba", "hazir": false} Bitti.',
])
def test_json_farkli_sarmalardan_cikarilir(metin):
    assert llm.json_cikar(metin) == {"yanit": "merhaba", "hazir": False}


def test_json_yoksa_hata_verir():
    with pytest.raises(llm.ModelHatasi):
        llm.json_cikar("burada nesne yok")


@pytest.mark.parametrize("yol, test_mi", [
    ("tests/test_servis.py", True), ("test_model.py", True), ("siparis/servis_test.py", True), ("web/form.spec.ts", True),
    ("conftest.py", True), ("siparis/servis.py", False), ("siparis/model.py", False), ("README.md", False),
])
def test_test_ajani_yalnizca_test_dosyalarina_dokunabilir(yol, test_mi):
    assert bool(entry.TEST_DESENI.search(yol)) is test_mi


def test_derleme_artiklari_commit_disinda_tutulur():
    assert "__pycache__/" in entry.ARTIK and "*.egg-info/" in entry.ARTIK


def test_spec_ve_sorular_duz_isaretlerden_ayiklanir():
    from rota.isler import spec_ayikla

    spec, sorular = spec_ayikla('<spec>\n## Amaç\n"Tırnaklı" metin ve\nsatır sonları sorun olmaz.\n1. Madde (Varsayım)\n</spec>\n<sorular>\n- Not zorunlu mu?\n- Üst sınır kaç?\n</sorular>')
    assert spec.startswith("## Amaç") and '"Tırnaklı"' in spec and sorular == ["Not zorunlu mu?", "Üst sınır kaç?"]


def test_yarim_kalan_spec_yanitinda_metin_korunur():
    from rota.isler import spec_ayikla

    spec, sorular = spec_ayikla("<spec>\n## Amaç\nYarım kalan metin")
    assert spec == "## Amaç\nYarım kalan metin" and sorular == []
