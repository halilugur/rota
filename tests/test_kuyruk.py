from rota import db, queue


def _sil(tur: str) -> None:
    db.calistir("delete from is_kuyrugu where tur = %s", tur)


def test_ayni_anahtarla_ikinci_is_eklenmez():
    _sil("t-tek")
    assert queue.ekle("t-tek", {}, anahtar="t-tek-1") is not None
    assert queue.ekle("t-tek", {}, anahtar="t-tek-1") is None
    _sil("t-tek")


def test_bir_isi_yalnizca_bir_alan_alir():
    _sil("t-al")
    queue.ekle("t-al", {"n": 1}, anahtar="t-al-1")
    with db.ayri_baglanti() as a, db.ayri_baglanti() as b:
        sql = "select id from is_kuyrugu where tur = 't-al' and durum = 'bekliyor' for update skip locked limit 1"
        ilk = a.execute(sql).fetchone()
        ikinci = b.execute(sql).fetchone()  # ilk bağlantı satırı kilitli tutarken ikinci atlar
        assert ilk is not None and ikinci is None
    _sil("t-al")


def test_gecikmeli_is_zamani_gelmeden_alinmaz():
    _sil("t-gec")
    queue.ekle("t-gec", {}, anahtar="t-gec-1", gecikme=3600)
    assert db.tek("select 1 from is_kuyrugu where tur = 't-gec' and calisma_zamani <= now()") is None
    _sil("t-gec")


def test_bittikten_sonra_ayni_anahtar_yeniden_eklenebilir():
    _sil("t-yeni")
    i = queue.ekle("t-yeni", {}, anahtar="t-yeni-1")
    queue.bitir(i)
    assert queue.ekle("t-yeni", {}, anahtar="t-yeni-1") is not None
    _sil("t-yeni")


def test_nabzi_kesilen_is_kuyruga_doner():
    _sil("t-olu")
    i = queue.ekle("t-olu", {}, anahtar="t-olu-1")
    db.calistir("update is_kuyrugu set durum = 'calisiyor', nabiz = now() - interval '10 minutes' where id = %s", i)
    assert queue.olenleri_geri_al(saniye=60) >= 1
    assert db.tek("select durum from is_kuyrugu where id = %s", i)["durum"] == "bekliyor"
    _sil("t-olu")


def test_ayni_olay_ikinci_kez_islenmez():
    db.calistir("delete from olay where id = 't-olay-1'")
    assert queue.olay_yeni_mi("t-olay-1") is True
    assert queue.olay_yeni_mi("t-olay-1") is False
    db.calistir("delete from olay where id = 't-olay-1'")


def test_denetim_kaydi_degistirilemez():
    import psycopg
    import pytest

    db.denetle("t-test", "deneme", "t-konu")
    with pytest.raises(psycopg.Error):
        db.calistir("update denetim set eylem = 'x' where kim = 't-test'")
    with pytest.raises(psycopg.Error):
        db.calistir("delete from denetim where kim = 't-test'")


def test_bakim_isi_bittikten_sonra_kendini_yeniden_zamanlar(monkeypatch):
    from rota import worker
    from rota.isler import ISLEYICILER

    db.calistir("delete from is_kuyrugu where tur = 'bakim' and durum = 'bekliyor'")
    if db.tek("select 1 from is_kuyrugu where tur = 'bakim' and durum = 'calisiyor'"):
        import pytest
        pytest.skip("çalışan bir işçi bakım işini yürütüyor")
    monkeypatch.setitem(ISLEYICILER, "bakim", lambda yuk, nabiz: {"sahte": True})
    db.calistir("update is_kuyrugu set calisma_zamani = now() + interval '1 hour' where durum = 'bekliyor' and tur <> 'bakim'")
    try:
        queue.ekle("bakim", {}, anahtar="bakim")
        assert worker.bir_is() is True
        sonraki = db.tek("select calisma_zamani > now() as ileride from is_kuyrugu where tur = 'bakim' and durum = 'bekliyor'")
        assert sonraki and sonraki["ileride"]
    finally:
        db.calistir("update is_kuyrugu set calisma_zamani = now() where durum = 'bekliyor' and tur <> 'bakim'")


def test_basarisiz_is_uc_denemeye_kadar_yeniden_denenir(monkeypatch):
    from rota import worker
    from rota.isler import ISLEYICILER

    def patla(yuk, nabiz):
        raise RuntimeError("geçici hata")

    monkeypatch.setitem(ISLEYICILER, "t-patla", patla)
    db.calistir("delete from is_kuyrugu where tur = 't-patla'")
    db.calistir("update is_kuyrugu set calisma_zamani = calisma_zamani + interval '1 hour' where durum = 'bekliyor' and tur <> 't-patla'")
    try:
        queue.ekle("t-patla", {"n": 1}, anahtar="t-patla-1")
        for beklenen in (1, 2, 3):
            db.calistir("update is_kuyrugu set calisma_zamani = now() where tur = 't-patla' and durum = 'bekliyor'")
            assert worker.bir_is() is True
            assert db.tek("select max(deneme) as d from is_kuyrugu where tur = 't-patla'")["d"] == beklenen
        assert db.tek("select 1 from is_kuyrugu where tur = 't-patla' and durum = 'bekliyor'") is None  # dördüncü deneme yok
    finally:
        db.calistir("update is_kuyrugu set calisma_zamani = calisma_zamani - interval '1 hour' where durum = 'bekliyor' and tur <> 't-patla'")
        db.calistir("delete from is_kuyrugu where tur = 't-patla'")
