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
"""
import sys

import pyttsx3


def main() -> int:
    text = sys.stdin.read()
    if not text.strip():
        return 0
    engine = pyttsx3.init()
    engine.say(text)
    engine.runAndWait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
