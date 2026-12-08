"""Ajan işini başlatır. Geliştirmede docker, OpenShift'te bir Job (deploy/ajan-job.yaml şablonu).

Ajan konteynerine veritabanı bilgisi verilmez; yalnızca görev, kod tabanı adresi ve model ayarı gider.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import Any, Callable

from . import config


def calistir(gorev: dict[str, Any], *, model: str | None = None, nabiz: Callable[[], None] | None = None, azami_saniye: int = 3600,
             adim: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    p = config.provider()
    ortam = {
        "ROTA_TASK": json.dumps(gorev, ensure_ascii=False),
        "ROTA_MODEL": model or p.model,
        "ANTHROPIC_BASE_URL": p.base_url,
        "ANTHROPIC_AUTH_TOKEN": p.token,
    }
    komut = ["docker", "run", "--rm", "--network", config.RUNNER_NETWORK]
    for k in ortam:
        komut += ["-e", k]
    komut.append(config.RUNNER_IMAGE)
    surec = subprocess.Popen(komut, env={**__import__("os").environ, **ortam}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    satirlar: list[str] = []
    bas = son_nabiz = time.monotonic()

    def oku() -> None:  # çıktı geldikçe okunur: adım satırları anında iletilir, kalanı sonuç için saklanır
        for satir in surec.stdout:
            satir = satir.rstrip("\n")
            if satir.startswith("ROTA_STEP ") and adim:
                try:
                    adim(json.loads(satir[len("ROTA_STEP "):]))
                except Exception:
                    pass
            else:
                satirlar.append(satir)
                del satirlar[:-400]

    okuyan = threading.Thread(target=oku, daemon=True)
    okuyan.start()
    while surec.poll() is None:
        time.sleep(1)
        if nabiz and time.monotonic() - son_nabiz >= 20:
            son_nabiz = time.monotonic()
            nabiz()
        if time.monotonic() - bas > azami_saniye:
            surec.kill()
            return {"tamam": False, "hata": "ajan işi zaman aşımına uğradı"}
    okuyan.join(timeout=10)
    for satir in reversed(satirlar):
        if satir.startswith("ROTA_RESULT "):
            return json.loads(satir[len("ROTA_RESULT "):])
    return {"tamam": False, "hata": "ajan sonuç bildirmeden kapandı: " + "\n".join(satirlar)[-400:]}
