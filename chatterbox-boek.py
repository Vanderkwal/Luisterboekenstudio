#!/usr/bin/env python3
"""EPUB -> Nederlands luisterboek (m4b) met Chatterbox en een gekloonde stem.

Gebruik:
  python chatterbox-boek.py BOEK.epub                 -> toont de hoofdstukken
  python chatterbox-boek.py BOEK.epub 4,6,7,9-16      -> maakt het luisterboek
Afgebroken? Start gewoon opnieuw met hetzelfde commando: klare hoofdstukken worden overgeslagen.
"""
import hashlib, unicodedata
import os, re, sys, subprocess, importlib.util
from pathlib import Path

# ---------------- instellingen ----------------
STEM = Path(os.environ.get("CB_STEM", Path.home() / "Bureaublad" / "nederlandse-mannenstem.wav"))
UITMAP = Path(os.environ.get("CB_UIT", Path.home() / "Bureaublad" / "audioboeken"))
EXAGGERATION = float(os.environ.get("CB_EXAG", 0.25))   # "rustig C"
CFG_WEIGHT = float(os.environ.get("CB_CFG", 0.1))
PAUZE_ZIN = float(os.environ.get("CB_PAUZE", 0.45))
PAUZE_ALINEA, PAUZE_TITEL = PAUZE_ZIN * 2, 1.5
MAX_STUK = 250                                 # tekens per stuk voor het model

TAAL = os.environ.get("CB_TAAL", "nl")              # "nl" of "en"
# tekstopkuis (voetnoten + getallen): Nederlands uit ClonEpub NL, Engels uit ClonEpub
_tn = Path.home() / ("ClonEpub-NL" if TAAL == "nl" else "ClonEpub-Pocket") / "clonepub" / "textnorm.py"
_spec = importlib.util.spec_from_file_location("textnorm_nl", _tn)
tn = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(tn)
_tn_en = Path.home() / "ClonEpub-Pocket" / "clonepub" / "textnorm.py"
_spec = importlib.util.spec_from_file_location("textnorm_en", _tn_en)
tn_en = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(tn_en)
EN_CITATEN = os.environ.get("CB_EN_CITATEN", "0") == "1" and TAAL == "nl"

_EN = set("the a an and of to for with you your my i it are was be been not no do does at by from this that "
          "what love baby let get go come back since time all just like up down out over oh yeah can will "
          "we they he she his her our their when where who why how there here one".split())
_NL = set("de het een en van te voor met je jij mijn ik niet geen zijn was ben dit dat wat liefde laat ga kom "
          "terug sinds tijd alle gewoon zoals maar ook nog wel er die wij zij hij haar ons hun wanneer waar wie "
          "waarom hoe daar hier".split())
_CITAAT = re.compile(r"“([^”]+)”|\"([^\"]+)\"|(?<!\w)‘((?:[^’]|’(?=\w))+)’(?!\w)|(?<!\w)'((?:[^']|'(?=\w))+)'(?!\w)")


def is_engels(t):
    woorden = re.findall(r"[^\W\d_]+", t.lower())
    if not woorden:
        return False
    en, nl = sum(w in _EN for w in woorden), sum(w in _NL for w in woorden)
    if en != nl:
        return en > nl
    en_m = len(re.findall(r"th|wh|w|y\b|ing\b|ck|ou|ea", t.lower()))
    nl_m = len(re.findall(r"ij|oe|ui|aa|uu|sch|eeu|cht\b|en\b", t.lower()))
    if en_m != nl_m:
        return en_m > nl_m
    return sum(w[:1].isupper() for w in t.split()) >= 2      # Titel In Hoofdletters -> songtitel


def segmenten(zin):
    """Splits een (ruwe) zin in [(tekst, taal)]: Engelse citaten en titels apart in het Engels."""
    if not EN_CITATEN:
        return [(zin, TAAL)]
    uit, pos = [], 0
    for m in _CITAAT.finditer(zin):
        binnen = next(g for g in m.groups() if g)
        if not is_engels(binnen):
            continue
        uit.append((zin[pos:m.start()], TAAL))
        uit.append((binnen, "en"))
        pos = m.end()
    uit.append((zin[pos:], TAAL))
    return [(t, taal) for t, taal in uit if any(c.isalnum() for c in t)]

import ebooklib
from ebooklib import epub
from bs4 import BeautifulSoup
import warnings
warnings.filterwarnings("ignore")

BLOK = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "div"]


def lees_hoofdstukken(pad):
    boek = epub.read_epub(str(pad))
    titel = (boek.get_metadata("DC", "title") or [["Luisterboek"]])[0][0]
    auteur = (boek.get_metadata("DC", "creator") or [["Onbekend"]])[0][0]
    items = [boek.get_item_with_id(i) for i, _ in boek.spine]
    hst = []
    for it in items:
        if not it or it.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        soup = BeautifulSoup(it.get_content(), "lxml")
        for t in soup(["script", "style"]):
            t.decompose()
        tn.strip_notes(soup)
        kop = soup.find(["h1", "h2", "h3"])
        naam = kop.get_text(" ", strip=True) if kop else (soup.title.get_text(strip=True) if soup.title else it.get_name())
        alineas = []
        for b in soup.find_all(BLOK):
            if b.find(BLOK):
                continue
            t = re.sub(r"\s+", " ", b.get_text(" ", strip=True))
            t = re.sub(r"\[\s*\d+\s*\]", "", t).strip()
            if t:
                alineas.append(t)
        if alineas and alineas[0] == naam:
            alineas = alineas[1:]
        if not kop:
            if alineas and len(alineas[0]) <= 90:
                naam = alineas.pop(0)
                if re.fullmatch(r"\d+\.?", naam) and alineas and len(alineas[0]) <= 90:
                    naam = naam.rstrip(".") + ". " + alineas.pop(0)
            else:
                naam = ""
        hst.append({"naam": naam, "alineas": alineas, "bestand": it.get_name()})
    return titel, auteur, hst


_VERVANG = {"œ": "oe", "Œ": "Oe", "æ": "ae", "Æ": "Ae", "ß": "ss", "ș": "s", "ş": "s", "Ș": "S", "Ş": "S",
            "ț": "t", "ţ": "t", "Ț": "T", "Ţ": "T", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D"}


def veilig_schrift(t):
    """Tekens waar het stemmodel op kan crashen omzetten of weghalen."""
    t = unicodedata.normalize("NFKC", t)
    t = "".join(_VERVANG.get(c, c) for c in t)
    t = re.sub(r"[\[(]\s*(\.\.\.|…)\s*[\])]", " ", t)       # [...] en (...)
    t = re.sub(r"[\[\]*#_|<>{}~^`\\]", " ", t)
    uit = []
    for c in t:
        if ord(c) < 0x250 or c in "…’‘“”«»—–":
            uit.append(c)
        else:
            uit.append(unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode() or " ")
    return re.sub(r"\s+([.,;:!?])", r"\1", "".join(uit))


def opkuis(t, taal=None):
    t = veilig_schrift(t)
    t = t.replace("’", "'").replace("‘", "'")
    for c in ['"', "“", "”", "«", "»"]:
        t = t.replace(c, "")
    t = t.replace("…", "...")
    t = re.sub(r"\s*[—–]\s*", ", ", t)
    t = (tn_en if taal == "en" else tn).normalize_numbers(t)
    t = re.sub(r"\b[A-Z]{2,}\b", lambda m: m.group(0) if len(m.group(0)) <= 3 else m.group(0).title(), t)
    return re.sub(r"\s+", " ", t).strip()


def knip(z):
    while len(z) > MAX_STUK:
        k = max(z.rfind(t, 0, MAX_STUK) for t in (", ", "; ", ": "))
        if k < 60:
            k = z.rfind(" ", 0, MAX_STUK)
        yield z[:k + 1].strip()
        z = z[k + 1:].strip()
    if any(c.isalnum() for c in z):
        yield z


def zinnen(alinea):
    """Ruwe zinnen (aanhalingstekens nog intact), elk als lijst van (tekst, taal)-stukken."""
    for z in re.split(r"(?<=[.!?…])\s+(?=[A-Z0-9'‘“\"(])", re.sub(r"\s+", " ", alinea).strip()):
        delen = []
        for tekst, taal in segmenten(z):
            delen += [(s, taal) for s in knip(opkuis(tekst, taal))]
        if delen:
            yield delen


def kies(spec, n):
    nrs = []
    for deel in spec.split(","):
        if "-" in deel:
            a, b = deel.split("-"); nrs += range(int(a), int(b) + 1)
        elif deel.strip():
            nrs.append(int(deel))
    return [i for i in nrs if 0 <= i < n]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    epubpad = Path(sys.argv[1]).expanduser()
    titel, auteur, hst = lees_hoofdstukken(epubpad)
    print(f"{titel} - {auteur}")
    for i, h in enumerate(hst):
        print(f"  {i:2d}. {(h['naam'] or '(zonder titel)')[:60]}  ({sum(len(a) for a in h['alineas'])} tekens)")
    if len(sys.argv) < 3:
        sys.exit("\nKies hoofdstukken, bv.:  ... chatterbox-boek.py BOEK.epub 4,6-16")

    if sys.argv[2] == "vertaald":   # alle hoofdstukken die vertaal-epub.py vertaalde
        import json
        lijst = json.loads(epubpad.with_suffix(".hoofdstukken.json").read_text())["bestanden"]
        gekozen = [i for i, h in enumerate(hst) if any(p.endswith(h["bestand"]) for p in lijst)]
    else:
        gekozen = kies(sys.argv[2], len(hst))
    veilig = re.sub(r"[^\w\- ]", "", titel).strip() or "Luisterboek"
    werk = UITMAP / f"{veilig} (werkmap)"
    werk.mkdir(parents=True, exist_ok=True)
    (werk / ".ignore").touch()

    import torch, torchaudio as ta
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
    sr = model.sr
    stil = lambda s: torch.zeros(1, int(sr * s))

    # --- crashbescherming: welke zin was bezig toen het vorige keer misliep? ---
    bezig = werk / "bezig.txt"
    crashlijst = werk / "crashzinnen.txt"
    if bezig.exists():
        with open(crashlijst, "a", encoding="utf-8") as f:
            f.write(bezig.read_text(encoding="utf-8").split("\t")[0] + "\n")
        print(f"      (vorige keer gecrasht op: {bezig.read_text(encoding='utf-8').split(chr(9), 1)[-1][:80]})", flush=True)
        bezig.unlink()
    crashes = crashlijst.read_text().split() if crashlijst.exists() else []

    def spreek(tekst, taal=TAAL):
        sleutel = hashlib.sha1(tekst.encode()).hexdigest()[:12]
        n = crashes.count(sleutel)
        if n >= 2:
            print(f"      (zin overgeslagen, het model crashte erop: {tekst[:60]})", flush=True)
            return stil(0.3)
        if n == 1:   # tweede kans: zonder accenten en bijzondere tekens
            tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode()
        bezig.write_text(sleutel + "\t" + tekst, encoding="utf-8")
        wav = _spreek(tekst, taal)
        bezig.unlink(missing_ok=True)
        return wav

    def _spreek(tekst, taal=TAAL):
        grens = max(6.0, len(tekst) * 0.14)          # te lang = model ontspoort
        beste = None
        for poging in range(3):
            wav = model.generate(tekst, language_id=taal, audio_prompt_path=str(STEM),
                                 exaggeration=EXAGGERATION, cfg_weight=CFG_WEIGHT).cpu()
            if wav.shape[-1] / sr <= grens:
                return wav
            beste = wav if beste is None or wav.shape[-1] < beste.shape[-1] else beste
            print(f"      (ontsporing vermoed, opnieuw: poging {poging + 2})")
        return beste

    klaar = []
    for nr, i in enumerate(gekozen, 1):
        h = hst[i]
        bestand = werk / f"{i:03d}.wav"
        if bestand.exists():
            print(f"[{nr}/{len(gekozen)}] {h['naam']}: al klaar, overgeslagen")
            klaar.append((h["naam"] or f"Deel {nr}", bestand)); continue
        print(f"[{nr}/{len(gekozen)}] {h['naam']}")
        if not h["alineas"]:
            print("      leeg hoofdstuk, overgeslagen"); continue
        delen = [spreek(opkuis(h["naam"])), stil(PAUZE_TITEL)] if h["naam"] else []
        totaal = len(h["alineas"])
        for a, alinea in enumerate(h["alineas"], 1):
            for zin in zinnen(alinea):
                delen += [spreek(t, taal) for t, taal in zin] + [stil(PAUZE_ZIN)]
            delen.append(stil(PAUZE_ALINEA - PAUZE_ZIN))
            if a % 10 == 0 or a == totaal:
                print(f"      alinea {a}/{totaal}", flush=True)
        tmp = bestand.with_suffix(".tmp.wav")
        ta.save(str(tmp), torch.cat(delen, dim=1), sr)
        tmp.rename(bestand)
        print(f"      klaar ({sum(d.shape[-1] for d in delen) / sr / 60:.1f} min)")
        klaar.append((h["naam"] or f"Deel {nr}", bestand))

    # m4b met hoofdstukken
    meta = ";FFMETADATA1\ntitle=%s\nartist=%s\nalbum=%s\ngenre=Audiobook\n" % (titel, auteur, titel)
    start = 0
    lijst = werk / "lijst.txt"
    with open(lijst, "w") as f:
        for naam, pad in klaar:
            f.write(f"file '{pad}'\n")
            duur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                  "-of", "csv=p=0", str(pad)]).strip())
            eind = start + int(duur * 1000)
            meta += f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\nEND={eind}\ntitle={naam}\n"
            start = eind
    (werk / "meta.txt").write_text(meta, encoding="utf-8")
    uit = UITMAP / f"{veilig}.m4b"
    tijdelijk = uit.with_name("." + uit.name + ".bezig")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lijst),
                    "-i", str(werk / "meta.txt"), "-map_metadata", "1", "-map", "0:a",
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-f", "mp4", str(tijdelijk)], check=True)
    os.replace(tijdelijk, uit)
    print(f"\nKLAAR: {uit}")


if __name__ == "__main__":
    if os.environ.get("CB_KIND") == "1" or len(sys.argv) < 3:
        main()
    else:   # bewaker: bij een crash automatisch herstarten, het script gaat verder waar het was
        for keer in range(1, 9):
            r = subprocess.run([sys.executable, *sys.argv], env=dict(os.environ, CB_KIND="1", PYTHONUNBUFFERED="1"))
            if r.returncode == 0:
                sys.exit(0)
            if r.returncode < 0:      # met de Stop-knop gestopt
                sys.exit(1)
            print(f"\n*** Fout opgetreden. Automatische herstart {keer}/8: verder waar hij was. ***\n", flush=True)
        sys.exit("Acht keer na elkaar mislukt: gestopt. Stuur het logboek naar Claude.")
