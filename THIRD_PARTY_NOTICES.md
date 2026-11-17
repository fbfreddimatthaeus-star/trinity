# Trinity — Drittanbieter-Lizenzen

> **Stand 2026-11-09. Faktensammlung, keine Rechtsberatung und nicht rechtlich geprüft** (Zieldatei 7.1 Kriterium 11).
> Quelle: die Paketdaten der Entwickler-venv (Python 3.11.9, 204 Pakete), `electron/package.json` und die Modellkarten der Anbieter.
> Die Lizenz von Trinity selbst ist **noch nicht festgelegt** (offene Entscheidung, siehe `STATUS.md`). Bis dahin gilt: alle Rechte vorbehalten. Im Repository liegt allerdings seit dem ersten GitHub-Commit vom 22.09. eine `LICENSE` mit Apache 2.0; der Widerspruch ist Teil der Rechtsprüfung (`docs/legal/README.md`, Frage A3).

Die Lizenztexte der Python-Pakete liegen in deren `*.dist-info`-Ordnern, die von Electron und Chromium in `electron/node_modules/electron/dist/LICENSE` und `LICENSES.chromium.html`. Eine Portable-Instanz (`make_portable.bat`) kopiert diese Ordner mit.

## Wie die Teile auf den PC kommen

| Teil | Installation (`install.bat`) | Portable-Instanz | Setup.exe (seit 11.11.) | Lizenz |
|---|---|---|---|---|
| Python 3.11 | vom Nutzer installiert | kopiert | mitgeliefert (eigenes Python im Programmordner) | PSF-2.0 |
| Electron 44 mit Chromium | `npm install` | kopiert | mitgeliefert | MIT; Chromium: BSD-3-Clause und weitere (`LICENSES.chromium.html`) |
| Python-Pakete (Liste unten) | `pip install` | kopiert (die ganze venv) | mitgeliefert (nur Kern aus `requirements.txt`, Versionen wie getestet) | siehe unten |
| Schriften Geist und Geist Mono (Vercel), Inter (The Inter Project Authors, seit 16.11., aus `@fontsource/inter` 5.3.0) | im Repository | kopiert | mitgeliefert | SIL Open Font License 1.1 (`OFL-*.txt` neben den Dateien) |
| Icons der linken Seitenleiste: Phosphor Icons 2.1.1 (Regular, seit 16.11., aus `@phosphor-icons/core`) | im Repository (als Inline-SVG in `electron/renderer/index.html`) | kopiert | mitgeliefert | MIT (`electron/renderer/LICENSE-phosphor.txt`) |
| Ollama | vom Nutzer installiert | nicht enthalten | Knopf im Einrichtungsassistenten (offizieller Installer) | MIT |
| Sprachmodelle in Ollama (`qwen2.5:7b`, `llama3.1:8b`) | Knopf im Setup bzw. `ollama pull` | nicht enthalten | Knopf im Einrichtungsassistenten | siehe Modelle |
| Spracherkennung faster-whisper (Modell `medium` von Systran) | Download beim ersten Start (Hugging Face) | kopiert | mitgeliefert (`medium` und `small` fürs Wake-Word) | MIT |
| kokoro-Stimme (`.tts_models/kokoro/`) | nicht von `install.bat` geladen | kopiert | nicht enthalten | Apache-2.0 |
| Piper-Stimmen (`.tts_models/piper/`, aus den Releases von k2-fsa/sherpa-onnx) | `install.bat` lädt Kerstin, weitere auf Knopfdruck im Setup (SHA-256 geprüft) | kopiert | mitgeliefert: Kerstin und Alba (englisch), weitere auf Knopfdruck | Stimmen CC0, darin eSpeak-NG-Daten (GPL-3.0) |
| Bibliotheken des Displays (`electron/renderer/vendor/`) | im Repository (seit 11.11.) | kopiert | mitgeliefert | siehe Display, Lizenztext je Ordner in `LICENSE.txt` |
| pip (PyPA) | im venv | kopiert | mitgeliefert (für die optionalen Pakete der Setup-Seite) | MIT |
| Git (MinGit von Git for Windows 2.56.0.windows.4) | vom Nutzer installiert | nicht enthalten | nicht enthalten, lädt Trinity auf Knopfdruck nach (Settings → Selbstentwicklung, SHA-256 und Signatur geprüft) | GPL-2.0 (Quellcode bei git-for-windows/git) |
| Optionale Pakete der Setup-Seite: kokoro-onnx mit Modell Kokoro-82M v1.0, OpenCV | `install.bat /full` | kopiert | nur auf Häkchen geladen | Apache-2.0; kokoro-onnx zieht phonemizer (GPL-3.0) und espeakng-loader nach |
| Browser für Playwright (Chromium, Chromium Headless Shell, ffmpeg) | nicht geladen (`python -m playwright install chromium`) | nicht enthalten | mitgeliefert (`ms-playwright/`) | Chromium: BSD-3-Clause und weitere; ffmpeg-Build von Playwright: LGPL-2.1 |

## Modelle

| Modell | Wofür | Lizenz | Hinweis |
|---|---|---|---|
| Qwen 2.5 7B Instruct (`qwen2.5:7b`) | Orchestrator | Apache-2.0 | — |
| Qwen 2.5 3B Instruct (`qwen2.5:3b`) | Empfehlung des Setups ohne passende Grafikkarte | **Qwen Research License** | ⚠ nur nicht kommerziell (Forschung und Erprobung) |
| Llama 3.1 8B (`llama3.1:8b`) | Rückfall | Llama 3.1 Community License | ⚠ Namensnennung „Built with Llama“, Nutzungsrichtlinie (AUP), Grenze 700 Mio. monatliche Nutzer |
| Qwen3-VL 8B (`qwen3-vl:8b`, über Ollama) | Bild-Analyse lokal, empfohlen (optional, Knopf im Panel Models, seit 11.11.) | Apache-2.0 | — |
| LLaVA 13B (`llava:13b`, über Ollama) | Bild-Analyse lokal, älter (optional) | Llama 2 Community License | ⚠ wie Llama: Nutzungsrichtlinie, Grenze 700 Mio. monatliche Nutzer |
| faster-whisper `medium` (Systran, aus OpenAI Whisper) | Spracherkennung | MIT | — |
| Silero VAD (in faster-whisper enthalten) | Spracherkennung | MIT | — |
| Kokoro-82M v1.0 (hexgrad), `voices-v1.0.bin` | englische Stimme | Apache-2.0 | — |
| Thorsten-Voice/Kokoro, Stil-Datei `thorsten.npy` | deutsche kokoro-Stimme (optional) | Apache-2.0, Daten CC0 | — |
| espeak-ng (`espeak-ng.dll` im Paket `espeakng-loader`, von kokoro-onnx benötigt) | Aussprache für kokoro | GPL-3.0-or-later | ⚠ siehe Auffälligkeiten |
| Piper-Stimmen `de_DE-kerstin-low` (Datensatz rhasspy/dataset-voice-kerstin) und `de_DE-thorsten-medium` (Thorsten-Voice) | deutsche Standardstimme (Anhang D.7, seit 09.11.) | CC0 | — |
| sherpa-onnx 1.x (`sherpa-onnx`, `sherpa-onnx-core`) | spricht die Piper-Stimmen | Apache-2.0; enthält eSpeak NG fest eingebaut (GPL-3.0-or-later) | ⚠ siehe Auffälligkeiten; 2.x ohne eSpeak kann Piper nicht sprechen |
| faster-whisper `small` (Systran, aus OpenAI Whisper) | Wake-Word „Trinity“ (eigener Erkenner, seit 11.11.) | MIT | — |
| openWakeWord-Modelle (`hey_jarvis` und weitere, im Paket `openwakeword`) | Wake-Word, alter Weg (`wake_word.engine: openwakeword`, nicht mehr installiert) | **CC BY-NC-SA 4.0** | ⚠ nicht kommerziell; die Bibliothek selbst ist Apache-2.0 |
| XTTS v2 (Coqui) | Stimm-Klonen (optional, `tts.engine: "xtts"`) | **Coqui Public Model License 1.0** | ⚠ nur nicht kommerziell, auch für die erzeugten Aufnahmen; Coqui gibt es nicht mehr |
| sd-turbo (Stability AI) | Bilder erzeugen (optional) | Stability AI Community License | ⚠ kommerziell nur unter 1 Mio. US-$ Jahresumsatz und mit Registrierung bei Stability AI |
| Qwen3-Embedding 0.6B (`qwen3-embedding:0.6b`, über Ollama) | Code-Wissen und Langzeit-Erinnerung (eigener Vektorspeicher, seit 11.11.) | Apache-2.0 | — |
| paraphrase-multilingual-MiniLM-L12-v2 | Code-Wissen, alter Weg (`rag.backend: chromadb`, optional) | Apache-2.0 | — |

Die optionalen Modelle lädt Trinity erst, wenn die Funktion zum ersten Mal genutzt wird (Hugging Face). Sie liegen danach im Cache des Nutzers, nicht in der Portable-Instanz.

## Stimmen für weitere Sprachen (seit 11.11.)

Je Sprache eine Piper-Stimme (über sherpa-onnx), geladen nur auf Knopfdruck in Settings → Sprachen, mit SHA-256 aus dem Release von k2-fsa/sherpa-onnx. Aufgenommen sind nur Stimmen, deren Lizenz kommerzielle Nutzung erlaubt (CC0, CC BY, CC BY-SA, MIT). Ausgeschlossen sind nicht kommerzielle (Türkisch, Serbisch, Luxemburgisch), solche mit unklarer Lizenz (Arabisch, Georgisch, Indonesisch, Swahili, Malayalam) und GPL/AGPL. Für CC BY und CC BY-SA gilt die Namensnennung unten; CC BY-SA verlangt bei Weitergabe veränderter Modelle dieselbe Lizenz.

| Sprache | Stimme | Lizenz | Quelle (Datensatz) |
|---|---|---|---|
| Deutsch | `de_DE-kerstin-low` | CC0 | https://github.com/rhasspy/dataset-voice-kerstin |
| Deutsch | `de_DE-thorsten-medium` | CC0 | https://github.com/thorstenMueller/Thorsten-Voice |
| Albanisch | `sq_AL-edon-medium` | CC0 | https://huggingface.co/edonseki/folsh.ai |
| Baskisch | `eu_ES-antton-medium` | CC BY 4.0 | https://huggingface.co/datasets/itzune/antton-dataset |
| Chinesisch | `zh_CN-chaowen-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Dänisch | `da_DK-talesyntese-medium` | CC0 | https://www.nb.no/sprakbanken/en/resource-catalogue/oai-nb-no-sbr-21/ |
| Englisch | `en_GB-alba-medium` | CC BY 4.0 | https://datashare.ed.ac.uk/handle/10283/3270 |
| Finnisch | `fi_FI-harri-medium` | CC0 | https://www.kaggle.com/bryanpark/finnish-single-speaker-speech-dataset |
| Französisch | `fr_FR-siwis-medium` | CC BY 4.0 | https://datashare.is.ed.ac.uk/handle/10283/2353 |
| Griechisch | `el_GR-rapunzelina-low` | CC0 | https://www.kaggle.com/datasets/bryanpark/greek-single-speaker-speech-dataset |
| Isländisch | `is_IS-bui-medium` | CC BY 4.0 | http://hdl.handle.net/20.500.12537/104 |
| Italienisch | `it_IT-paola-medium` | CC0 | https://huggingface.co/datasets/paolapersico1/Voice-Dataset-Italian |
| Kasachisch | `kk_KZ-issai-high` | CC BY 4.0 | https://github.com/IS2AI/Kazakh_TTS |
| Katalanisch | `ca_ES-upc_ona-medium` | CC BY-SA 3.0 | https://collectivat.cat/asr#upc-festcat-tts-corpora |
| Lettisch | `lv_LV-aivars-medium` | CC0 | https://huggingface.co/RaivisDejus/Piper-lv_LV-Aivars-medium |
| Nepali | `ne_NP-chitwan-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Niederländisch | `nl_BE-nathalie-medium` | CC0 | https://github.com/rhasspy/dataset-voice-nathalie |
| Norwegisch | `no_NO-talesyntese-medium` | CC0 | https://www.nb.no/sprakbanken/en/resource-catalogue/oai-nb-no-sbr-15/ |
| Persisch | `fa_IR-amir-medium` | CC0 | https://datacula.com/tts-databases |
| Polnisch | `pl_PL-darkman-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Portugiesisch | `pt_BR-cadu-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Rumänisch | `ro_RO-mihai-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Russisch | `ru_RU-denis-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Schwedisch | `sv_SE-alma-medium` | CC BY 4.0 | https://huggingface.co/yeagersthlm/piper-voice-sv-alma |
| Slowakisch | `sk_SK-lili-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Slowenisch | `sl_SI-artur-medium` | CC BY 4.0 | https://huggingface.co/datasets/ppisljar/artur_studio_tts/ |
| Spanisch | `es_ES-davefx-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Tschechisch | `cs_CZ-jirka-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Ukrainisch | `uk_UA-ukrainian_tts-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Ungarisch | `hu_HU-anna-medium` | CC0 | https://github.com/OHF-Voice/voice-datasets |
| Urdu | `ur_PK-fasih-medium` | MIT | https://github.com/OHF-Voice/piper1-gpl |
| Vietnamesisch | `vi_VN-vais1000-medium` | CC BY 4.0 | https://ieee-dataport.org/documents/vais-1000-vietnamese-speech-synthesis-corpus |
| Walisisch | `cy_GB-bu_tts-medium` | CC BY 4.0 | https://huggingface.co/datasets/techiaith/bu-tts-cy-en |

## Display (nur bei Projektionen)

Diese Bibliotheken liegen seit 11.11. unverändert unter `electron/renderer/vendor/` (Eigenbau vor Fremddienst, Zieldatei 5.6), jeweils mit dem Lizenztext in `LICENSE.txt`. Das Display lädt sie nur, wenn etwas projiziert wird, und prüft dabei den Integritäts-Hash des Originals: three.js r128 mit GLTFLoader und OrbitControls (MIT), Vega 5.30, Vega-Lite 5.21, vega-embed 6.26, vega-interpreter 1.0.5 (BSD-3-Clause), Leaflet 1.9.4 mit seinen Bildern (BSD-2-Clause), DOMPurify 3.1.6 (Apache-2.0 oder MPL-2.0), marked 12.0.2 (MIT), highlight.js 11.9.0 mit dem Stil atom-one-dark (BSD-3-Clause). Aus dem Netz kommen nur noch die Kartenkacheln, von OpenStreetMap (Daten ODbL, Namensnennung wird angezeigt) oder Stadia Maps.

## Python-Pakete nach Lizenz

- **MIT** (75): annotated-doc 0.0.5, annotated-types 0.8.0, anthropic 1.3.0, anyio 4.15.0, apscheduler 3.11.3, attrs 26.1.0, audioread 3.1.0, build 1.6.1, cbor2 6.1.4, cffi 2.1.1, charset-normalizer 3.5.1, comtypes 1.4.16, coqpit-config 0.2.5, ctranslate2 4.8.2, dlinfo 2.0.0, docopt 0.6.2, docstring_parser 0.18.0, durationpy 0.11, einops 0.8.2, et_xmlfile 2.0.0, eval_type_backport 0.4.0, fastapi 0.141.1, faster-whisper 1.2.1, filelock 3.32.5, fonttools 4.64.0, h11 0.16.0, httptools 0.8.0, ifaddr 0.2.0, inflect 7.5.0, iniconfig 2.3.0, jiter 0.16.0, jsonpath-python 1.1.6, jsonschema 4.26.0, jsonschema-specifications 2025.9.1, kokoro-onnx 0.6.1, markdown-it-py 4.2.0, mdurl 0.1.2, mmh3 5.3.0, monotonic-alignment-search 0.2.1, more-itertools 11.1.0, narwhals 2.25.0, ollama 0.6.2, onnxruntime 1.29.0, openpyxl 3.1.5, pip 26.2.1, platformdirs 4.11.7, pluggy 1.6.0, pydantic 2.13.5, pydantic-settings 2.15.0, pydantic_core 2.46.5, pyee 13.0.1, pyparsing 3.3.2, pyproject_hooks 1.3.3, pysbd 0.3.4, pyscreeze 1.0.1, pytest 9.1.1, pytest-timeout 2.4.0, python-docx 1.2.0, python-pptx 1.0.2, pytweening 1.2.0, pyyaml 6.0.3, referencing 0.37.0, rich 15.0.0, rpds-py 2026.6.3, setuptools 84.0.0, six 1.17.0, sounddevice 0.5.6, truststore 0.10.4, typeguard 4.6.0, typer 0.27.2, typing-inspection 0.4.4, tzlocal 5.4.4, urllib3 2.7.0, watchfiles 1.3.0, zipp 4.1.0
- **BSD** (52): av 18.1.0, click 8.5.0, cloudpickle 3.1.2, colorama 0.4.6, contourpy 1.3.3, cycler 0.12.1, decorator 5.3.1, fsspec 2026.7.0, httpcore 1.0.9, httpcore2 2.12.0, httpx 0.28.1, httpx2 2.12.0, idna 3.19, jinja2 3.1.6, joblib 1.6.0, kiwisolver 1.5.1, lazy-loader 0.5, llvmlite 0.49.0, lxml 6.1.3, markdown 3.10.3, markupsafe 3.0.3, mpmath 1.3.0, networkx 3.6.1, numba 0.67.0, oauthlib 3.3.1, pooch 1.9.0, protobuf 7.36.1, psutil 7.2.2, pyasn1 0.6.4, pyasn1_modules 0.4.2, pyautogui 0.9.54, pybase64 1.5.0, pycparser 3.0, pygetwindow 0.0.9, pygments 2.21.0, pypdf 6.21.3, pyperclip 1.11.0, pyrect 0.2.0, python-dotenv 1.2.3, scikit-learn 1.9.0, scipy 1.17.1, soundfile 0.14.0, starlette 1.6.0, sympy 1.14.0, threadpoolctl 3.6.0, torchaudio 2.11.0, torchcodec 0.16.0, uvicorn 0.52.4, webauthn 3.0.0, websockets 17.1, werkzeug 3.1.8, xlsxwriter 3.3.0
- **Apache-2.0** (46): absl-py 2.5.0, accelerate 1.15.0, aiosignal 1.4.0, bcrypt 5.0.0, chromadb 1.5.9, coqui-tts-trainer 0.3.3, diffusers 0.31.0, flatbuffers 25.12.19, frozenlist 1.8.0, googleapis-common-protos 1.75.3, grpcio 1.83.1, hf-xet 1.6.0, huggingface_hub 0.36.2, importlib_metadata 9.0.1, importlib_resources 7.1.0, ko-speech-tools 0.1.0, kubernetes 36.0.3, mistralai 2.10.1, msgpack 1.2.2, multidict 6.7.1, openai 3.19.0, opencv-python 5.0.0.93, opentelemetry-api 1.44.0, opentelemetry-exporter-otlp-proto-common 1.44.0, opentelemetry-exporter-otlp-proto-grpc 1.44.0, opentelemetry-proto 1.44.0, opentelemetry-sdk 1.44.0, opentelemetry-semantic-conventions 0.65b0, openwakeword 0.6.0, overrides 7.7.0, playwright 1.62.0, propcache 0.5.2, pyopenssl 26.4.0, pypika 0.51.1, requests 2.34.2, safetensors 0.8.0, sentence-transformers 3.4.1, tenacity 9.1.4, tensorboard 2.21.0, tensorboard-data-server 0.7.2, tokenizers 0.22.2, transformers 4.57.6, tzdata 2026.3, watchdog 6.0.0, websocket-client 1.9.2, yarl 1.24.5
- **ISC** (4): anyascii 0.3.3, librosa 0.11.0, requests-oauthlib 2.0.0, shellingham 1.5.4
- **PSF** (5): aiohappyeyeballs 2.7.1, matplotlib 3.11.1, pypiwin32 223, pywin32 312, typing_extensions 4.16.0
- **HPND (MIT-CMU)** (1): pillow 12.3.0
- **Apache-2.0 / BSD (dual)** (1): python-dateutil 2.9.0.post0
- **mehrere (siehe Paket)** (8): aiohttp 3.14.3, cryptography 50.0.1, greenlet 3.5.5, numpy 2.4.6, packaging 26.3, regex 2026.9.3, sniffio 1.3.1, torch 2.14.0
- **MPL-2.0** (5): certifi 2026.7.22, coqui-tts 0.27.5, orjson 3.12.0, pyttsx3 2.99, tqdm 4.70.0
- **LGPL** (3): num2words 0.5.14, soxr 1.1.0, zeroconf 0.151.3
- **GPL** (4): espeakng-loader 0.2.4, mouseinfo 0.1.3, phonemizer 3.4.0, pymsgbox 2.0.1

**Wallet (Zieldatei 4.6, seit 2026-11-10):** eth-account 0.13.7 (MIT) mit eth-keys 0.8.0, eth-utils 6.0.0, eth-abi 6.0.0, eth-typing 6.0.0, eth-hash 0.8.0, hexbytes 2.0.0, eth-rlp 3.0.0, rlp 5.0.0, eth-keyfile 0.8.1, parsimonious 0.10.0 (alle MIT), pycryptodome 3.24.1 (BSD und Public Domain), ckzg 2.1.8 (Apache-2.0), bitarray 3.12.3 (PSF-2.0), toolz und cytoolz 1.2.0 (BSD-3-Clause). Sie sind in den Zählungen oben noch nicht enthalten.

„Mehrere“ heißt: das Paket nennt mehrere Lizenzen gleichzeitig (z. B. numpy mit eingebetteten Teilen unter MIT, Zlib und CC0, torch mit Apache-2.0, BSD und weiteren); die genaue Angabe steht im Paket.

## Auffälligkeiten für die Rechtsprüfung

1. **Nicht kommerzielle Modelle.** Die openWakeWord-Modelle (CC BY-NC-SA 4.0) sind seit 11.11. kein Teil mehr: Das Wake-Word „Trinity“ erkennt Trinity selbst (faster-whisper, `wake_word.engine: trinity`), `install.bat` installiert `openwakeword` nicht mehr, und `tools/make_portable.py` lässt es aus. Nur wer `wake_word.engine: openwakeword` setzt und das Paket selbst installiert, nutzt sie noch. XTTS v2 (CPML) wird nur geladen, wenn der Nutzer XTTS wählt; das Setup bietet es aber im Schritt „Sprachausgabe“ an. `qwen2.5:3b` (Qwen Research License) empfiehlt das Setup für PCs ohne passende Grafikkarte (`backend/services/hardware.py`). Für einen Verkauf müssen XTTS und `qwen2.5:3b` raus oder ersetzt werden, etwa durch ein kleines Modell unter Apache-2.0 (z. B. `qwen2.5:1.5b`; vorher dessen Lizenz prüfen).
2. **sd-turbo:** kommerzielle Nutzung nur unter der Umsatzschwelle und mit Registrierung.
3. **GPL-3.0 in der Portable-Instanz und im Setup:** espeak-ng (als DLL und fest eingebaut in sherpa-onnx 1.x für die Piper-Standardstimme), phonemizer, PyMsgBox und MouseInfo (die beiden letzten über `pyautogui`). Zu klären ist, ob die Mitlieferung neben einem nicht freien Trinity zulässig ist und was dann beiliegen muss (Lizenztext, Quellcode-Angebot).
4. **LGPL (zeroconf, soxr, num2words, dazu der ffmpeg-Build im Playwright-Browser des Setups, LGPL-2.1) und MPL-2.0 (certifi, coqui-tts, orjson, pyttsx3, tqdm):** unverändert genutzt; Lizenztexte und Quellort beilegen.
5. **Llama 3.1:** Namensnennung und Nutzungsrichtlinie gelten, sobald Trinity das Modell vorschlägt oder auf Knopfdruck lädt.
6. **Stimmaufnahme:** `electron/assets/voices/reference.wav` (und eine 153-s-Fassung) lagen seit dem 19.09. in Git. Seit dem 09.11. sind sie Nutzerdaten und nicht mehr im Repository. In der Git-Historie bleiben sie; wessen Stimme das ist und ob die Historie öffentlich war, muss der Nutzer klären.
