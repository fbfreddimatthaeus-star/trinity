# Eigene Stimme für Trinity (XTTS-Klon) — Block C2

Lege hier eine Datei namens **`reference.wav`** ab, um Trinity mit deiner eigenen (oder einer anderen) Stimme sprechen zu lassen. `TTSService` erkennt sie automatisch beim nächsten Backend-Start — kein Eintrag in `config/settings.json` nötig (ein dort explizit gesetzter `tts.speaker_wav` hat trotzdem Vorrang, falls du eine andere Datei an einem anderen Ort nutzen willst).

**Voraussetzung:** `tts.engine` muss auf `"xtts"` stehen (siehe README.md Schritt 6) — mit `"pyttsx3"` (aktueller Standard auf dieser Maschine) hat Stimm-Klonen keine Wirkung, da dann gar nicht XTTS läuft.

## Anforderungen an die Aufnahme

| Kriterium | Empfehlung | Warum |
|---|---|---|
| Länge | 6–30 Sekunden | Kürzer: zu wenig Material für XTTS. Länger: kein zusätzlicher Nutzen, nur längere Ladezeit |
| Format | `.wav` | Andere Formate (mp3, m4a) vorher umwandeln, z.B. mit `ffmpeg -i input.mp3 reference.wav` |
| Abtastrate | 22.05 kHz oder 24 kHz, mono | XTTS resampled zwar automatisch, ein sauberes Ausgangsformat vermeidet aber unnötige Qualitätsverluste |
| Hintergrundgeräusch | Keins | Lüfter, Musik, Echo, andere Stimmen im Hintergrund verschlechtern das Ergebnis spürbar — ruhiger Raum, nah am Mikrofon |
| Inhalt | Zusammenhängend gesprochen, normale Sprechgeschwindigkeit | Kein Vorlesen mit künstlicher Betonung, kein Singen, keine Flüsterstimme |
| Sprache der Aufnahme | Egal (XTTS ist mehrsprachig) | `tts.language` in `settings.json` steuert die SPRACHE der Ausgabe, unabhängig von der Sprache der Referenzaufnahme |

## So nimmst du sie auf

1. Windows-eigener **Sprachrekorder** (Start-Menü → "Sprachrekorder") oder Audacity — Hauptsache am Ende eine `.wav`-Datei.
2. Einen beliebigen Text natürlich vorlesen, 10-20 Sekunden reichen völlig (z.B. ein paar Sätze aus einem Buch oder frei gesprochen).
3. Datei als `reference.wav` genau in diesen Ordner (`electron/assets/voices/`) legen.
4. Backend neu starten (`python -m backend.run_supervised` neu ausführen).
5. Testen: eine beliebige Chat-Nachricht schicken/sprechen — die Antwort sollte jetzt in der geklonten Stimme statt der Standardstimme "Ana Florence" kommen.

## Ohne eigene Aufnahme

Kein Fehler, kein Absturz — liegt hier keine `reference.wav`, nutzt XTTS einfach die eingebaute Standardstimme (`tts.speaker`, Standard `"Ana Florence"`). Diese Datei ist rein optional.
