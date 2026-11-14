"""Piper-Stimmen (Anhang D.7, Nutzer-Entscheidung 2026-11-09: Piper wird Standard für Deutsch; 2026-11-12: je eine
Standardstimme für 32 Sprachen, nur Lizenzen mit kommerzieller Nutzung — CC0, CC BY, CC BY-SA, MIT; Prüfung in STATUS.md).

Die Stimmen kommen als Archiv aus den Releases von k2-fsa/sherpa-onnx (ONNX-Modell, Token-Liste, eSpeak-NG-Daten) nach
`.tts_models/piper/<id>/` (nicht in Git). Geladen wird nur bei der Installation oder auf Knopfdruck im Setup, jedes Archiv
wird gegen einen festen SHA-256 geprüft und nur innerhalb des Zielordners entpackt.

    venv\\Scripts\\python.exe -m backend.services.piper_voices de_DE-kerstin-low     (lädt eine Stimme, für install.bat)

Lizenzen: je Stimme in VOICES[...]["license"] (deutsche: CC0), sherpa-onnx Apache-2.0, eSpeak NG GPL-3.0
(siehe THIRD_PARTY_NOTICES). Die SHA-256 stammen aus dem GitHub-Release (`digest`), für Kerstin gegengeprüft.
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import sys
import tarfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = PROJECT_ROOT / ".tts_models" / "piper"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-{id}.tar.bz2"
DEFAULT_VOICE = "de_DE-kerstin-low"
VOICES = {
    "de_DE-kerstin-low": {"label": "Kerstin (weiblich)", "gender": "female", "lang": "de", "license": "CC0",
                          "size_mb": 67, "sha256": "4bfe121d5f690a3b87acecd7ae1e70b48f4589ce6ae9f45a1809e6eb19fad97b"},
    "de_DE-thorsten-medium": {"label": "Thorsten (männlich)", "gender": "male", "lang": "de", "license": "CC0",
                              "size_mb": 67, "sha256": "50487d9c95fdf2191f31d2588569381063ba1591dcd4c7d4bdd30f12b2191714"},
    "sq_AL-edon-medium": {"label": "Albanisch – edon", "lang": "sq", "license": "CC0", "size_mb": 67,
         "sha256": "2d7a3b3647a499ad40a28662edd5ff50eb8594ad7ace94a5d3525e280212bf99"},
    "eu_ES-antton-medium": {"label": "Baskisch – antton", "lang": "eu", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "94ea0b459cc883913961f164f49a63d4d419394897ca6f9755f68eeeb1b06747"},
    "zh_CN-chaowen-medium": {"label": "Chinesisch – chaowen", "lang": "zh", "license": "CC0", "size_mb": 60,
         "sha256": "1b69bdcf10bb6331c7f8a7591940febeb175c6bb86caa3802d96531f8e4ad211"},
    "da_DK-talesyntese-medium": {"label": "Dänisch – talesyntese", "lang": "da", "license": "CC0", "size_mb": 67,
         "sha256": "f2e2cbcdb2b21e76f93635b35105d07b37997ace434d7289d04b689a97c19bd0"},
    "en_GB-alba-medium": {"label": "Englisch – alba", "lang": "en", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "fcd45962906933eec4431d3688f7d74aaac8713c87c6717f91fd3b23463aa1a1"},
    "fi_FI-harri-medium": {"label": "Finnisch – harri", "lang": "fi", "license": "CC0", "size_mb": 67,
         "sha256": "a7fd608e73983c366a5e0bcd13382e6529a6749f67efc406b5a7f9021e3a8b1d"},
    "fr_FR-siwis-medium": {"label": "Französisch – siwis", "lang": "fr", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "375909aa30842b3a4efa10b1beb1d761af792960ae6873b4d53889f96c66195b"},
    "el_GR-rapunzelina-low": {"label": "Griechisch – rapunzelina", "lang": "el", "license": "CC0", "size_mb": 67,
         "sha256": "bb868070a9ba0d7220b3d7c9291a998c2f60accdb73525bd63b8751b86dd4839"},
    "is_IS-bui-medium": {"label": "Isländisch – bui", "lang": "is", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "404a4de4b2a49dafb5a9f67ccf5366ab19d97e146aab602d348d8ba39dfb89d9"},
    "it_IT-paola-medium": {"label": "Italienisch – paola", "lang": "it", "license": "CC0", "size_mb": 67,
         "sha256": "7541f75778afa164e44e34baaef63befad7698595df26a95ca944b63ef1a16b4"},
    "kk_KZ-issai-high": {"label": "Kasachisch – issai", "lang": "kk", "license": "CC BY 4.0", "size_mb": 129,
         "sha256": "6c59955f7f5e3fc50b130ced59a430eb4ef62d69155af4ce836db0dde4a42682"},
    "ca_ES-upc_ona-medium": {"label": "Katalanisch – upc ona", "lang": "ca", "license": "CC BY-SA 3.0", "size_mb": 67,
         "sha256": "b6c50f22e13cfc72ce51c496d22b987adf6704047f6d342968197b4b0b3127a5"},
    "lv_LV-aivars-medium": {"label": "Lettisch – aivars", "lang": "lv", "license": "CC0", "size_mb": 67,
         "sha256": "a0df58c9924761e201ef75d82473b90bde32c5372267e9b4c628fdd267cf2508"},
    "ne_NP-chitwan-medium": {"label": "Nepali – chitwan", "lang": "ne", "license": "CC0", "size_mb": 67,
         "sha256": "65fa157c090844bbe5b38c1c3e4321535f569fdbb526c08aaa2ad22c09d51279"},
    "nl_BE-nathalie-medium": {"label": "Niederländisch – nathalie", "lang": "nl", "license": "CC0", "size_mb": 67,
         "sha256": "c7484313abea395243e872196bc75181c07aad8120b8a61e0f6f4b3863b6a7c8"},
    "no_NO-talesyntese-medium": {"label": "Norwegisch – talesyntese", "lang": "no", "license": "CC0", "size_mb": 67,
         "sha256": "dcb7c36b7222e290cca1fd4cdecb474e7fd651dc5b0d3d42c33d416a8e62018b"},
    "fa_IR-amir-medium": {"label": "Persisch – amir", "lang": "fa", "license": "CC0", "size_mb": 67,
         "sha256": "46af65c1cdd86ec300db3998f2bf31a68d9e38da930c0655c1ff6f610e84f864"},
    "pl_PL-darkman-medium": {"label": "Polnisch – darkman", "lang": "pl", "license": "CC0", "size_mb": 67,
         "sha256": "444727aa46eb6db645a2bc88fe73868e4bd7596b7f56ca39fad5ef53c41210d4"},
    "pt_BR-cadu-medium": {"label": "Portugiesisch – cadu", "lang": "pt", "license": "CC0", "size_mb": 67,
         "sha256": "aba78157d4b89acc17ddef15a70f4b2474f4c189d4de6035002ac7fec9d5d303"},
    "ro_RO-mihai-medium": {"label": "Rumänisch – mihai", "lang": "ro", "license": "CC0", "size_mb": 67,
         "sha256": "cfbee3cdc25cf063339f69e189f4d93cc3be6610d267567537323ced3cf87f4d"},
    "ru_RU-denis-medium": {"label": "Russisch – denis", "lang": "ru", "license": "CC0", "size_mb": 67,
         "sha256": "efa4c18e0b5e32b81d1b6df36b9d312831e5d545200e27848ef926a4cd930300"},
    "sv_SE-alma-medium": {"label": "Schwedisch – alma", "lang": "sv", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "4ab8212595575e52595bc95c37d0b4f79450c0f00b63496346cdc5941d913edc"},
    "sk_SK-lili-medium": {"label": "Slowakisch – lili", "lang": "sk", "license": "CC0", "size_mb": 67,
         "sha256": "a00dfbca5d34733862a59d9e309f4e94a92fccc9337c2b124de9a241b604fc0d"},
    "sl_SI-artur-medium": {"label": "Slowenisch – artur", "lang": "sl", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "df805f31c4513864edebf7e287cf0b54d72788fc661ed73f88dc4e5aabc5efd5"},
    "es_ES-davefx-medium": {"label": "Spanisch – davefx", "lang": "es", "license": "CC0", "size_mb": 67,
         "sha256": "a3f6beb54a9cb893279f72978a22f807a4d9fc9c7848157b524d5cc7b7f58b22"},
    "cs_CZ-jirka-medium": {"label": "Tschechisch – jirka", "lang": "cs", "license": "CC0", "size_mb": 67,
         "sha256": "321aafd83dd89b3d5b2c36c5898e0710d4f472f3c191cb7f73901a89b7f8539f"},
    "uk_UA-ukrainian_tts-medium": {"label": "Ukrainisch – ukrainian tts", "lang": "uk", "license": "CC0", "size_mb": 80,
         "sha256": "92be6ff21ebb1cbcc0c71121a6437db8d060cee5785287aaa6a19a2548f59c03"},
    "hu_HU-anna-medium": {"label": "Ungarisch – anna", "lang": "hu", "license": "CC0", "size_mb": 67,
         "sha256": "c67b13e57b71eca19098fe499afc35ebce8f63a0b524017c786af2025821216a"},
    "ur_PK-fasih-medium": {"label": "Urdu – fasih", "lang": "ur", "license": "MIT", "size_mb": 67,
         "sha256": "de64e03109f3c896b7cf910db6d9ffd2703e3d665580d9a19bedbf3e0760d0e4"},
    "vi_VN-vais1000-medium": {"label": "Vietnamesisch – vais1000", "lang": "vi", "license": "CC BY 4.0", "size_mb": 67,
         "sha256": "fa1367710767d36ed5cf13b4a449e20c35ffd12791c2e47c2e64142bfa55551a"},
    "cy_GB-bu_tts-medium": {"label": "Walisisch – bu tts", "lang": "cy", "license": "CC BY 4.0", "size_mb": 80,
         "sha256": "09e5fd87e68ff28ffa9fbfd58a0e307acb6a45c572db1d4c06ed98f01ff5fe6a"},
}


def folder(voice: str) -> Path:
    return MODEL_DIR / voice


def files(voice: str) -> dict[str, Path]:
    base = folder(voice)
    return {"model": base / f"{voice}.onnx", "tokens": base / "tokens.txt", "data_dir": base / "espeak-ng-data"}


def installed(voice: str) -> bool:
    return voice in VOICES and all(path.exists() for path in files(voice).values())


def catalog(lang: str | None = "de") -> list[dict]:
    """Stimmen einer Sprache (Standard Deutsch, wie im Setup), `None` = alle."""
    return [{"id": key, "label": v["label"], "gender": v.get("gender", ""), "lang": v["lang"], "license": v["license"],
             "size_mb": v["size_mb"], "installed": installed(key)}
            for key, v in VOICES.items() if lang is None or v["lang"] == lang]


def voice_for(lang: str | None) -> str | None:
    """Standardstimme einer Sprache (Deutsch: Kerstin) oder None, wenn es keine mit passender Lizenz gibt."""
    if lang == "de":
        return DEFAULT_VOICE
    return next((key for key, v in VOICES.items() if v["lang"] == lang), None)


def _extract(archive: Path, voice: str) -> None:
    """Nur `vits-piper-<id>/…` und nur reguläre Dateien/Ordner — nichts außerhalb des Zielordners."""
    prefix = f"vits-piper-{voice}/"
    target = folder(voice)
    staging = target.with_name(target.name + ".neu")
    shutil.rmtree(staging, ignore_errors=True)
    with tarfile.open(archive, "r:bz2") as tar:
        for member in tar.getmembers():
            if not member.name.startswith(prefix) or not (member.isfile() or member.isdir()):
                continue
            relative = Path(member.name[len(prefix):])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"unsicherer Pfad im Archiv: {member.name}")
            if member.isdir() or not relative.parts:
                (staging / relative).mkdir(parents=True, exist_ok=True)
                continue
            (staging / relative).parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, open(staging / relative, "wb") as dest:
                shutil.copyfileobj(source, dest)
    shutil.rmtree(target, ignore_errors=True)
    staging.replace(target)


def download(voice: str, progress=lambda fraction: None, get=requests.get) -> tuple[bool, str]:
    """Lädt eine Stimme. Gibt (ok, Meldung) zurück, nie eine Ausnahme (Regel 4)."""
    if voice not in VOICES:
        return False, "Diese Stimme kennt Trinity nicht."
    if installed(voice):
        return True, f"{VOICES[voice]['label']} ist schon da."
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    archive = MODEL_DIR / f"{voice}.tar.bz2.part"
    try:
        digest = hashlib.sha256()
        with get(RELEASE.format(id=voice), stream=True, timeout=(10, 60)) as response:
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            done, shown = 0, -1
            with open(archive, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    handle.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    percent = int(done * 100 / total) if total else 0
                    if percent != shown:
                        shown = percent
                        progress(percent / 100)
        if digest.hexdigest() != VOICES[voice]["sha256"]:
            return False, "Die geladene Stimme ist beschädigt oder verändert — ich habe sie verworfen. Versuch es noch einmal."
        _extract(archive, voice)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Piper-Stimme %s: Laden fehlgeschlagen: %s", voice, exc)
        return False, "Die Stimme ließ sich nicht laden. Prüfe die Internetverbindung und versuch es noch einmal."
    finally:
        archive.unlink(missing_ok=True)
    return (True, f"{VOICES[voice]['label']} ist geladen.") if installed(voice) else (
        False, "Die Stimme ist unvollständig — bitte noch einmal laden.")


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_VOICE
    ok, message = download(wanted, lambda f: print(f"\r   {int(f * 100):3d} %", end="", flush=True))
    print()
    print(f"   {message}")
    sys.exit(0 if ok else 1)
