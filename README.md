# ConvertiTutto

Convertitore di file per l'uso quotidiano, con interfaccia grafica moderna. I file vengono elaborati in locale, senza caricarli online.

## Funzionalità
- File singoli, multipli o intere cartelle (con sottocartelle opzionali)
- Modalità **Auto** per selezioni miste, oppure formato a scelta
- Stato per ogni file, avanzamento, log, pulsante Stop
- Tema scuro e chiaro
- Gli originali non vengono modificati e i file esistenti non vengono sovrascritti

## Formati

| Categoria | Ingresso | Uscita |
|---|---|---|
| Immagini | HEIC, HEIF, WEBP, AVIF, BMP, TIFF | PNG, JPG |
| Video | MOV, MKV, AVI, WEBM | MP4 (H.264 + AAC) |
| Audio | WAV, M4A, FLAC, OGG, AAC | MP3, WAV |
| Documenti | DOC, DOCX, ODT, RTF, PPT, PPTX | PDF |

In **Auto**: WEBP, BMP e AVIF diventano PNG; HEIC, HEIF e TIFF diventano JPG; video in MP4, audio in MP3, documenti in PDF.

## Avvio da Python
Serve Python 3.10 o successivo (consigliato 3.12).

```bash
python convertitore.py
```

Al primo avvio i pacchetti mancanti (`customtkinter`, `pillow`, `pillow-heif`, `imageio-ffmpeg`) vengono installati con `pip`: serve la connessione a internet. Su Linux può servire `sudo apt install python3-tk`.

## Dipendenze opzionali (documenti)
- **LibreOffice** (consigliato, gratuito): https://www.libreoffice.org
- In alternativa, su Windows, **Microsoft Word e PowerPoint**, pilotati tramite PowerShell (non serve `docx2pdf`).

Senza nessuno dei due, immagini, video e audio funzionano comunque. Il pulsante **Stato dipendenze** mostra cosa è disponibile.

## Creare l'eseguibile (Windows)
Da PowerShell, nella cartella del progetto:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install customtkinter "pillow>=11.3" pillow-heif imageio-ffmpeg pyinstaller
.\.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed --name ConvertiTutto --collect-all customtkinter --collect-all pillow_heif --collect-all imageio_ffmpeg --hidden-import _pillow_heif convertitore.py
```

Il risultato è `dist\ConvertiTutto.exe`. Nell'exe `pip` non viene mai eseguito (controllo `sys.frozen`). LibreOffice e Office non sono inclusi. Se l'exe non si avvia, ricompila senza `--windowed` per leggere l'errore.

## Pubblicare su GitHub
1. Installa [Git](https://git-scm.com).
2. Su https://github.com/new crea il repository `convertitutto` **vuoto** (senza README né `.gitignore`).
3. Nella cartella del progetto, sostituendo `TUO-UTENTE`:

```bash
git init
git add convertitore.py README.md .gitignore
git commit -m "Prima versione"
git branch -M main
git remote add origin https://github.com/TUO-UTENTE/convertitutto.git
git push -u origin main
```

Se Git chiede chi sei, esegui `git config --global user.name "Il tuo nome"` e `git config --global user.email "tua@email"`, poi ripeti il commit. Per distribuire l'exe usa la sezione **Releases** di GitHub, non il repository.

## Limitazioni note
- Da immagini animate o TIFF multipagina viene convertito solo il primo fotogramma.
- Nel JPG la trasparenza diventa bianca.
- I video vengono ricodificati; sottotitoli e capitoli possono andare persi. I video HDR non vengono adattati a SDR.
- L'impaginazione dei PDF può differire, soprattutto con LibreOffice.
- Lo Stop durante una conversione con Office può lasciare aperto Word o PowerPoint. La conversione delle immagini si ferma dopo il file in corso.
- Con Office, file protetti da password o finestre di dialogo possono bloccare la conversione: premi Stop.
- I componenti inclusi (FFmpeg, x264, librerie HEIF) hanno licenze proprie, anche GPL: controllale prima di distribuire l'exe.
