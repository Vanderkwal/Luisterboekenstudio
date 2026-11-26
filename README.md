# Luisterboek Studio

Een lokale webapp (Gradio) die van een EPUB een **luisterboek (.m4b met hoofdstukken)** maakt met een **gekloonde stem**, en die boeken in een andere taal eerst **vertaalt naar het Nederlands**. Alles draait op één thuis-pc met een NVIDIA-kaart (getest: RTX 3060 12 GB, 16 GB RAM, Ubuntu). Er gaat niets naar de cloud.

## Wat het doet

| Tabblad | Wat | Motor |
|---|---|---|
| **Luisterboek** | EPUB in het Nederlands of Engels voorlezen | Nederlands: [Chatterbox Multilingual](https://github.com/resemble-ai/chatterbox) · Engels: ClonEpub ([Pocket TTS](https://github.com/kyutai-labs/pocket-tts)) |
| **Vertalen** | EPUB in een andere taal (EN, FR, DE, ES, IT, PT) vertalen naar het Nederlands, en daarna meteen voorlezen | [TranslateGemma 12B](https://ollama.com) via Ollama (of een ander Ollama-model) |

## Opbouw

```
luisterboek-studio.py      Gradio-webpagina (poort 7870): uploads, hoofdstukkeuze, stemkeuze, logboek, downloads.
                           Start telkens één taak als apart proces en toont het logboek live.
vertaal-epub.py            EPUB -> Nederlands EPUB via de Ollama-API. Herkent de brontaal zelf,
                           cachet elke alinea (hervatten na een crash), herbouwt het EPUB.
chatterbox-boek.py         EPUB -> Nederlands (of Engels) luisterboek met Chatterbox.
                           Tekstopkuis (voetnoten, getallen uitschrijven, vreemde tekens), zinnen opknippen,
                           bewaker die ontspoorde zinnen opnieuw laat maken, crashbescherming met automatische
                           herstart, m4b met hoofdstukmarkers via ffmpeg.
clonepub-boek.py           Engelse EPUB -> luisterboek met ClonEpub/Pocket TTS, zonder de ClonEpub-GUI.
clonepub-aanpassingen/     Aangepaste bestanden voor ClonEpub-Pocket:
  core.py                  - "nakijker": controleert per zin duur en stiltes (tempo per stem gemeten),
                             laat mislukte zinnen opnieuw maken, knipt lange zinnen op natuurlijke rustpunten
  textnorm.py              - voetnoten, bronvermeldingen en literatuurlijsten weg; getallen uitschrijven (EN)
```

Elke stap schrijft tussenresultaten weg in een werkmap, zodat een afgebroken taak verdergaat waar ze was.

## Vereisten

- Ubuntu, NVIDIA-driver + CUDA, `ffmpeg`
- [Ollama](https://ollama.com) met `translategemma:12b` (vertalen)
- conda-omgeving **chatterbox** (Python 3.11): Chatterbox van GitHub + Gradio → `requirements-studio.txt`
- ClonEpub-Pocket met eigen `.venv` (Engels), met de bestanden uit `clonepub-aanpassingen/`
- voor Nederlandse getallen/voetnoten: een `textnorm.py` in `~/ClonEpub-NL/clonepub/` (zie code)

Paden staan bovenaan in de scripts (`~/Bureaublad/audioboeken`, `~/Bureaublad/vertaald`, `~/Luisterboek-Studio/stemmen`) en zijn te overschrijven met omgevingsvariabelen (`CB_STEM`, `CB_UIT`, `CB_EXAG`, `CB_CFG`, `CB_PAUZE`, `CB_TAAL`).

## Starten

```bash
conda activate chatterbox
python luisterboek-studio.py        # http://localhost:7870
```

Als vaste dienst: zie `luisterboek-studio.service` (gebruikersnaam en paden aanpassen).

## Stemmen

Stemfragmenten (10–30 s, één spreker, geen muziek) horen in `~/Luisterboek-Studio/stemmen/` en zitten **bewust niet** in deze repository. Kloon alleen stemmen waarvoor je toestemming hebt, en gebruik de resultaten privé.

## Ervaringen / bekende beperkingen

- Chatterbox `cfg_weight 0.0` + `exaggeration 0.25` geeft de rustigste Nederlandse vertelstem.
- Gradio kopieert uploads en downloads naar `GRADIO_TEMP_DIR`; zet die op de grote schijf (staat in het servicebestand), anders loopt `/tmp` vol.
- Eén zware GPU-taak tegelijk (vertalen, voorlezen of OCR), anders tekort aan VRAM/RAM.

## Met dank aan

Chatterbox (Resemble AI), Pocket TTS (Kyutai), ClonEpub (gebaseerd op audiblez van Claudio Santini), TranslateGemma (Google), Ollama, Gradio.
