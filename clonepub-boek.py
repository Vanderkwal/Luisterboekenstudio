#!/usr/bin/env python3
"""EPUB -> Engels luisterboek (m4b) met ClonEpub (Pocket TTS), zonder ClonEpub-venster.

Draait met de Python van ClonEpub:
  ~/ClonEpub-Pocket/.venv/bin/python ~/clonepub-boek.py BOEK.epub --lijst
  ~/ClonEpub-Pocket/.venv/bin/python ~/clonepub-boek.py --stemmen
  ~/ClonEpub-Pocket/.venv/bin/python ~/clonepub-boek.py --nieuwe-stem FRAGMENT.wav "Naam"
  ~/ClonEpub-Pocket/.venv/bin/python ~/clonepub-boek.py BOEK.epub 3,5-9 --stem custom:naam
Afgebroken? Start opnieuw met hetzelfde commando: klare hoofdstukken worden overgeslagen.
"""
import argparse, json, re, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "ClonEpub-Pocket"))
from clonepub import core  # noqa: E402

UITMAP = Path.home() / "Bureaublad" / "audioboeken"


def keuze(tekst, n):
    gekozen = set()
    for deel in tekst.split(","):
        deel = deel.strip()
        if not deel:
            continue
        if "-" in deel:
            a, b = deel.split("-", 1)
            gekozen.update(range(int(a), int(b) + 1))
        else:
            gekozen.add(int(deel))
    return [i for i in sorted(gekozen) if 1 <= i <= n]


def veilige_naam(t):
    t = re.sub(r'[\\/:*?"<>|]', "", t).strip()
    return t[:120] or "Luisterboek"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("epub", nargs="?")
    ap.add_argument("hoofdstukken", nargs="?")
    ap.add_argument("--lijst", action="store_true", help="hoofdstukken als JSON tonen")
    ap.add_argument("--stemmen", action="store_true", help="beschikbare stemmen als JSON tonen")
    ap.add_argument("--stem", default="alba", help="stem-id, bv. alba of custom:naam")
    ap.add_argument("--nieuwe-stem", nargs=2, metavar=("FRAGMENT", "NAAM"))
    args = ap.parse_args()

    if args.stemmen:
        print(json.dumps(core.list_voices(), ensure_ascii=False))
        return
    if args.nieuwe_stem:
        print(json.dumps(core.save_custom_voice(*args.nieuwe_stem), ensure_ascii=False))
        return
    if not args.epub:
        sys.exit("Geef een EPUB-bestand op.")

    boek = core.load_epub(args.epub)
    hst = boek["chapters"]

    if args.lijst or not args.hoofdstukken:
        print(json.dumps({"titel": boek["title"], "auteur": boek["author"], "hoofdstukken": [
            {"nr": i + 1, "naam": h["name"], "tekens": h["length"], "aan": h["selected"]}
            for i, h in enumerate(hst)
        ]}, ensure_ascii=False))
        return

    nrs = keuze(args.hoofdstukken, len(hst))
    if not nrs:
        sys.exit("Geen geldige hoofdstukken gekozen.")
    gekozen = [hst[i - 1] for i in nrs]

    titel = veilige_naam(boek["title"])
    werkmap = UITMAP / f"{titel} (werkmap)"
    werkmap.mkdir(parents=True, exist_ok=True)
    print(f"Boek: {boek['title']} - {boek['author']}", flush=True)
    print(f"Stem: {args.stem}, {len(gekozen)} hoofdstukken", flush=True)

    vorige = {"hst": None, "stap": -1}

    def voortgang(percent=0, status=""):
        m = re.match(r"Generating (.*) \((\d+)%\)", status or "")
        if m:
            naam, p = m.group(1), int(m.group(2))
            if naam != vorige["hst"]:
                idx = next((k for k, h in enumerate(gekozen) if h["name"] == naam), 0)
                print(f"[{idx + 1}/{len(gekozen)}] {naam}", flush=True)
                vorige.update(hst=naam, stap=-1)
            stap = p // 10
            if stap > vorige["stap"] and p < 100:
                print(f"    {p}%", flush=True)
                vorige["stap"] = stap
        elif status:
            print(f"    {status}", flush=True)

    cover = boek.get("cover")
    if cover is not None and hasattr(cover, "get_content"):
        cover = cover.get_content()

    resultaat = core.generate_audiobook(
        gekozen,
        str(werkmap),
        voice_preset=args.stem,
        progress_callback=voortgang,
        book_title=boek["title"],
        book_author=boek["author"],
        cover_image=cover,
    )

    if isinstance(resultaat, (str, Path)) and Path(resultaat).exists():
        doel = UITMAP / f"{titel}.m4b"
        shutil.move(str(resultaat), doel)
        shutil.rmtree(werkmap, ignore_errors=True)
        print(f"KLAAR: {doel}", flush=True)
    else:
        print(f"KLAAR (losse hoofdstukken in {werkmap})", flush=True)


if __name__ == "__main__":
    main()
