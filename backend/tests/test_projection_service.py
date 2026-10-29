"""ProjectionService (Builder Projection System, 2026-10-29): Vorbereitung je Inhaltstyp, Warteschlange,
Builder-Knoten, Dienst-Statistik."""
from __future__ import annotations

import base64
import json
import re
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.services import projection_service as ps
from backend.services import self_optimize, token_log
from backend.services.projection_service import ProjectionService, parse_dot, problem_text, sniff_image

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def fake_dns(mapping):
    """socket.getaddrinfo-Ersatz: Name -> IP (fehlt der Name: nicht auflösbar)."""
    def resolve(host, *_args, **_kwargs):
        if host not in mapping:
            raise OSError("nicht auflösbar")
        return [(2, 1, 6, "", (mapping[host], 0))]
    return resolve
GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 24


class Recorder:
    def __init__(self):
        self.messages = []

    def __call__(self, message):
        self.messages.append(message)
        return True

    def of(self, kind):
        return [m for m in self.messages if m.get("type") == kind]


def make(settings=None, vault=None, **kwargs):
    sent = Recorder()
    service = ProjectionService(settings or {}, send_fn=sent, has_display_fn=lambda: True,
                                vault_path_fn=(lambda: vault), **kwargs)
    return service, sent


# ----------------------------------------------------------------------------
# Nachricht + Grundverhalten
# ----------------------------------------------------------------------------
def test_project_sends_the_documented_message_and_logs_it():
    service, sent = make()
    spec = {"mark": "bar", "data": {"values": [{"a": 1}]}}
    message = service.project("chart", spec, title="Umsatz Q3 2026", caption="Daten aus deiner Notiz")
    assert message["type"] == "projection" and message["content_type"] == "chart"
    assert message["data"]["mark"] == "bar" and message["title"] == "Umsatz Q3 2026"
    assert message["caption"] == "Daten aus deiner Notiz"
    assert re.fullmatch(r"[0-9a-f]{32}", message["projection_id"])
    assert datetime.fromisoformat(message["timestamp"]).tzinfo is not None
    assert sent.of("projection") == [message]
    assert sent.of("projection_queue")[-1]["current"] == message["projection_id"]
    logged = [e for e in json.loads(Path(self_optimize.INTERACTIONS_PATH).read_text(encoding="utf-8"))
              if e.get("type") == "projection"]
    assert logged[-1]["content_type"] == "chart" and logged[-1]["queued"] is False


def test_unknown_type_disabled_service_and_broken_content_return_none():
    service, sent = make()
    assert service.project("hologramm", "x") is None and service.last_error == "unknown_type"
    assert service.project("chart", {"data": {"values": []}}) is None and service.last_error == "invalid_chart"
    off, _ = make({"projection": {"enabled": False}})
    assert off.project("markdown", "# Hallo") is None and off.last_error == "disabled"
    assert sent.messages == []


def test_display_connected_never_raises():
    service = ProjectionService({}, has_display_fn=MagicMock(side_effect=RuntimeError("weg")))
    assert service.display_connected() is False
    assert ProjectionService({}).display_connected() is False


def test_problem_text_has_german_and_english():
    assert "ausgeschaltet" in problem_text("disabled")
    assert "turned off" in problem_text("disabled", english=True)
    assert problem_text("irgendwas") == "Das konnte ich gerade nicht aufs Display bringen."


# ----------------------------------------------------------------------------
# Inhaltstypen
# ----------------------------------------------------------------------------
def test_image_from_bytes_file_data_url_and_base64(tmp_path):
    service, _ = make()
    assert service.project("image", PNG)["data"].startswith("data:image/png;base64,")
    picture = tmp_path / "foto.jpg"
    picture.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 40)
    assert service.project("image", str(picture))["data"].startswith("data:image/jpeg;base64,")
    data_url = "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert service.project("image", data_url)["data"] == data_url
    assert service.project("image", base64.b64encode(PNG * 10).decode())["data"].startswith("data:image/png")


def test_image_rejects_non_images_and_sanitizes_svg(tmp_path):
    service, _ = make()
    fake = tmp_path / "bild.png"
    fake.write_bytes(b"MZ\x90\x00 eigentlich eine exe")
    assert service.project("image", str(fake)) is None and service.last_error == "not_an_image"
    svg = tmp_path / "zeichnung.svg"
    svg.write_text('<svg><script>alert(1)</script><rect width="2" height="2"/></svg>', encoding="utf-8")
    shown = service.project("image", str(svg))
    decoded = base64.b64decode(shown["data"].split(",", 1)[1]).decode()
    assert shown["data"].startswith("data:image/svg+xml;base64,") and "script" not in decoded
    assert service.project("image", str(tmp_path / "fehlt.png")) is None and service.last_error == "not_found"


def test_image_too_large(tmp_path):
    service, _ = make({"projection": {"max_file_mb": 0.00001}})
    big = tmp_path / "gross.png"
    big.write_bytes(PNG * 10)
    assert service.project("image", str(big)) is None and service.last_error == "too_large"
    encoded = base64.b64encode(PNG * 10).decode()
    assert service.project("image", encoded) is None and service.last_error == "too_large"
    assert service.project("image", "data:image/png;base64," + encoded) is None
    assert service.project("model_3d", base64.b64encode(GLB * 20).decode()) is None and service.last_error == "too_large"


def test_sniff_image():
    assert sniff_image(PNG) == "image/png"
    assert sniff_image(b"GIF89a....") == "image/gif"
    assert sniff_image(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff_image(b"  <svg xmlns='x'></svg>") == "image/svg+xml"
    assert sniff_image(b"%PDF-1.7") is None


def test_screenshot_via_capture_function_only_for_public_urls(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns({"heise.de": "193.99.144.85", "example.org": "93.184.215.14"}))
    calls = []
    service, _ = make(screenshot_fn=lambda url: calls.append(url) or PNG)
    shown = service.project("screenshot", "heise.de")
    assert calls == ["https://heise.de"] and shown["data"]["url"] == "https://heise.de"
    assert shown["data"]["image"].startswith("data:image/png;base64,")
    assert service.project("screenshot", "http://localhost:8080/") is None and service.last_error == "not_allowed"
    assert service.project("screenshot", "http://192.168.0.1/") is None
    offline, _ = make({"projection": {"online_lookups": False}}, screenshot_fn=lambda url: PNG)
    assert offline.project("screenshot", "https://example.org") is None and offline.last_error == "offline"


def test_model_3d_glb_gltf_and_sketchfab(tmp_path):
    service, _ = make()
    model = tmp_path / "auto.glb"
    model.write_bytes(GLB)
    shown = service.project("model_3d", str(model))
    assert shown["data"]["format"] == "glb" and base64.b64decode(shown["data"]["data"]) == GLB
    broken = tmp_path / "kaputt.glb"
    broken.write_bytes(b"kein modell")
    assert service.project("model_3d", str(broken)) is None and service.last_error == "invalid_model"
    external = tmp_path / "szene.gltf"
    external.write_text(json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "szene.bin"}]}), encoding="utf-8")
    assert service.project("model_3d", str(external)) is None and service.last_error == "gltf_external"
    embedded = tmp_path / "klein.gltf"
    embedded.write_text(json.dumps({"asset": {"version": "2.0"},
                                    "buffers": [{"uri": "data:application/octet-stream;base64,AAAA"}]}), encoding="utf-8")
    assert service.project("model_3d", str(embedded))["data"]["format"] == "gltf"
    uid = "a" * 32
    ok = service.project("model_3d", {"embed_url": f"https://sketchfab.com/models/{uid}/embed?autostart=1",
                                      "name": "Elefant", "author": "x"})
    assert ok["data"]["embed_url"].startswith("https://sketchfab.com/models/")
    assert service.project("model_3d", {"embed_url": "https://evil.example/embed"}) is None


def test_find_sketchfab_model(monkeypatch):
    response = MagicMock()
    response.json.return_value = {"results": [
        {"uid": "kaputt"}, {"uid": "b" * 32, "isAgeRestricted": True},
        {"uid": "c" * 32, "name": "Elefant", "user": {"displayName": "Anna"}, "license": {"label": "CC BY"}},
    ]}
    get = MagicMock(return_value=response)
    monkeypatch.setattr(ps.requests, "get", get)
    service, _ = make()
    found = service.find_sketchfab_model("Elefant")
    assert found["embed_url"].startswith(f"https://sketchfab.com/models/{'c' * 32}/embed")
    assert found["author"] == "Anna" and found["license"] == "CC BY"
    assert get.call_args.kwargs["params"]["q"] == "Elefant"
    response.json.return_value = {"results": []}
    assert service.find_sketchfab_model("Nichts") is None and service.last_error == "not_found"


def test_sketch_is_sanitized(tmp_path):
    service, _ = make()
    shown = service.project("sketch", '<svg><rect onclick="x()" width="1" height="1"/></svg>')
    assert "onclick" not in shown["data"] and "<rect" in shown["data"]
    assert service.project("sketch", "kein svg") is None
    file = tmp_path / "skizze.svg"
    file.write_text("<svg><circle r='3'/></svg>", encoding="utf-8")
    assert "<circle" in service.project("sketch", str(file))["data"]


def test_map_from_coordinates_and_place_name():
    geocode = MagicMock(return_value={"name": "Bamberg", "country": "Deutschland", "latitude": 49.89,
                                      "longitude": 10.89})
    service, _ = make(geocode_fn=geocode)
    shown = service.project("map", {"lat": 52.52, "lon": 13.4, "zoom": 30, "label": "Berlin"})
    assert shown["data"]["zoom"] == 18 and shown["data"]["tiles"]["url"].startswith("https://tile.openstreetmap.org/")
    assert shown["data"]["tiles"]["dark_filter"] is True
    placed = service.project("map", "Bamberg")
    assert placed["data"]["label"] == "Bamberg, Deutschland" and placed["data"]["lat"] == 49.89
    assert service.project("map", {"lat": 120, "lon": 0}) is None and service.last_error == "invalid_map"
    geocode.return_value = None
    assert service.project("map", "Nirgendwo") is None and service.last_error == "unknown_place"
    stadia, _ = make({"projection": {"stadia_api_key": "abc"}})
    assert "stadiamaps.com" in stadia.project("map", {"lat": 1, "lon": 2})["data"]["tiles"]["url"]
    assert ProjectionService({}).project("map", "Bamberg") is None    # kein Geocoder


def test_code_graph_from_dot_json_and_pairs():
    service, _ = make()
    dot = 'digraph G { rankdir=LR; main -> orchestrator -> "model router"; orchestrator [label="Orchestrator"]; }'
    shown = service.project("code_graph", dot)
    labels = {n["id"]: n["label"] for n in shown["data"]["nodes"]}
    assert labels["orchestrator"] == "Orchestrator" and "model router" in labels
    assert shown["data"]["edges"] == [{"from": "main", "to": "orchestrator"},
                                      {"from": "orchestrator", "to": "model router"}]
    assert service.project("code_graph", json.dumps({"edges": [{"from": "a", "to": "b"}]}))["data"]["nodes"][0]["id"] == "a"
    assert service.project("code_graph", [("x", "y")])["data"]["edges"] == [{"from": "x", "to": "y"}]
    assert service.project("code_graph", "kein graph") is None
    assert parse_dot("a -- b") == {"nodes": [{"id": "a", "label": "a"}, {"id": "b", "label": "b"}],
                                   "edges": [{"from": "a", "to": "b"}]}


def test_markdown_text_and_files(tmp_path):
    service, _ = make()
    assert service.project("markdown", "# Plan\n\n- a")["data"] == "# Plan\n\n- a"
    assert service.project("markdown", "   ") is None and service.last_error == "empty"
    note = tmp_path / "notiz.md"
    note.write_text("# Notiz\nInhalt", encoding="utf-8")
    assert service.file_markdown(note) == "# Notiz\nInhalt"
    code = tmp_path / "skript.py"
    code.write_text("print('hi')\n", encoding="utf-8")
    assert service.file_markdown(code).startswith("# skript.py\n\n```python\nprint('hi')")


def test_markdown_text_is_never_read_as_a_file_path(tmp_path, monkeypatch):
    """Sicherheitsprüfung 2026-10-29: antwortet das Modell nur „config/settings.json“, darf „zeig das auf dem
    Bildschirm“ nicht die Datei mit den Schlüsseln zeigen."""
    monkeypatch.setattr(ps, "PROJECT_ROOT", tmp_path)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text('{"api_key": "geheim"}', encoding="utf-8")
    service, _ = make()
    assert service.project("markdown", "config/settings.json")["data"] == "config/settings.json"
    assert service.project("markdown", str(tmp_path / "config" / "settings.json"))["data"].endswith("settings.json")


def test_network_paths_are_never_opened(tmp_path):
    service, _ = make()
    for unc in ("\\\\angreifer\\share\\bild.png", "//angreifer/share/bild.png", "file://angreifer/share/bild.png",
                "\\/angreifer/share/bild.png", "/\\angreifer\\share\\bild.png", "\\??\\UNC\\angreifer\\share\\bild.png",
                "\\\\?\\UNC\\angreifer\\share\\bild.png", "file:///%5C%5Cangreifer%5Cshare%5Cbild.png"):
        assert service.resolve_file(unc, ps.IMAGE_TYPES) is None and service.last_error == "not_allowed", unc
        assert service.project("image", unc) is None
    picture = tmp_path / "foto.png"
    picture.write_bytes(PNG)
    assert service.resolve_file(picture.as_uri(), ps.IMAGE_TYPES) == picture.resolve()       # file:///C:/… bleibt
    vault = tmp_path / "vault"
    vault.mkdir()
    in_vault, _ = make(vault=vault)
    for rel in ("//angreifer/share/x.md", "\\/angreifer/share/x.md", "C:/Windows/win.ini"):
        assert in_vault.project_node(f"vault:{rel}", "note") is None and in_vault.last_error == "not_allowed"


def test_images_are_never_fetched_from_an_address():
    service, _ = make()
    assert service.project("image", "https://example.org/bild.png") is None and service.last_error == "not_allowed"
    assert service.project("image", "http://192.168.178.1/bild.png") is None


def test_public_target_checks_the_resolved_address(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns({"oeffentlich.de": "93.184.215.14", "rebind.example": "127.0.0.1",
                                                            "router.example": "192.168.178.1"}))
    assert ps.public_target("https://oeffentlich.de/x") is True
    assert ps.public_target("https://rebind.example/") is False      # Name zeigt auf den eigenen Rechner
    assert ps.public_target("http://router.example/") is False       # Name zeigt ins Heimnetz
    assert ps.public_target("https://gibtsnicht.example/") is False   # nicht auflösbar
    assert ps.public_target("http://127.0.0.1:8080/") is False and ps.public_target("ftp://x.de/") is False


def test_screenshot_browser_blocks_private_requests_and_redirects(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns({"seite.de": "93.184.215.14", "cdn.de": "151.101.1.1",
                                                            "intern.example": "10.0.0.5"}))
    created = []

    class FakeBrowser:
        final_url = "https://seite.de/"

        def __init__(self, headless=True, timeout_ms=0, request_filter=None, proxy_server=None):
            self.request_filter = request_filter
            self.proxy_server = proxy_server
            self.last_error = None
            created.append(self)

        def navigate(self, url):
            return True

        def current_url(self):
            return FakeBrowser.final_url

        def screenshot(self):
            return PNG

        def close(self):
            pass

    import backend.services.web_browser_service as wbs

    monkeypatch.setattr(wbs, "WebBrowserService", FakeBrowser)
    service, _ = make()
    assert service.capture_screenshot("https://seite.de/") == PNG
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+", created[-1].proxy_server)   # alle Verbindungen über den Proxy
    allowed = created[-1].request_filter
    assert allowed("https://seite.de/bild.png") and allowed("https://cdn.de/app.js") and allowed("data:image/png;base64,x")
    assert not allowed("http://192.168.178.1/login") and not allowed("http://intern.example/")
    assert not allowed("http://localhost:8765/") and not allowed("file:///C:/Windows/win.ini")
    FakeBrowser.final_url = "http://intern.example/admin"           # Weiterleitung ins Heimnetz
    assert service.capture_screenshot("https://seite.de/") is None and service.last_error == "not_allowed"



def test_video_urls_and_files(tmp_path):
    service, _ = make()
    assert service.project("video", "https://example.org/clip.mp4")["data"] == {
        "src": "https://example.org/clip.mp4", "kind": "url"}
    assert service.project("video", "https://example.org/seite.html") is None and service.last_error == "not_a_video"
    clip = tmp_path / "clip.webm"
    clip.write_bytes(b"\x1aE\xdf\xa3 video")
    shown = service.project("video", str(clip))
    assert shown["data"]["src"].startswith("file:///") and shown["data"]["kind"] == "file"


# ----------------------------------------------------------------------------
# Warteschlange
# ----------------------------------------------------------------------------
def test_queue_shows_first_item_immediately_then_queues():
    service, sent = make()
    first = service.queue_projection("markdown", "eins", title="Eins")
    second = service.queue_projection("markdown", "zwei", title="Zwei")
    third = service.queue_projection("markdown", "drei", title="Drei")
    assert service.current() == first and [m["projection_id"] for m in sent.of("projection")] == [first["projection_id"]]
    queue = service.get_queue()
    assert [item["title"] for item in queue] == ["Zwei", "Drei"] and "data" not in queue[0]
    assert service.next() == second and [i["title"] for i in service.get_queue()] == ["Drei"]
    assert service.show(third["projection_id"]) == third and service.get_queue() == []
    assert service.next() is None and service.current() == third
    service.shutdown()


def test_queue_remove_and_clear():
    service, sent = make()
    service.project("markdown", "aktuell")
    queued = service.queue_projection("markdown", "später")
    assert service.remove(queued["projection_id"]) is True and service.get_queue() == []
    assert service.remove("gibt-es-nicht") is False
    service.queue_projection("markdown", "noch einer")
    service.clear()
    assert service.current() is None and service.get_queue() == []
    assert sent.of("projection_clear") and sent.of("projection_queue")[-1]["items"] == []
    assert service.snapshot_messages() == [{"type": "projection_queue", "items": [], "current": None,
                                            "advance_seconds": 30.0}]


def test_queue_advances_automatically():
    service, sent = make({"projection": {"queue_advance_seconds": 0.05}})
    service.MIN_ADVANCE_SECONDS = 0.01
    service.project("markdown", "eins")
    second = service.queue_projection("markdown", "zwei")
    timer = service._timer
    assert timer is not None and timer.name == "projection-advance" and timer.daemon
    deadline = time.monotonic() + 3
    while service.current() != second and time.monotonic() < deadline:
        time.sleep(0.02)
    assert service.current() == second and service.get_queue() == []
    assert service.snapshot_messages()[0] == second


def test_queue_does_not_advance_when_disabled():
    service, _ = make({"projection": {"queue_advance_seconds": 0}})
    service.project("markdown", "eins")
    service.queue_projection("markdown", "zwei")
    assert service._timer is None


# ----------------------------------------------------------------------------
# Builder-Knoten
# ----------------------------------------------------------------------------
def test_project_node_vault_note_folder_and_root(tmp_path):
    vault = tmp_path / "vault"
    (vault / "Projekte").mkdir(parents=True)
    (vault / "Projekte" / "trinity.md").write_text("# Trinity\nPlan", encoding="utf-8")
    service, _ = make(vault=vault)
    note = service.project_node("vault:Projekte/trinity.md", "note")
    assert note["content_type"] == "markdown" and note["data"].startswith("# Trinity")
    folder = service.project_node("vault:Projekte", "folder")
    assert "- trinity" in folder["data"]
    root = service.project_node("vault_root", "folder")
    assert "**Projekte/** — 1 Notiz" in root["data"]
    assert service.project_node("vault:../geheim.md", "note") is None and service.last_error == "not_allowed"


def test_project_node_never_shows_keys_or_files_outside(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "settings.json").write_text('{"api_key": "geheim"}', encoding="utf-8")
    outside = tmp_path / "outside.md"
    outside.write_text("draußen", encoding="utf-8")
    service, sent = make(vault=vault)
    assert service.project_node("", "file", "settings.json") is None and service.last_error == "not_allowed"
    assert service.project_node("", "file", str(outside)) is None and service.last_error == "not_allowed"
    assert service.project_node("", "file", "../outside.md") is None
    assert service.project_node("", "file", ".git/config") is None
    assert not sent.of("projection")


def test_project_node_python_file_shows_source_and_queues_dependencies(tmp_path):
    service, sent = make(vault=tmp_path)
    shown = service.project_node("file:backend/services/sketch_service.py", "file", "backend/services/sketch_service.py")
    assert shown["content_type"] == "markdown" and "```python" in shown["data"]
    assert shown["caption"] == "backend/services/sketch_service.py"
    queued = service.get_queue()
    assert queued and queued[0]["content_type"] == "code_graph"
    graph = ps.python_dependencies(ps.PROJECT_ROOT / "backend" / "services" / "sketch_service.py")
    ids = {n["id"] for n in graph["nodes"]}
    assert "backend.services.data_gate" in ids                      # was sie importiert
    assert "backend.services.projection_service" in ids              # wer sie importiert
    service.shutdown()


def test_project_node_service_stats_from_logs(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    Path(token_log.TOKENS_PATH).write_text(json.dumps([
        {"timestamp": now, "source": "ollama-qwen2.5:7b", "model": "qwen2.5:7b"},
        {"timestamp": now, "source": "ollama-qwen2.5:7b", "model": "qwen2.5:7b"},
        {"timestamp": now, "source": "cloud-groq", "model": "openai/gpt-oss-120b"},
        {"timestamp": "2020-01-01T10:00:00+00:00", "source": "ollama-qwen2.5:7b"},
    ]), encoding="utf-8")
    self_optimize.log_event("state_transition", state="speaking")
    from backend.services import logger as trinity_logger

    monkeypatch.setattr(trinity_logger, "LOG_DIR", tmp_path)
    today = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (tmp_path / "trinity.log").write_text(
        f"{today},001 [WARNING] trinity.tts_service: Stimme fehlt\n{today},002 [INFO] trinity.tts_service: ok\n",
        encoding="utf-8")
    service, _ = make()
    model = service.project_node("qwen2.5:7b", "model", label="qwen2.5:7b")
    assert model["content_type"] == "chart" and model["caption"].startswith("2 Aufrufe heute")
    assert sum(r["value"] for r in model["data"]["data"]["values"]) == 2
    local = service.project_node("local_llm_service", "service", label="LocalLLMService")
    assert local["caption"].startswith("2 Aufrufe heute")
    tts = service.project_node("tts_service", "service", label="TTSService")
    assert tts["caption"].startswith("1 Aufrufe heute") and "Stimme fehlt" in tts["caption"]
    assert tts["title"] == "TTSService — Aufrufe heute"
    unknown = service.project_node("telegram_service", "service")
    assert "keine Fehler heute" in unknown["caption"]


def test_resolve_file_searches_outputs_and_restricted_roots(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "PROJECT_ROOT", tmp_path)
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs" / "bild.png").write_bytes(PNG)
    service, _ = make()
    assert service.resolve_file("bild.png", ps.IMAGE_TYPES) == (tmp_path / "outputs" / "bild.png").resolve()
    assert service.resolve_file("bild.png", ps.IMAGE_TYPES, restricted=True) is None   # nur Wurzel, keine Suche
    assert service.resolve_file("outputs/bild.png", ps.IMAGE_TYPES, restricted=True) is not None
    assert service.resolve_file("", ps.IMAGE_TYPES) is None
