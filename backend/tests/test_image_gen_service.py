"""Tests für ImageGenService (Langzeit-Ziel "Bild-Generierung") — die echte
diffusers/torch-Pipeline wird über _build_pipeline() gemockt, kein echter
Modell-Download/keine echte Inferenz in dieser Suite."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.services.image_gen_service import ImageGenService, _slugify


@pytest.fixture(autouse=True)
def packages_present():
    """torch/diffusers sind seit 2026-09-26 optional — diese Tests laufen auch in einer Kern-venv."""
    with patch.object(ImageGenService, "packages_available", return_value=True):
        yield


def make_service(local=None, tmp_path=None, **overrides):
    settings = {"image_gen": {"enabled": True, "model": "stabilityai/sd-turbo", "steps": 2, "size": 512}}
    if tmp_path is not None:
        settings["image_gen"]["output_dir"] = str(tmp_path)
    settings["image_gen"].update(overrides)
    return ImageGenService(settings, local_llm_service=local)


def fake_pipe_returning(image):
    pipe = MagicMock()
    pipe.return_value = MagicMock(images=[image])
    return pipe


def make_fake_pil_image():
    from PIL import Image

    return Image.new("RGB", (8, 8), color="red")


def test_disabled_returns_none_without_building_pipeline():
    svc = make_service(enabled=False)
    with patch.object(svc, "_build_pipeline") as mock_build:
        assert svc.generate("ein Fuchs") is None
    mock_build.assert_not_called()


def test_empty_prompt_returns_none():
    svc = make_service()
    with patch.object(svc, "_build_pipeline") as mock_build:
        assert svc.generate("   ") is None
    mock_build.assert_not_called()


def test_generate_returns_result_with_path_and_data_url(tmp_path):
    svc = make_service(tmp_path=tmp_path / "out")
    image = make_fake_pil_image()
    with patch.object(svc, "_build_pipeline", return_value=fake_pipe_returning(image)):
        result = svc.generate("ein Fuchs im Wald")

    assert result is not None
    assert result.prompt == "ein Fuchs im Wald"
    assert result.data_url.startswith("data:image/png;base64,")
    from pathlib import Path
    assert Path(result.path).exists()


def test_generate_passes_steps_size_and_prompt_to_pipeline(tmp_path):
    svc = make_service(tmp_path=tmp_path, steps=3, size=256)
    image = make_fake_pil_image()
    pipe = fake_pipe_returning(image)
    with patch.object(svc, "_build_pipeline", return_value=pipe):
        svc.generate("ein Berg")
    _, kwargs = pipe.call_args
    assert kwargs["prompt"] == "ein Berg"
    assert kwargs["num_inference_steps"] == 3
    assert kwargs["height"] == 256
    assert kwargs["width"] == 256


def test_generate_unloads_ollama_before_building_pipeline(tmp_path):
    local = MagicMock()
    svc = make_service(local=local, tmp_path=tmp_path)
    image = make_fake_pil_image()
    with patch.object(svc, "_build_pipeline", return_value=fake_pipe_returning(image)):
        svc.generate("ein Fuchs")
    local.unload_all.assert_called_once()


def test_generate_survives_ollama_unload_failure(tmp_path):
    """Regel 4: das Entladen ist best-effort, darf die Bild-Generierung
    selbst nie verhindern."""
    local = MagicMock()
    local.unload_all.side_effect = RuntimeError("Ollama nicht erreichbar")
    svc = make_service(local=local, tmp_path=tmp_path)
    image = make_fake_pil_image()
    with patch.object(svc, "_build_pipeline", return_value=fake_pipe_returning(image)):
        result = svc.generate("ein Fuchs")
    assert result is not None


def test_generate_returns_none_on_pipeline_build_failure():
    svc = make_service()
    with patch.object(svc, "_build_pipeline", side_effect=RuntimeError("kein Modell lokal")):
        assert svc.generate("ein Fuchs") is None


def test_generate_returns_none_on_inference_failure(tmp_path):
    svc = make_service(tmp_path=tmp_path)
    pipe = MagicMock(side_effect=RuntimeError("out of memory"))
    with patch.object(svc, "_build_pipeline", return_value=pipe):
        assert svc.generate("ein Fuchs") is None


def test_slugify_produces_safe_filename_fragment():
    assert _slugify("Ein Fuchs im Wald!") == "ein-fuchs-im-wald"
    assert _slugify("") == "bild"
    assert _slugify("äöü") == "bild"


# ---- B5 (2026-09-26): ohne die optionalen Pakete gar nicht erst Ollama entladen ----
def test_missing_packages_are_reported_without_unloading_ollama():
    local = MagicMock()
    svc = make_service(local=local)
    with patch.object(ImageGenService, "packages_available", return_value=False), \
         patch.object(svc, "_build_pipeline") as mock_build:
        assert svc.generate("eine Katze") is None
    assert svc.last_error == "missing_packages"
    local.unload_all.assert_not_called()
    mock_build.assert_not_called()
