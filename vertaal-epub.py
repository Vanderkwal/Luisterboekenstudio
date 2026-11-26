#!/usr/bin/env python3
"""Vertaal een EPUB (Engels, Frans, Duits, Spaans, Italiaans, Portugees) naar het Nederlands met een lokaal model via Ollama.
De brontaal wordt automatisch herkend; forceren kan met --bron fr (of en, de, es, it, pt).

Gebruik:
  python vertaal-epub.py BOEK.epub                         -> toont de hoofdstukken
  python vertaal-epub.py BOEK.epub 5,7-12                  -> vertaalt die hoofdstukken (TranslateGemma)
  python vertaal-epub.py BOEK.epub 7 --model gemma4-32k    -> zelfde, met een ander model
Uitvoer: ~/Bureaublad/vertaald/<Titel> (NL).epub  + een .txt om snel na te lezen.
Afgebroken? Start opnieuw met hetzelfde commando: wat al vertaald is, wordt hergebruikt.
"""
import json, re, sys, time, hashlib, zipfile, importlib.util, urllib.request, posixpath
from pathlib import Path
from bs4 import BeautifulSoup
import warnings
warnings.filterwarnings("ignore")

OPF_TAAL = ""
OLLAMA = "http://127.0.0.1:11434/api/generate"
UIT = Path.home() / "Bureaublad" / "vertaald"
BLOK = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "div", "td", "figcaption"]
MAX = 1500

_tn = Path.home() / "ClonEpub-NL" / "clonepub" / "textnorm.py"
_spec = importlib.util.spec_from_file_location("textnorm_nl", _tn)
tn = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(tn)

TALEN = {  # code: (naam in het Engels, bijvoeglijk naamwoord in het Nederlands, veelvoorkomende woordjes)
    "en": ("English", "Engelse", "the and of to is that with for was this have not are which it by be from"),
    "fr": ("French", "Franse", "le les des est une que dans pour pas qui sur avec sont cette du au ce il elle aux"),
    "de": ("German", "Duitse", "der die das und ist nicht mit sich auf dem den ein eine auch wird zu von im"),
    "es": ("Spanish", "Spaanse", "el los las del que una por con para como pero sus este más se al lo están es"),
    "it": ("Italian", "Italiaanse", "il gli della che una per con non sono come anche questo nella più di del"),
    "pt": ("Portuguese", "Portugese", "os das que uma para com não por como mais pelo seu são também da do ao"),
}

TG_PROMPT = ("You are a professional {taal} ({code}) to Dutch (nl) translator. Your goal is to accurately "
             "convey the meaning and nuances of the original {taal} text while adhering to Dutch grammar, "
             "vocabulary, and cultural sensitivities.\nProduce only the Dutch translation, without any "
             "additional explanations or commentary. Please translate the following {taal} text into Dutch:"
             "\n\n\n{tekst}")
LLM_PROMPT = ("Vertaal de volgende {bijv} tekst naar vlot, natuurlijk Nederlands (Nederland). Behoud namen, "
              "titels en vaktermen consequent. Voeg niets toe, vat niet samen, geef geen uitleg: "
              "antwoord ALLEEN met de vertaling.\n{context}\nTe vertalen tekst:\n{tekst}")


def spine_bestanden(z):
    container = z.read("META-INF/container.xml").decode("utf-8", "ignore")
    opf_pad = re.search(r'full-path="([^"]+)"', container).group(1)
    opf = BeautifulSoup(z.read(opf_pad), "xml")
    basis = posixpath.dirname(opf_pad)
    manifest = {i.get("id"): i for i in opf.find_all("item")}
    titel = opf.find("title").get_text(strip=True) if opf.find("title") else "Boek"
    global OPF_TAAL
    OPF_TAAL = opf.find("language").get_text(strip=True) if opf.find("language") else ""
    paden = []
    for ref in opf.find_all("itemref"):
        it = manifest.get(ref.get("idref"))
        if it is not None and "html" in (it.get("media-type") or ""):
            paden.append(posixpath.normpath(posixpath.join(basis, it.get("href").split("#")[0])))
    return opf_pad, titel, paden


def herken_taal(tekst, opf_taal=""):
    """Brontaal raden aan de hand van veelvoorkomende woordjes; bij twijfel de taal uit het EPUB."""
    woorden = re.findall(r"[a-zà-ÿ]+", tekst.lower())
    if woorden:
        scores = {c: sum(1 for w in woorden if w in set(t[2].split())) / len(woorden) for c, t in TALEN.items()}
        beste = sorted(scores, key=scores.get, reverse=True)
        if scores[beste[0]] > 0.05 and scores[beste[0]] > 1.5 * scores[beste[1]]:
            return beste[0]
    opf_taal = (opf_taal or "").lower()[:2]
    return opf_taal if opf_taal in TALEN else "en"


def blokken(soup):
    return [b for b in soup.find_all(BLOK) if not b.find(BLOK) and b.get_text(strip=True)]


def stukken(t):
    if len(t) <= MAX:
        return [t]
    uit, huidig = [], ""
    for z in re.split(r"(?<=[.!?])\s+", t):
        if huidig and len(huidig) + len(z) > MAX:
            uit.append(huidig); huidig = ""
        huidig = (huidig + " " + z).strip()
    return uit + ([huidig] if huidig else [])


def kies(spec, n):
    nrs = []
    for d in spec.split(","):
        if "-" in d:
            a, b = d.split("-"); nrs += range(int(a), int(b) + 1)
        elif d.strip():
            nrs.append(int(d))
    return sorted(i for i in set(nrs) if 0 <= i < n)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    model = "translategemma:12b"
    bron_code = None
    if "--bron" in sys.argv:
        bron_code = sys.argv[sys.argv.index("--bron") + 1].lower()
        args = [a for a in args if a != sys.argv[sys.argv.index("--bron") + 1]]
        if bron_code not in TALEN:
            sys.exit(f"Onbekende taal '{bron_code}'. Kies uit: {', '.join(TALEN)}")
    if "--model" in sys.argv:
        model = sys.argv[sys.argv.index("--model") + 1]
        args = [a for a in args if a != model]
    if not args:
        sys.exit(__doc__)
    bron = Path(args[0]).expanduser()
    z = zipfile.ZipFile(bron)
    opf_pad, titel, paden = spine_bestanden(z)
    soepen = []
    print(titel)
    for i, p in enumerate(paden):
        soup = BeautifulSoup(z.read(p), "xml")
        tn.strip_notes(soup)
        bl = blokken(soup)
        kop = bl[0].get_text(" ", strip=True)[:55] if bl else "(leeg)"
        print(f"  {i:2d}. {kop}  ({sum(len(b.get_text()) for b in bl)} tekens)")
        soepen.append(soup)
    if len(args) < 2:
        sys.exit("\nKies hoofdstukken, bv.:  ... vertaal-epub.py BOEK.epub 5,7-12  [--model gemma4-32k]")

    gekozen = kies(args[1], len(paden))
    if bron_code is None:
        proef = " ".join(b.get_text(" ") for i in gekozen for b in blokken(soepen[i]))[:20000]
        bron_code = herken_taal(proef, OPF_TAAL)
    taal, bijv = TALEN[bron_code][0], TALEN[bron_code][1]
    print(f"Brontaal: {taal} ({bron_code}) -> Nederlands", flush=True)
    UIT.mkdir(parents=True, exist_ok=True)
    veilig = re.sub(r"[^\w\- ]", "", titel).strip() or "Boek"
    tag = re.sub(r"[^\w]", "-", model)
    cache_pad = UIT / f".{veilig}-{tag}.json"
    cache = json.loads(cache_pad.read_text()) if cache_pad.exists() else {}
    is_tg = "translategemma" in model
    totaal = sum(len(blokken(soepen[i])) for i in gekozen)
    gedaan = 0
    vorige = ""

    def vertaal(tekst):
        nonlocal vorige
        sleutel = hashlib.sha1((model + tekst).encode()).hexdigest()
        if sleutel in cache:
            vorige = tekst
            return cache[sleutel]
        if is_tg:
            prompt = TG_PROMPT.format(taal=taal, code=bron_code, tekst=tekst)
            body = {"model": model, "prompt": prompt, "stream": False,
                    "options": {"temperature": 0.1, "num_ctx": 4096}}
        else:
            ctx = f"(Context, niet vertalen - vorige alinea: {vorige[-600:]})" if vorige else ""
            prompt = LLM_PROMPT.format(bijv=bijv, context=ctx, tekst=tekst)
            body = {"model": model, "prompt": prompt, "stream": False, "think": False,
                    "options": {"temperature": 0.2, "num_ctx": 8192}}
        req = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
        for poging in range(6):
            try:
                antwoord = json.loads(urllib.request.urlopen(req, timeout=600).read())["response"].strip()
                break
            except Exception as e:  # Ollama even weg of gecrasht: wachten en opnieuw
                cache_pad.write_text(json.dumps(cache, ensure_ascii=False))
                if poging == 5:
                    raise
                print(f"      (Ollama gaf geen antwoord: {type(e).__name__}; opnieuw over {20 * (poging + 1)} s)", flush=True)
                time.sleep(20 * (poging + 1))
        antwoord = re.sub(r"^(Vertaling|Translation)\s*:\s*", "", antwoord, flags=re.I).strip()
        cache[sleutel] = antwoord
        vorige = tekst
        return antwoord

    txt = []
    for i in gekozen:
        bl = blokken(soepen[i])
        print(f"[hoofdstuk {i}] {len(bl)} alinea's")
        for b in bl:
            origineel = re.sub(r"\s+", " ", b.get_text(" ", strip=True))
            nl = " ".join(vertaal(s) for s in stukken(origineel))
            b.clear()
            b.string = nl
            txt.append(nl)
            gedaan += 1
            if gedaan % 10 == 0 or gedaan == totaal:
                print(f"      {gedaan}/{totaal} alinea's", flush=True)
                cache_pad.write_text(json.dumps(cache, ensure_ascii=False))
        txt.append("")
    cache_pad.write_text(json.dumps(cache, ensure_ascii=False))

    # nieuw EPUB: alleen de gekozen hoofdstukken, rest ongewijzigd
    uit_epub = UIT / f"{veilig} (NL).epub"
    gekozen_paden = {paden[i]: soepen[i] for i in gekozen}
    with zipfile.ZipFile(uit_epub, "w") as nieuw:
        nieuw.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for info in z.infolist():
            if info.filename == "mimetype":
                continue
            data = z.read(info.filename)
            if info.filename in gekozen_paden:
                data = str(gekozen_paden[info.filename]).encode("utf-8")
            elif info.filename == opf_pad:
                s = data.decode("utf-8", "ignore")
                s = re.sub(r"(<dc:language[^>]*>)[^<]*", r"\1nl", s)
                s = re.sub(r"(<dc:title[^>]*>)([^<]*)", lambda m: m.group(1) + m.group(2) + " (NL)", s, count=1)
                data = s.encode("utf-8")
            nieuw.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    (UIT / f"{veilig} (NL) - {tag}.txt").write_text("\n\n".join(txt), encoding="utf-8")
    (UIT / f"{veilig} (NL).hoofdstukken.json").write_text(json.dumps({"bestanden": [paden[i] for i in gekozen]}))

    try:  # model uit het videogeheugen halen
        urllib.request.urlopen(urllib.request.Request(OLLAMA, json.dumps(
            {"model": model, "keep_alive": 0}).encode(), {"Content-Type": "application/json"}), timeout=60)
    except Exception:
        pass
    print(f"\nKLAAR: {uit_epub}\nOm na te lezen: {UIT / f'{veilig} (NL) - {tag}.txt'}")


if __name__ == "__main__":
    main()
