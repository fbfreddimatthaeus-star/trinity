"""Kontakte nach Zieldatei Anhang E.2 (2026-11-14): Personen als Vault-Notizen in ``Kontakte/<slug>.md``.

Person, Trinity-Identität und Endpunkt sind getrennte Objekte. Ein Kontakt verweist nur auf Geräte-IDs aus
Trinity Connect (11.5, Endpunkte) und bekommt dadurch keine Rechte. Fremde Trinity-Identitäten sind GEPLANT.
Der Zugriff steht fest auf "keiner": das Berechtigungsmodell gehört zum Sicherheitskern (Regel ⑦) und wird hier
nicht gebaut. Kontakte stehen nicht in ``memory_recall.SOURCES`` und fließen deshalb nie in den Gesprächskontext.
"""
from __future__ import annotations

import base64
import binascii
import os
import re
from pathlib import Path

import yaml

from backend.services.memory_service import _slugify

CONTACTS_DIR = "Kontakte"
IMAGES_DIR = "Bilder"
CATEGORIES = ("Freunde", "Familie", "Arbeitskollegen")
ACCESS = "keiner"
MAX_NAME = 80
MAX_CATEGORY = 40
MAX_CONTEXT = 2000
MAX_ENDPOINTS = 20
MAX_IMAGE_BYTES = 300_000

_ENDPOINT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.DOTALL)
_DATA_URL_RE = re.compile(r"^data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\s]+)$")
_MIME_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
_EXT_MIME = {ext: mime for mime, ext in _MIME_EXT.items()}


def _root(vault, create: bool = False) -> Path | None:
    if not vault or not Path(vault).is_dir():
        return None
    root = Path(vault) / CONTACTS_DIR
    if create:
        root.mkdir(exist_ok=True)
    return root if root.is_dir() else None


def _note_path(root: Path, slug) -> Path | None:
    """Nur Dateien direkt in Kontakte/ (kein Pfad-Ausbruch), auch von Hand angelegte mit Leerzeichen im Namen."""
    if not isinstance(slug, str) or not slug or len(slug) > 120 or slug.startswith(".") or re.search(r'[/\\:*?"<>|]', slug):
        return None
    path = root / f"{slug}.md"
    return path if path.resolve().parent == root.resolve() else None


def _split(text: str) -> tuple[dict, str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, text
    return (meta if isinstance(meta, dict) else {}), match.group(2)


def _image_path(root: Path, value) -> Path | None:
    if not isinstance(value, str):
        return None
    parts = Path(value).parts
    if len(parts) != 2 or parts[0] != IMAGES_DIR or Path(value).suffix.lstrip(".") not in _EXT_MIME:
        return None
    path = root / value
    return path if path.resolve().parent == (root / IMAGES_DIR).resolve() else None


def _image_data_url(root: Path, value) -> str | None:
    path = _image_path(root, value)
    if path is None or not path.is_file() or path.stat().st_size > MAX_IMAGE_BYTES:
        return None
    mime = _EXT_MIME[path.suffix.lstrip(".")]
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _endpoints(value) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and _ENDPOINT_RE.match(item) and item not in out:
            out.append(item)
    return out[:MAX_ENDPOINTS]


def _read(root: Path, path: Path) -> dict:
    meta, body = _split(path.read_text(encoding="utf-8"))
    return {
        "slug": path.stem,
        "name": str(meta.get("name") or path.stem)[:MAX_NAME],
        "category": str(meta.get("kategorie") or "")[:MAX_CATEGORY],
        "context": body.strip()[:MAX_CONTEXT],
        "endpoints": _endpoints(meta.get("endpunkte")),
        "image": _image_data_url(root, meta.get("bild")),
        "access": ACCESS,
        "trinity_identity": None,  # GEPLANT: gegenseitige Bestätigung, prüfbare Identität, Verschlüsselung
    }


def list_contacts(vault) -> list[dict]:
    root = _root(vault)
    if root is None:
        return []
    contacts = []
    for path in sorted(root.glob("*.md")):
        try:
            contacts.append(_read(root, path))
        except (OSError, UnicodeDecodeError):
            continue
    return sorted(contacts, key=lambda c: c["name"].casefold())


def _decode_image(value: str) -> tuple[bytes, str] | None:
    match = _DATA_URL_RE.match(value)
    if not match:
        return None
    try:
        raw = base64.b64decode(re.sub(r"\s", "", match.group(2)), validate=True)
    except (binascii.Error, ValueError):
        return None
    mime = match.group(1)
    magic_ok = {
        "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": raw.startswith(b"\xff\xd8\xff"),
        "image/webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP",
    }[mime]
    if not raw or len(raw) > MAX_IMAGE_BYTES or not magic_ok:
        return None
    return raw, _MIME_EXT[mime]


def _remove_images(root: Path, slug: str) -> None:
    for ext in _EXT_MIME:
        path = _image_path(root, f"{IMAGES_DIR}/{slug}.{ext}")
        if path is not None and path.is_file():
            path.unlink()


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _fail(message: str, slug=None) -> dict:
    return {"ok": False, "message": message, "slug": slug}


def save_contact(vault, data: dict, known_endpoints: set[str] | None = None) -> dict:
    """Legt einen Kontakt an (ohne ``slug``) oder ändert ihn. ``image`` fehlt = Bild behalten, "" = entfernen,
    sonst Daten-URL (png/jpeg/webp, Inhalt geprüft). Unbekannte Geräte-IDs werden verworfen."""
    root = _root(vault, create=True)
    if root is None:
        return _fail("Kein Vault verbunden.")
    name = str(data.get("name") or "").strip()
    category = str(data.get("category") or "").strip()
    context = str(data.get("context") or "").strip()
    if not name:
        return _fail("Name fehlt.")
    if len(name) > MAX_NAME or len(category) > MAX_CATEGORY or len(context) > MAX_CONTEXT:
        return _fail(f"Zu lang (Name höchstens {MAX_NAME}, Kategorie {MAX_CATEGORY}, Kontext {MAX_CONTEXT} Zeichen).")
    if "\n" in name or "\n" in category:
        return _fail("Name und Kategorie sind einzeilig.")
    endpoints = _endpoints(data.get("endpoints"))
    if known_endpoints is not None:
        endpoints = [e for e in endpoints if e in known_endpoints]

    slug = data.get("slug")
    meta: dict = {}
    if slug:
        path = _note_path(root, slug)
        if path is None or not path.is_file():
            return _fail("Kontakt nicht gefunden.", slug)
        meta, _body = _split(path.read_text(encoding="utf-8"))
    else:
        base = _slugify(name) or "kontakt"
        slug, n = base, 2
        while (root / f"{slug}.md").exists():
            slug, n = f"{base}-{n}", n + 1
        path = root / f"{slug}.md"

    image = data.get("image")
    if isinstance(image, str) and image:
        decoded = _decode_image(image)
        if decoded is None:
            return _fail(f"Bild ungültig (PNG, JPEG oder WebP, höchstens {MAX_IMAGE_BYTES // 1000} KB).", slug)
        raw, ext = decoded
        (root / IMAGES_DIR).mkdir(exist_ok=True)
        _remove_images(root, slug)
        _write_atomic(root / IMAGES_DIR / f"{slug}.{ext}", raw)
        meta["bild"] = f"{IMAGES_DIR}/{slug}.{ext}"
    elif image == "":
        if _image_path(root, meta.get("bild")) is not None:
            _image_path(root, meta["bild"]).unlink(missing_ok=True)
        meta.pop("bild", None)

    meta.update({"typ": "person", "name": name, "kategorie": category, "endpunkte": endpoints})
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
    _write_atomic(path, f"---\n{front}---\n\n{context}\n".encode("utf-8"))
    return {"ok": True, "message": "Kontakt gespeichert.", "slug": slug}


def delete_contact(vault, slug) -> bool:
    root = _root(vault)
    path = _note_path(root, slug) if root is not None else None
    if path is None or not path.is_file():
        return False
    meta, _body = _split(path.read_text(encoding="utf-8"))
    image = _image_path(root, meta.get("bild"))
    if image is not None:
        image.unlink(missing_ok=True)
    path.unlink()
    return True
