"""Uçtan uca deneme: bir talebi konuşmadan UAT'a kadar gerçek model ve gerçek araçlarla yürütür.

Arayüz olmadan, süreç işlevlerini doğrudan çağırır. Çıktısı her adımda işin nerede olduğunu gösterir.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import db, flow, queue, talks, worker  # noqa: E402
from rota.adapters.kayit_defteri import kisi_icin  # noqa: E402


def kuyrugu_bosalt() -> None:
    while db.tek("select 1 from is_kuyrugu where durum in ('bekliyor', 'calisiyor') and tur <> 'bakim' and calisma_zamani <= now()"):
        if not worker.bir_is():
            time.sleep(1)


def goster(anahtar: str) -> dict:
    st = flow.oku(kisi_icin("ayse"), anahtar)
    print(f"  -> adım: {st['adim']} ({flow.ADIMLAR[st['adim']][0]}), harcama: {flow.sayi(flow.harcama(anahtar))} token", flush=True)
    return st


def main() -> None:
    db.goc()
    db.calistir("delete from is_kuyrugu where tur = 'bakim'")
    ayse = kisi_icin("ayse")
    t = talks.ac("ayse", "siparis")
    mesajlar = [m for m in os.environ.get("ROTA_TRIAL_REQUEST", "").split("||") if m.strip()] or [
        "Müşteriler kuryeye not bırakamıyor, destek hattı en çok bunun için aranıyor. Sipariş verirken bir teslimat notu yazabilsinler.",
        "Not isteğe bağlı olsun, en fazla 200 karakter. Sonradan değiştirmek şimdilik kapsam dışı. Yalnızca siparis-api tarafını konuşuyoruz.",
    ]  # başka bir taleple denemek için: ROTA_TRIAL_REQUEST="ilk mesaj||ikinci mesaj"
    for mesaj in mesajlar:
        d = talks.yaz(ayse, t, "ayse", mesaj)
        print("Ayşe:", mesaj[:70], "\nAjan:", str(d.get("yanit"))[:200], flush=True)
    talep = talks.bul(t, "ayse")
    print("talep adı:", talep["ad"], "| kod tabanları:", talks.secili_kod_tabanlari(talep), "| özet:", {k: str(v)[:50] for k, v in talep["ozet"].items()})
    if not talks.secili_kod_tabanlari(talep):
        talks.kod_tabani_sec(t, "ayse", ["siparis-api"])
    anahtar = talks.kaydet(ayse, t, "ayse")
    print("kaydedildi:", anahtar, flush=True)

    for _ in range(4):
        kuyrugu_bosalt()
        st = goster(anahtar)
        if st["adim"] != "acik_soru":
            break
        acik = [s["soru"] for s in st["sorular"] if not s.get("cevap")]
        print("  açık sorular:", acik)
        flow.soru_cevapla(kisi_icin("deniz"), anahtar, "deniz", ["Spec'te en sade ve en güvenli seçeneği varsay; emin değilsen varsayım olarak işaretle." for _ in acik])
    assert st["adim"] == "spec_onayi", st["adim"]
    print("  spec:", st["spec_url"], "| madde:", st.get("spec_madde"), "varsayım:", st.get("spec_varsayim"))
    flow.spec_onayla(kisi_icin("deniz"), anahtar, "deniz")

    kuyrugu_bosalt()
    st = goster(anahtar)
    assert st["adim"] == "kod_onayi", (st["adim"], st.get("hatalar"))
    f = flow.bekleyenler(kisi_icin("zeynep"), "zeynep")[0]
    print("  fiş:", f["baslik"], "|", f["adim_adi"], "| kanıt:", f["kanit"])
    flow.kod_onayla(kisi_icin("zeynep"), anahtar, "zeynep")
    goster(anahtar)
    flow.release_al(kisi_icin("mert"), anahtar, "mert")
    goster(anahtar)
    flow.uat_gecti(kisi_icin("gul"), anahtar, "gul")
    st = goster(anahtar)
    print("geçmiş:")
    for x in st["gecmis"]:
        print("  ", x["zaman"][11:19], x["kim"], "-", x["ne"])
    print("denetim kaydı satırı:", db.tek("select count(*) as n from denetim where konu = %s", anahtar)["n"])


if __name__ == "__main__":
    main()
