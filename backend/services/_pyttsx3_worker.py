"""
Isolierter Worker-Prozess für pyttsx3 (SAPI5) unter Windows.

Grund: pyttsx3s SAPI5-Treiber hat ein reales, reproduzierbares COM-
Reentrancy-Problem — ein zweiter engine.say()/runAndWait()-Zyklus im
selben Prozess (egal ob gecachte Engine, neue Engine-Instanz, oder eigener
Thread mit frischem pythoncom.CoInitialize()) kehrt sofort zurück ohne
wirklich zu sprechen. Alle drei Varianten wurden isoliert getestet und
reproduzierten den Bug. Ein komplett neuer OS-Prozess pro Aufruf umgeht das
zuverlässig (eigener, garantiert sauberer COM-Zustand) und macht die
Wiedergabe außerdem trivial unterbrechbar: `TTSService` terminiert diesen
Prozess einfach, statt versuchen zu müssen `engine.stop()` von außen
aufzurufen.

Text kommt über stdin (UTF-8) statt als Kommandozeilenargument, um
Escaping-Probleme mit Sonderzeichen/Umlauten zu vermeiden.

Anhang D.7 (2026-11-09): Optional kommt als erstes Argument JSON mit Stimme (`voice`, Teil der SAPI-Token-ID), Tempo
(`rate`, -10..10) und Tonhöhe (`pitch`, -10..10). pyttsx3 kann keine Tonhöhe (es spricht ohne SAPI-XML), deshalb
spricht der Worker dann direkt über SAPI.SpVoice mit XML — der Text wird dafür maskiert, damit nichts aus der Antwort
als Steuerbefehl gilt. Ohne Argument bleibt alles wie bisher.
"""
import json
import sys
from xml.sax.saxutils import escape

import pyttsx3


def _clamp(value, low=-10, high=10) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return 0


def speak_sapi(text: str, params: dict) -> None:
    import win32com.client

    voice = win32com.client.Dispatch("SAPI.SpVoice")
    wanted = str(params.get("voice") or "").lower()
    if wanted:
        for token in voice.GetVoices():
            if wanted in token.Id.lower():
                voice.Voice = token
                break
    voice.Rate = _clamp(params.get("rate"))
    pitch = _clamp(params.get("pitch"))
    xml = escape(text)
    if pitch:
        xml = f'<pitch absmiddle="{pitch}">{xml}</pitch>'
    voice.Speak(xml, 8)  # SVSFIsXML, synchron


def main() -> int:
    text = sys.stdin.read()
    if not text.strip():
        return 0
    params = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    if any(params.get(key) for key in ("voice", "rate", "pitch")):
        speak_sapi(text, params)
        return 0
    engine = pyttsx3.init()
    engine.say(text)
    engine.runAndWait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
