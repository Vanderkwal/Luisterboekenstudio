#!/usr/bin/env python3
"""Luisterboek Studio: webpagina rond chatterbox-boek.py, clonepub-boek.py en vertaal-epub.py (poort 7870)."""
import os, re, sys, json, shlex, signal, shutil, subprocess, importlib.util, zipfile
from pathlib import Path
import gradio as gr

HOME = Path.home()
BASIS = HOME / "Luisterboek-Studio"
BOEKEN, STEMMEN = BASIS / "boeken", BASIS / "stemmen"
LOG = BASIS / "log.txt"
UIT = HOME / "Bureaublad" / "audioboeken"
VERTAALD = HOME / "Bureaublad" / "vertaald"
SCRIPT = HOME / "chatterbox-boek.py"
VSCRIPT = HOME / "vertaal-epub.py"
SCRIPT_EN = HOME / "clonepub-boek.py"                       # Engels met ClonEpub (Pocket TTS)
PY_EN = HOME / "ClonEpub-Pocket" / ".venv" / "bin" / "python"
STEMMEN_EN = BASIS / "stemmen-engels"                        # bronfragmenten van nieuwe ClonEpub-stemmen
for d in (BOEKEN, STEMMEN, STEMMEN_EN, UIT, VERTAALD):
    d.mkdir(parents=True, exist_ok=True)
standaard = HOME / "Bureaublad" / "nederlandse-mannenstem.wav"
if standaard.exists() and not any(STEMMEN.iterdir()):
    shutil.copy(standaard, STEMMEN / standaard.name)


def laad(naam, pad):
    spec = importlib.util.spec_from_file_location(naam, pad)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

cbb = laad("cbb", SCRIPT)
vt = laad("vt", VSCRIPT)

OVERSLAAN = re.compile(r"^(noten|notes|dankwoord|acknowledg|over de auteur|about the author|inhoud|contents|"
                       r"colofon|copyright|index|register|bibliogra|literatuur|bronnen|references|©)", re.I)
MODELLEN = ["translategemma:12b", "gemma4-32k"]
TALEN = {"Nederlands": "nl", "Engels": "en"}          # Chatterbox
CLONEPUB = "Engels (ClonEpub)"                           # Pocket TTS met de ClonEpub-stemmen
TAALKEUZES = ["Nederlands", "Engels", CLONEPUB]
JOB = {"proc": None, "wat": ""}


# ---------------------------------------------------------------- gedeeld
def bezig():
    p = JOB["proc"]
    return p is not None and p.poll() is None


def gpu_vrijmaken():
    try:
        uit = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=20).stdout
        for regel in uit.splitlines()[1:]:
            if regel.strip():
                subprocess.run(["ollama", "stop", regel.split()[0]], capture_output=True, timeout=20)
    except Exception:
        pass


def start_job(cmd, wat, env=None):
    if bezig():
        return f"Er loopt al iets: {JOB['wat']}. Wacht tot het klaar is of stop het eerst."
    JOB["wat"] = wat
    if LOG.exists():
        LOG.replace(LOG.with_name("log-vorige.txt"))   # vorig logboek bewaren voor foutzoeken
    JOB["proc"] = subprocess.Popen(cmd, env=env or dict(os.environ), stdout=open(LOG, "w"),
                                   stderr=subprocess.STDOUT, start_new_session=True)
    return f"Gestart: {wat}. Je mag deze pagina sluiten; het loopt door."


def stoppen():
    if bezig():
        os.killpg(JOB["proc"].pid, signal.SIGTERM)
        return "Gestopt. Wat al klaar is, blijft bewaard; opnieuw starten gaat verder waar het was."
    return "Er loopt niets."


def logtekst():
    regels = []
    if LOG.exists():
        for r in LOG.read_text(errors="ignore").splitlines():
            r = r.split("\r")[-1].rstrip()
            if r and not r.startswith(("Sampling", "Fetching", "Download", "Reconstruction")) \
                    and "Warning" not in r and "deprecat" not in r and "self.gen" not in r:
                regels.append(r)
    kop = f"⏳ Bezig met: {JOB['wat']}" if bezig() else "✅ Geen taak actief"
    return kop + "\n\n" + "\n".join(regels[-25:])


def pad_van(bestand):
    return Path(bestand if isinstance(bestand, str) else bestand.name)


# ---------------------------------------------------------------- luisterboek
def stemmen():
    return sorted(p.name for p in STEMMEN.iterdir() if p.suffix.lower() in (".wav", ".mp3", ".m4a", ".flac"))


def clonepub(*args, timeout=300):
    """Roept clonepub-boek.py aan (in de Python van ClonEpub) en geeft de JSON-uitvoer terug."""
    r = subprocess.run([str(PY_EN), str(SCRIPT_EN), *map(str, args)],
                       capture_output=True, text=True, timeout=timeout)
    for regel in reversed(r.stdout.splitlines()):
        if regel.startswith(("[", "{")):
            return json.loads(regel)
    raise RuntimeError((r.stderr or r.stdout).strip()[-500:] or "Geen antwoord van ClonEpub")


def stemmen_clonepub():
    try:
        lijst = clonepub("--stemmen", timeout=120)
    except Exception as e:
        print("ClonEpub-stemmen niet geladen:", e)
        return [("Alba (ingebouwd)", "alba")]
    return [(f"{v['name']} (eigen stem)" if v.get("type") == "custom" else v["name"], v["id"]) for v in lijst]


def stemkeuzes(taal, kies=None):
    keuzes = stemmen_clonepub() if taal == CLONEPUB else stemmen()
    waarden = [k[1] if isinstance(k, tuple) else k for k in keuzes]
    waarde = kies if kies in waarden else (waarden[0] if waarden else None)
    return gr.update(choices=keuzes, value=waarde)


def taal_van_boek(pad):
    try:
        from ebooklib import epub
        meta = epub.read_epub(str(pad)).get_metadata("DC", "language")
        return CLONEPUB if meta and meta[0][0].lower().startswith("en") else "Nederlands"
    except Exception:
        return "Nederlands"


def hoofdstukken_clonepub(doel):
    try:
        boek = clonepub(doel, "--lijst")
    except Exception as e:
        return f"⚠️ ClonEpub kon het boek niet lezen: {e}", gr.update(choices=[], value=[])
    keuzes, aan = [], []
    for h in boek["hoofdstukken"]:
        if h["tekens"] == 0:
            continue
        label = f"{h['nr']:02d}. {h['naam'] or '(zonder titel)'}  ·  {h['tekens']:,} tekens".replace(",", ".")
        keuzes.append(label)
        if h["aan"] and not OVERSLAAN.match(h["naam"] or ""):
            aan.append(label)
    info = (f"### {boek['titel']}\n*{boek['auteur']}* · Engels (ClonEpub) · {len(keuzes)} delen · "
            f"voorgeselecteerd: {len(aan)}")
    return info, gr.update(choices=keuzes, value=aan)


def boek_laden(bestand):
    if not bestand:
        return "", "Sleep een EPUB-bestand in het vak.", gr.update(choices=[], value=[])
    bron = pad_van(bestand)
    doel = BOEKEN / bron.name
    if bron != doel:
        shutil.copy(bron, doel)
    titel, auteur, hst = cbb.lees_hoofdstukken(doel)
    keuzes, aan = [], []
    for i, h in enumerate(hst):
        n = sum(len(a) for a in h["alineas"])
        if n == 0:
            continue
        label = f"{i:02d}. {h['naam'] or '(zonder titel)'}  ·  {n:,} tekens".replace(",", ".")
        keuzes.append(label)
        if n >= 1500 and not OVERSLAAN.match(h["naam"] or ""):
            aan.append(label)
    info = f"### {titel}\n*{auteur}* · {len(keuzes)} delen · voorgeselecteerd: {len(aan)}"
    return str(doel), info, gr.update(choices=keuzes, value=aan)


def boek_laden_ui(bestand, stem_nu):
    """EPUB in het vak gesleept: taal herkennen, juiste hoofdstukken en stemmen tonen."""
    pad, info, hst = boek_laden(bestand)
    if not pad:
        return pad, info, hst, gr.update(), gr.update()
    taal = taal_van_boek(pad)
    if taal == CLONEPUB:
        info, hst = hoofdstukken_clonepub(pad)
    return pad, info, hst, gr.update(value=taal), stemkeuzes(taal, stem_nu)


def taal_gewijzigd(taal, pad, stem_nu):
    if not pad:
        return gr.update(), gr.update(), stemkeuzes(taal, stem_nu)
    if taal == CLONEPUB:
        info, hst = hoofdstukken_clonepub(pad)
    else:
        _, info, hst = boek_laden(pad)
    return info, hst, stemkeuzes(taal, stem_nu)


def stem_toevoegen(bestand, taal):
    if not bestand:
        return stemkeuzes(taal), ""
    bron = pad_van(bestand)
    if taal == CLONEPUB:
        doel = STEMMEN_EN / bron.name
        shutil.copy(bron, doel)
        try:
            r = clonepub("--nieuwe-stem", doel, bron.stem)
        except Exception as e:
            return stemkeuzes(taal), f"⚠️ Stem opslaan mislukt: {e}"
        if not r.get("success"):
            return stemkeuzes(taal), f"⚠️ Stem opslaan mislukt: {r.get('error')}"
        return stemkeuzes(taal, r["voice_id"]), f"ClonEpub-stem **{bron.stem}** opgeslagen."
    shutil.copy(bron, STEMMEN / bron.name)
    return stemkeuzes(taal, bron.name), f"Stem **{bron.name}** toegevoegd."


def klank_env(stem, exag, cfg, pauze, taal="nl", en_cit=True):
    return dict(os.environ, CB_STEM=str(STEMMEN / stem), CB_UIT=str(UIT), CB_TAAL=taal,
                CB_EN_CITATEN="1" if en_cit else "0",
                CB_EXAG=str(exag), CB_CFG=str(cfg), CB_PAUZE=str(pauze))


def boek_starten(pad, gekozen, stem, exag, cfg, pauze, taal, en_cit):
    if not pad or not gekozen:
        return "Kies eerst een boek en minstens één hoofdstuk."
    if not stem:
        return "Kies eerst een stem."
    if bezig():
        return f"Er loopt al iets: {JOB['wat']}."
    nrs = ",".join(str(int(c.split(".")[0])) for c in gekozen)
    if taal == CLONEPUB:
        gpu_vrijmaken()
        return start_job([str(PY_EN), "-u", str(SCRIPT_EN), pad, nrs, "--stem", stem],
                         f"luisterboek {Path(pad).stem} met ClonEpub ({len(gekozen)} delen)")
    if stem not in stemmen():
        return "Kies een Chatterbox-stem (zet de taal even op Nederlands of Engels)."
    env = klank_env(stem, exag, cfg, pauze, TALEN.get(taal, "nl"), en_cit)
    gpu_vrijmaken()
    return start_job([sys.executable, "-u", str(SCRIPT), pad, nrs],
                     f"luisterboek {Path(pad).stem} ({len(gekozen)} delen)", env)


def boek_status():
    boeken = sorted(UIT.glob("*.m4b"), key=lambda p: p.stat().st_mtime, reverse=True)
    return logtekst(), [str(p) for p in boeken[:20]]


# ---------------------------------------------------------------- vertalen
def vt_laden(bestand):
    if not bestand:
        return "", "Sleep een Engels EPUB-bestand in het vak.", gr.update(choices=[], value=[]), ""
    bron = pad_van(bestand)
    doel = BOEKEN / bron.name
    if bron != doel:
        shutil.copy(bron, doel)
    z = zipfile.ZipFile(doel)
    _, titel, paden = vt.spine_bestanden(z)
    keuzes, aan = [], []
    for i, p in enumerate(paden):
        soup = vt.BeautifulSoup(z.read(p), "xml")
        vt.tn.strip_notes(soup)
        bl = vt.blokken(soup)
        n = sum(len(b.get_text()) for b in bl)
        if n == 0:
            continue
        kop = bl[0].get_text(" ", strip=True)[:60]
        label = f"{i:02d}. {kop}  ·  {n:,} tekens".replace(",", ".")
        keuzes.append(label)
        if n >= 1500 and not OVERSLAAN.match(kop):
            aan.append(label)
    info = f"### {titel}\n{len(keuzes)} delen · voorgeselecteerd: {len(aan)}"
    return str(doel), info, gr.update(choices=keuzes, value=aan), titel


def vt_starten(pad, gekozen, model):
    if not pad or not gekozen:
        return "Kies eerst een boek en minstens één hoofdstuk."
    if bezig():
        return f"Er loopt al iets: {JOB['wat']}."
    nrs = ",".join(str(int(c.split(".")[0])) for c in gekozen)
    gpu_vrijmaken()
    return start_job([sys.executable, "-u", str(VSCRIPT), pad, nrs, "--model", model],
                     f"vertaling {Path(pad).stem} met {model} ({len(gekozen)} delen)")


def vt_en_voorlezen(pad, gekozen, model, titel, stem, exag, cfg, pauze, en_cit):
    if not pad or not gekozen:
        return "Kies eerst een boek en minstens één hoofdstuk."
    if not stem or stem not in stemmen():
        return "Kies eerst een Chatterbox-stem in het tabblad Luisterboek (taal op Nederlands)."
    if bezig():
        return f"Er loopt al iets: {JOB['wat']}."
    nrs = ",".join(str(int(c.split(".")[0])) for c in gekozen)
    veilig = re.sub(r"[^\w\- ]", "", titel).strip() or "Boek"
    nl_epub = VERTAALD / f"{veilig} (NL).epub"
    py = shlex.quote(sys.executable)
    keten = (f"{py} -u {shlex.quote(str(VSCRIPT))} {shlex.quote(pad)} {nrs} --model {shlex.quote(model)} && "
             f"echo && echo '=== Vertaling klaar, nu het luisterboek ===' && "
             f"{py} -u {shlex.quote(str(SCRIPT))} {shlex.quote(str(nl_epub))} vertaald")
    gpu_vrijmaken()
    return start_job(["bash", "-c", keten], f"vertalen + luisterboek {veilig} ({len(gekozen)} delen)",
                     klank_env(stem, exag, cfg, pauze, "nl", en_cit))


def vertaalde_boeken():
    return sorted((p.name for p in VERTAALD.glob("*.epub")), key=lambda n: (VERTAALD / n).stat().st_mtime,
                  reverse=True)


def vt_status():
    bestanden = sorted([*VERTAALD.glob("*.epub"), *VERTAALD.glob("*.txt")],
                       key=lambda p: p.stat().st_mtime, reverse=True)
    return logtekst(), [str(p) for p in bestanden[:20]], gr.update(choices=vertaalde_boeken())


def naar_luisterboek(naam, stem_nu):
    if not naam:
        return "", "Kies eerst een vertaald boek.", gr.update(choices=[], value=[]), gr.update(), \
            gr.update(), gr.update()
    pad, info, keuze = boek_laden(str(VERTAALD / naam))
    return pad, info, keuze, gr.update(selected="luister"), gr.update(value="Nederlands"), \
        stemkeuzes("Nederlands", stem_nu)


# ---------------------------------------------------------------- pagina
with gr.Blocks(title="Luisterboek Studio") as demo:
    gr.Markdown("# 🎧 Luisterboek Studio")
    with gr.Tabs() as tabs:
        with gr.Tab("Luisterboek", id="luister"):
            gr.Markdown("EPUB → luisterboek met je eigen stem. Nederlands met Chatterbox, Engels met Chatterbox of ClonEpub.")
            pad = gr.State("")
            with gr.Row():
                with gr.Column(scale=3):
                    epub = gr.File(label="1. Sleep hier je EPUB", file_types=[".epub"])
                    info = gr.Markdown()
                    hoofdstukken = gr.CheckboxGroup(label="2. Hoofdstukken (noten, dankwoord en tussenbladen staan al uit)")
                with gr.Column(scale=2):
                    stem = gr.Dropdown(label="3. Stem", choices=stemmen(), value=(stemmen() or [None])[0])
                    nieuwe_stem = gr.File(label="Nieuwe stem toevoegen (10–30 s, één spreker)",
                                          file_types=[".wav", ".mp3", ".m4a", ".flac"])
                    with gr.Accordion("Klank bijstellen (alleen Chatterbox)", open=False):
                        exag = gr.Slider(0.1, 0.8, value=0.25, step=0.05, label="Expressie (lager = rustiger)")
                        cfg = gr.Slider(0.0, 0.7, value=0.0, step=0.05, label="Tempo-sturing (lager = trager, minder accent)")
                        pauze = gr.Slider(0.2, 1.0, value=0.45, step=0.05, label="Pauze tussen zinnen (seconden)")
                    with gr.Row():
                        start = gr.Button("▶ Start", variant="primary")
                        stop = gr.Button("■ Stop")
                    taal = gr.Radio(TAALKEUZES, value="Nederlands",
                                    label="Taal en stemmodel (Engelse boeken kiezen vanzelf ClonEpub)")
                    en_cit = gr.Checkbox(value=True, label="Engelse citaten en titels in het Engels uitspreken (bij Nederlands)")
                    melding = gr.Markdown()
            gr.Markdown("## Voortgang")
            log = gr.Textbox(lines=14, show_label=False)
            klaar = gr.File(label="Klare luisterboeken (klik om te downloaden)", file_count="multiple")

        with gr.Tab("Vertalen", id="vertaal"):
            gr.Markdown("Engels EPUB → Nederlands EPUB met een lokaal vertaalmodel. Daarna met één klik naar het luisterboek.")
            vpad = gr.State("")
            vtitel = gr.State("")
            with gr.Row():
                with gr.Column(scale=3):
                    vepub = gr.File(label="1. Sleep hier je Engelse EPUB", file_types=[".epub"])
                    vinfo = gr.Markdown()
                    vhoofdstukken = gr.CheckboxGroup(label="2. Hoofdstukken om te vertalen")
                with gr.Column(scale=2):
                    model = gr.Dropdown(label="3. Vertaalmodel", choices=MODELLEN, value=MODELLEN[0])
                    vcombi = gr.Button("▶ Vertalen + voorlezen (alles in één keer)", variant="primary")
                    gr.Markdown("Stem en klank komen uit het tabblad **Luisterboek**.")
                    with gr.Row():
                        vstart = gr.Button("Alleen vertalen")
                        vstop = gr.Button("■ Stop")
                    vmelding = gr.Markdown()
                    gr.Markdown("**4. Klaar?** Kies het vertaalde boek en stuur het door:")
                    vkeuze = gr.Dropdown(label="Vertaald boek", choices=vertaalde_boeken())
                    door = gr.Button("➜ Naar Luisterboek")
            gr.Markdown("## Voortgang")
            vlog = gr.Textbox(lines=14, show_label=False)
            vklaar = gr.File(label="Vertaalde boeken en leesversies (.txt)", file_count="multiple")

    epub.change(boek_laden_ui, [epub, stem], [pad, info, hoofdstukken, taal, stem])
    taal.input(taal_gewijzigd, [taal, pad, stem], [info, hoofdstukken, stem])
    nieuwe_stem.change(stem_toevoegen, [nieuwe_stem, taal], [stem, melding])
    start.click(boek_starten, [pad, hoofdstukken, stem, exag, cfg, pauze, taal, en_cit], melding)
    stop.click(stoppen, None, melding)
    vepub.change(vt_laden, vepub, [vpad, vinfo, vhoofdstukken, vtitel])
    vstart.click(vt_starten, [vpad, vhoofdstukken, model], vmelding)
    vcombi.click(vt_en_voorlezen, [vpad, vhoofdstukken, model, vtitel, stem, exag, cfg, pauze, en_cit], vmelding)
    vstop.click(stoppen, None, vmelding)
    door.click(naar_luisterboek, [vkeuze, stem], [pad, info, hoofdstukken, tabs, taal, stem])
    gr.Timer(3).tick(boek_status, None, [log, klaar])
    gr.Timer(3).tick(vt_status, None, [vlog, vklaar, vkeuze])
    demo.load(boek_status, None, [log, klaar])

demo.queue().launch(server_name="0.0.0.0", server_port=7870, allowed_paths=[str(UIT), str(VERTAALD)])
