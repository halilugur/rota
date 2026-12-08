"""Ajan işi: tek bir adımı yürütür, sonucu araca yazar ve tek satırlık bir sonuç kaydı basar.

Sözleşme
  girdi : ROTA_TASK ortam değişkeninde JSON (rol, anahtar, baslik, spec, not, kurallar, klon, dal, ana_dal)
  çıktı : dala itilmiş commit'ler ve stdout'ta `ROTA_RESULT {json}` satırı
Bu sözleşmeye uyan her konteyner, içinde hangi model çalışırsa çalışsın, yürütücü için aynıdır.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

DEPO = Path("/is/depo")
ARTIK = ["__pycache__/", "*.pyc", "*.egg-info/", ".pytest_cache/", ".venv/", "node_modules/", "dist/", "build/", ".coverage"]
TEST_DESENI = re.compile(r"(^|/)(tests?/|test_[^/]+\.py$|[^/]+_test\.py$|[^/]+\.(test|spec)\.[a-z]+$|conftest\.py$)")


def sh(komut: str, *, cwd: Path = DEPO, sure: int = 900) -> tuple[int, str]:
    try:
        r = subprocess.run(komut, shell=True, cwd=cwd, capture_output=True, text=True, timeout=sure)
        return r.returncode, (r.stdout + r.stderr)
    except subprocess.TimeoutExpired as e:
        return 124, f"zaman aşımı: {komut}\n{e.stdout or ''}"


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=DEPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def bildir(tur: str, **veri) -> None:
    """Canlı izleme için tek satırlık adım kaydı. Yürütücü bu satırları okudukça saklar; ajan işi beklemez."""
    try:
        print("ROTA_STEP " + json.dumps({"tur": tur, **veri}, ensure_ascii=False), flush=True)
    except Exception:
        pass


def _yol(p: str) -> str:
    return str(p or "").replace(str(DEPO) + "/", "").replace(str(DEPO), ".")


def _arac_adimi(ad: str, girdi: dict) -> None:
    """Ajanın bir araç çağrısını izlenebilir bir adıma çevirir. Uzun içerikler kısaltılır."""
    k = lambda m, n: (m if len(m) <= n else m[:n] + "\n… (kısaltıldı)")  # noqa: E731
    if ad == "Read":
        bildir("oku", dosya=_yol(girdi.get("file_path", "")))
    elif ad == "Edit":
        bildir("duzenle", dosya=_yol(girdi.get("file_path", "")), eski=k(str(girdi.get("old_string", "")), 4000), yeni=k(str(girdi.get("new_string", "")), 4000))
    elif ad == "Write":
        bildir("yaz", dosya=_yol(girdi.get("file_path", "")), yeni=k(str(girdi.get("content", "")), 6000))
    elif ad == "Bash":
        bildir("komut", komut=k(str(girdi.get("command", "")), 600))
    elif ad in ("Glob", "Grep"):
        bildir("ara", desen=str(girdi.get("pattern", ""))[:200], yer=_yol(girdi.get("path", "")))
    else:
        bildir("arac", ad=ad)


def bitir(sonuc: dict) -> None:
    print("ROTA_RESULT " + json.dumps(sonuc, ensure_ascii=False), flush=True)
    sys.exit(0)


KOD_ISTEMI = """Bu kod tabanında bir geliştirme görevi yürütüyorsun. Rolün: KOD YAZAN ajan.
- Yalnızca görevin gerektirdiği üretim kodunu değiştir. Yeni test yazma; testleri başka bir ajan yazacak.
- Var olan testleri bozma. Projedeki adlandırma ve yapı alışkanlıklarına uy.
- Projede benzer bir özellik varsa onun izinden git.
- Commit atma ve push etme; bunu çalıştırıcı yapar.
- Bitirdiğinde ne yaptığını üç cümleyi geçmeyen, Türkçe bir özetle söyle. Bilmediğin ya da varsaydığın bir şey varsa açıkça yaz."""

TEST_ISTEMI = """Bu kod tabanında bir geliştirme görevi yürütülüyor. Rolün: TEST YAZAN ajan. Kodu başka bir ajan yazdı.
- Yalnızca test dosyalarını değiştir ya da ekle. Üretim koduna dokunma; dokunursan değişikliğin geri alınır.
- Spec'teki her madde için en az bir, en fazla üç test yaz. Sınır ve hata durumlarını bunların içinde sına. Var olan testleri çoğaltma.
- Yazdığın her testin hemen üstüne, sınadığı spec maddesinin numarasını tek satırlık bir yorumla yaz: `# Spec: 3` (birden çok maddeyse `# Spec: 3, 4`). Bu işaret, onaylayan kişiye hangi gereksinimin hangi testle sınandığını gösterir; numarayı uydurma, test gerçekten o maddenin kabul kriterini sınıyorsa yaz. Hiçbir maddeye karşılık gelmeyen bir test yazdıysan işaret koyma.
- Test adını, neyi sınadığını anlatan okunur bir ad yap (`test_negatif_indirim_reddedilir` gibi).
- Testleri çalıştır. Bir test üretim kodundaki gerçek bir hata yüzünden kalıyorsa testi gevşetme, olduğu gibi bırak ve hatayı söyle.
- Commit atma ve push etme; bunu çalıştırıcı yapar.
- Bitirdiğinde kaç test yazdığını ve bulduğun sorunları üç cümleyi geçmeyen, Türkçe bir özetle söyle."""


async def ajani_calistir(gorev: dict, harita: str) -> dict:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, ThinkingBlock, ToolResultBlock, ToolUseBlock, UserMessage, query

    model = os.environ.get("ROTA_MODEL", "glm-5.4")
    ortam = {k: os.environ[k] for k in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN") if k in os.environ}
    ortam.update({
        "ANTHROPIC_DEFAULT_OPUS_MODEL": model, "ANTHROPIC_DEFAULT_SONNET_MODEL": model, "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "API_TIMEOUT_MS": "3000000",
    })
    sistem = KOD_ISTEMI if gorev["rol"] == "kod" else TEST_ISTEMI
    if gorev.get("kurallar"):
        sistem += ("\n\nBu projenin takım kuralları. Proje yöneticisi koydu; her birine uy. Bir kural işle çelişiyorsa ya da uygulanamıyorsa bunu özetinde açıkça belirt, sessizce atlama:\n"
                   + "\n".join(f"- {k}" for k in gorev["kurallar"]))
    istem = [f"Kayıt: {gorev['anahtar']}", f"Görev: {gorev['baslik']}", "", "Spec:", gorev.get("spec") or "(spec yok, görev başlığına göre ilerle)"]
    if harita:
        istem += ["", "Proje haritası:", harita]
    if gorev.get("not"):
        istem += ["", "Önceki denemeden ya da insandan gelen not, önce bunu ele al:", gorev["not"]]
    secenek = ClaudeAgentOptions(
        system_prompt=sistem, allowed_tools=["Read", "Write", "Edit", "Bash", "Glob", "Grep"],
        permission_mode="bypassPermissions", cwd=str(DEPO), max_turns=int(os.environ.get("ROTA_MAX_TURNS", "80")),
        model=model, env=ortam, setting_sources=[],
    )
    son_metin, kayit = "", {"girdi": 0, "cikti": 0, "tur": 0, "hata": ""}
    komutlar: dict[str, str] = {}
    async for m in query(prompt="\n".join(istem), options=secenek):
        if isinstance(m, AssistantMessage):
            for b in m.content:
                if isinstance(b, TextBlock) and b.text.strip():
                    son_metin = b.text.strip()
                    bildir("metin", metin=son_metin[:1500])
                elif isinstance(b, ThinkingBlock) and (b.thinking or "").strip():
                    bildir("dusunce", metin=b.thinking.strip()[:1200])
                elif isinstance(b, ToolUseBlock):
                    komutlar[b.id] = b.name
                    _arac_adimi(b.name, b.input or {})
        elif isinstance(m, UserMessage) and isinstance(m.content, list):
            for b in m.content:  # araç sonuçları: yalnızca komut çıktıları ve hatalar izlenir
                if isinstance(b, ToolResultBlock) and (komutlar.get(b.tool_use_id) == "Bash" or b.is_error):
                    icerik = b.content if isinstance(b.content, str) else "\n".join(str(x.get("text", "")) for x in (b.content or []) if isinstance(x, dict))
                    if icerik.strip():
                        bildir("cikti", metin=icerik.strip()[-1500:], hata=bool(b.is_error))
        elif isinstance(m, ResultMessage):
            u = m.usage or {}
            kayit["girdi"] = int(u.get("input_tokens", 0)) + int(u.get("cache_read_input_tokens", 0) or 0) + int(u.get("cache_creation_input_tokens", 0) or 0)
            kayit["cikti"] = int(u.get("output_tokens", 0))
            kayit["tur"] = m.num_turns
            if m.is_error:
                kayit["hata"] = (m.result or m.subtype or "ajan hata verdi")[:500]
            if m.result:
                son_metin = m.result.strip()
    kayit["ozet"] = son_metin[:900]
    return kayit


JUNIT = Path("/tmp/rota-junit.xml")
MADDE_ISARETI = re.compile(r"(?:#|//|\*|--)?\s*Spec\s*:\s*((?:\d+\s*,?\s*)+)", re.I)
TEST_TANIMI = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)|^\s*(?:it|test)\(\s*['\"`]([^'\"`]+)")


def testleri_calistir(komut: str) -> dict:
    """Testleri çalıştırır. pytest ise her testin sonucunu ayrıca toplar (JUnit raporu); değilse yalnızca toplam sayılır."""
    JUNIT.unlink(missing_ok=True)
    ek = f" --junitxml={JUNIT} -o junit_family=xunit1" if "pytest" in komut and "--junitxml" not in komut else ""
    kod, cikti = sh(komut + ek, sure=1200)
    say = lambda kelime: sum(int(x) for x in re.findall(rf"(\d+) {kelime}", cikti))  # noqa: E731
    return {"calisti": True, "kod": kod, "gecti": say("passed"), "kaldi": say("failed") + say("error"), "cikti": cikti[-3000:]}


def test_ayrintisi(ana: str) -> dict:
    """Bu işte eklenen testler (adı, dosyası, sonucu, ajanın belirttiği spec maddeleri) ve kalan bütün testler.

    Sonuç (geçti ya da kaldı) JUnit raporundan, yani çalıştırıcının ölçümünden gelir. Hangi testin hangi spec maddesini
    sınadığı ise test ajanının beyanıdır: testin hemen üstündeki `Spec: 3` yorumundan ya da belge satırından okunur."""
    import xml.etree.ElementTree as ET

    if not JUNIT.exists():
        return {}
    sonuclar: dict[tuple[str, str], dict] = {}
    for tc in ET.parse(JUNIT).getroot().iter("testcase"):
        dosya = tc.get("file") or (tc.get("classname") or "").replace(".", "/") + ".py"
        ad = (tc.get("name") or "").split("[")[0]
        durum, hata = "gecti", ""
        for cocuk in tc:
            if cocuk.tag in ("failure", "error"):
                durum, hata = "kaldi", ((cocuk.get("message") or "") + "\n" + (cocuk.text or "")).strip()[-700:]
            elif cocuk.tag == "skipped" and durum == "gecti":
                durum = "atlandi"
        onceki = sonuclar.get((dosya, ad))
        if onceki is None or durum == "kaldi":  # parametreli testlerde biri kaldıysa test kalmış sayılır
            sonuclar[(dosya, ad)] = {"durum": durum, "hata": hata, "kez": (onceki or {}).get("kez", 0) + 1}
        else:
            onceki["kez"] += 1

    eklenen: dict[tuple[str, str], list[int]] = {}
    fark = subprocess.run(["git", "diff", "-U0", f"origin/{ana}", "--", "."], cwd=DEPO, capture_output=True, text=True).stdout
    dosya = ""
    for satir in fark.splitlines():
        if satir.startswith("+++ "):
            dosya = satir[6:] if satir.startswith("+++ b/") else ""
        elif satir.startswith("+") and dosya and TEST_DESENI.search(dosya):
            m = TEST_TANIMI.match(satir[1:])
            if m:
                eklenen[(dosya, m.group(1) or m.group(2))] = []
    for (dosya, ad) in list(eklenen):  # ajanın beyanı: tanımın üstündeki üç satırda ya da altındaki iki satırda `Spec: n`
        try:
            satirlar = (DEPO / dosya).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, satir in enumerate(satirlar):
            m = TEST_TANIMI.match(satir)
            if m and (m.group(1) or m.group(2)) == ad:
                for yakin in satirlar[max(0, i - 3):i] + satirlar[i + 1:i + 3]:
                    b = MADDE_ISARETI.search(yakin)
                    if b:
                        eklenen[(dosya, ad)] = sorted({int(x) for x in re.findall(r"\d+", b.group(1))})[:8]
                        break
                break

    def kayit(dosya: str, ad: str, maddeler: list[int] | None = None) -> dict:
        r = sonuclar.get((dosya, ad)) or next((v for (d, a), v in sonuclar.items() if a == ad and (d.endswith(dosya) or dosya.endswith(d))), None)
        k = {"ad": ad, "dosya": dosya, "durum": (r or {}).get("durum", "calismadi")}
        if maddeler:
            k["maddeler"] = maddeler
        if r and r["hata"]:
            k["hata"] = r["hata"]
        if r and r["kez"] > 1:
            k["kez"] = r["kez"]
        return k

    yeni = [kayit(d, a, m) for (d, a), m in sorted(eklenen.items())]
    yeni_adlar = {(k["dosya"], k["ad"]) for k in yeni}
    kalan = [kayit(d, a) for (d, a), r in sorted(sonuclar.items()) if r["durum"] == "kaldi" and (d, a) not in yeni_adlar and not any(a == y[1] and (d.endswith(y[0]) or y[0].endswith(d)) for y in yeni_adlar)]
    return {"yeni": yeni[:150], "yeni_toplam": len(yeni), "kalan": kalan[:30], "kalan_toplam": len(kalan), "toplam": len(sonuclar)}


def main() -> None:
    gorev = json.loads(os.environ["ROTA_TASK"])
    sonuc: dict = {"tamam": False, "rol": gorev["rol"], "anahtar": gorev["anahtar"]}
    try:
        kod, cikti = sh(f"git clone -q {gorev['klon']} {DEPO}", cwd=Path("/is"))
        if kod != 0:
            sonuc["hata"] = "kod tabanı çekilemedi: " + re.sub(r"://[^@]+@", "://***@", cikti)[-300:]
            bitir(sonuc)
        # Derleme artıkları commit'e girmesin.
        (DEPO / ".git" / "info" / "exclude").write_text("\n".join(ARTIK) + "\n", encoding="utf-8")
        git("config", "user.name", f"Rota ajanı ({gorev['rol']})")
        git("config", "user.email", "rota-ajan@example.com")
        dal, ana = gorev["dal"], gorev.get("ana_dal", "main")
        if subprocess.run(["git", "rev-parse", "--verify", f"origin/{dal}"], cwd=DEPO, capture_output=True).returncode == 0:
            git("checkout", "-q", dal)
            if gorev["rol"] == "kod":  # ana dal bu arada ilerlemiş olabilir: dalı güncelle
                if subprocess.run(["git", "merge", "--no-edit", "-q", f"origin/{ana}"], cwd=DEPO, capture_output=True).returncode != 0:
                    cakisan = git("diff", "--name-only", "--diff-filter=U").splitlines()
                    gorev["not"] = (f"Ana dal ({ana}) bu dalla çakışıyor. Şu dosyalarda çakışma işaretleri (<<<<<<<, =======, >>>>>>>) var: {', '.join(cakisan)}. "
                                    "Önce bunları çöz: iki tarafın davranışını da koru, hiçbir işareti bırakma. Sonra testleri çalıştır.\n\n" + (gorev.get("not") or "")).strip()
        else:
            git("checkout", "-q", "-b", dal, f"origin/{ana}")

        ayar_yolu = DEPO / ".rota" / "proje.toml"
        ayar = tomllib.loads(ayar_yolu.read_text(encoding="utf-8")) if ayar_yolu.exists() else {}
        test_komutu = ayar.get("test") or ("python -m pytest -q" if (DEPO / "pyproject.toml").exists() or (DEPO / "tests").exists() else "")
        if ayar.get("kurulum"):
            kod, cikti = sh(ayar["kurulum"], sure=900)
            if kod != 0:
                sonuc["hata"] = "kurulum komutu başarısız: " + cikti[-600:]
                bitir(sonuc)
        # Ön koşul: ajan testleri çalıştıramıyorsa kod yazmaz.
        if not test_komutu:
            sonuc["hata"] = "test komutu bulunamadı: .rota/proje.toml içinde `test` tanımlanmalı"
            bitir(sonuc)

        bildir("asama", metin="Kod tabanı hazır, ajan çalışmaya başlıyor")
        kayit = asyncio.run(ajani_calistir(gorev, (ayar.get("harita") or {}).get("ozet", "")))
        sonuc.update({"ozet": kayit["ozet"], "harcama": {"girdi": kayit["girdi"], "cikti": kayit["cikti"]}, "tur": kayit["tur"]})
        if kayit["hata"]:
            sonuc["hata"] = kayit["hata"]
            bitir(sonuc)

        ham = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=DEPO, capture_output=True, text=True).stdout
        degisen = [satir[3:].strip().strip('"') for satir in ham.splitlines() if satir.strip()]
        if gorev["rol"] == "test":
            geri = [d for d in degisen if not TEST_DESENI.search(d)]
            for d in geri:
                if subprocess.run(["git", "ls-files", "--error-unmatch", d], cwd=DEPO, capture_output=True).returncode == 0:
                    git("checkout", "--", d)
                else:
                    (DEPO / d).unlink(missing_ok=True)
            sonuc["geri_alinan"] = geri
            degisen = [d for d in degisen if d not in geri]
        bildir("asama", metin="Ajan bitirdi; testler çalıştırılıyor")
        sonuc["test"] = testleri_calistir(test_komutu)
        bildir("test", gecti=sonuc["test"]["gecti"], kaldi=sonuc["test"]["kaldi"], cikti=sonuc["test"]["cikti"][-1200:])
        try:
            sonuc["testler"] = test_ayrintisi(gorev.get("ana_dal", "main"))
        except Exception as e:  # ayrıntı toplanamazsa iş durmaz; toplam sayılar yine bildirilir
            sonuc["testler"] = {"hata": f"{type(e).__name__}: {e}"[:200]}
        if sh("git grep -lE '^(<<<<<<<|>>>>>>>) ' -- .")[1].strip():
            sonuc["hata"] = "çakışma işaretleri çözülmeden kaldı"
            bitir(sonuc)
        birlesiyor = (DEPO / ".git" / "MERGE_HEAD").exists()
        ileride = subprocess.run(["git", "rev-list", "--count", f"origin/{dal}..HEAD"], cwd=DEPO, capture_output=True, text=True).stdout.strip() not in ("", "0")

        if degisen or birlesiyor:
            git("add", "-A")
            git("commit", "-q", "-m", f"{gorev['anahtar']}: {gorev['baslik']} ({gorev['rol']})\n\nRota-Kayit: {gorev['anahtar']}\nRota-Adim: {gorev['rol']}")
            git("push", "-q", "origin", dal)
        elif ileride:  # yalnızca ana dal birleştirildi
            git("push", "-q", "origin", dal)
        elif gorev["rol"] == "kod":
            sonuc["hata"] = "ajan hiçbir dosyayı değiştirmedi"
            bitir(sonuc)
        sonuc["sha"] = git("rev-parse", "HEAD")
        ozet = git("diff", "--shortstat", f"origin/{ana}...HEAD")
        al = lambda desen: int(m.group(1)) if (m := re.search(desen, ozet)) else 0  # noqa: E731
        sonuc.update({"dosya": al(r"(\d+) file"), "eklenen": al(r"(\d+) insertion"), "silinen": al(r"(\d+) deletion"), "degisen": degisen})
        sonuc["tamam"] = True
    except Exception as e:  # sonuç her durumda bildirilir
        sonuc["hata"] = re.sub(r"://[^@]+@", "://***@", f"{type(e).__name__}: {e}")[:600]
    bitir(sonuc)


if __name__ == "__main__":
    main()
