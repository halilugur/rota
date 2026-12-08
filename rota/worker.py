"""İşçi: kuyruktan iş alır ve yürütür. İstenen sayıda kopya çalışabilir; her işi yalnızca biri alır."""
from __future__ import annotations

import sys
import time
import traceback

from . import db, queue
from .isler import ISLEYICILER, takildi


AZAMI_DENEME = 3


def bir_is() -> bool:
    i = queue.al()
    if not i:
        return False
    try:
        sonuc = ISLEYICILER[i["tur"]](i["yuk"], lambda: queue.nabiz(i["id"]))
        queue.bitir(i["id"], sonuc)
        print(f"[işçi] {i['tur']} {i['yuk'].get('anahtar', '')} -> {sonuc}", flush=True)
    except Exception as e:  # iş başarısız sayılır, işçi çalışmaya devam eder
        queue.basarisiz(i["id"], f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}")
        print(f"[işçi] {i['tur']} BAŞARISIZ ({i['deneme']}. deneme): {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        if i["deneme"] < AZAMI_DENEME and i["tur"] != "bakim":  # geçici hatalar için yeniden dene
            queue.ekle(i["tur"], i["yuk"], anahtar=i["anahtar"], gecikme=20 * i["deneme"], deneme=i["deneme"])
        elif i["tur"] != "bakim":  # denemeler tükendi: iş sessizce beklemesin
            try:
                if takildi(i["tur"], i["yuk"], f"{type(e).__name__}: {e}"):
                    print(f"[işçi] {i['yuk'].get('anahtar', '')} takıldı olarak işaretlendi", file=sys.stderr, flush=True)
            except Exception as e2:  # araç da yanıt vermiyorsa işaret yazılamaz; günlükte kalır
                print(f"[işçi] takılma işaretlenemedi: {type(e2).__name__}: {e2}", file=sys.stderr, flush=True)
    if i["tur"] == "bakim":  # bakım kendini, işi kapandıktan sonra yeniden zamanlar
        queue.ekle("bakim", {}, anahtar="bakim", gecikme=60)
    return True


def main() -> None:
    db.goc()
    queue.ekle("bakim", {}, anahtar="bakim")
    print("[işçi] hazır", flush=True)
    while True:
        if not bir_is():
            time.sleep(2)


if __name__ == "__main__":
    main()
