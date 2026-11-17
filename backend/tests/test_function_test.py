"""Funktionstest am Ende des Setups (Zieldatei 27.1 Punkt 10)."""
from backend.services import function_test
from backend.services.local_llm_service import LocalLLMError


class FakeLocal:
    def __init__(self, health, answer="bereit", error=None):
        self._health, self.answer, self.error, self.calls = health, answer, error, []

    def health(self):
        return self._health

    def ask(self, model, system_prompt, messages, **kwargs):
        self.calls.append((model, messages, kwargs))
        if self.error:
            raise self.error
        return self.answer


class FakeTTS:
    def __init__(self, ready):
        self.ready = ready

    def engine_ready(self):
        return self.ready


UP = {"enabled": True, "reachable": True, "models": ["qwen2.5:7b"]}


def _by_id(result):
    return {c["id"]: c for c in result["checks"]}


def test_everything_local_works_and_the_model_is_asked_once_with_a_short_answer(tmp_path):
    local = FakeLocal(UP)
    result = function_test.run(local=local, model="qwen2.5:7b", tts=FakeTTS(True), mic_ok=True, vault=tmp_path)
    checks = _by_id(result)
    assert result["ready"] is True
    assert [c["ok"] for c in result["checks"]] == [True] * 5
    assert len(local.calls) == 1
    model, messages, kwargs = local.calls[0]
    assert model == "qwen2.5:7b" and messages[0]["content"] == function_test.PROMPT
    assert kwargs["timeout"] == function_test.ANSWER_TIMEOUT_S and kwargs["options"] == {"num_predict": 8}
    assert str(tmp_path) not in str(result)          # nie ein Pfad in der Antwort
    assert checks["model"]["detail"].startswith("„qwen2.5:7b“ antwortet")


def test_missing_voice_and_microphone_do_not_block_ready(tmp_path):
    result = function_test.run(local=FakeLocal(UP), model="qwen2.5:7b", tts=FakeTTS(False), mic_ok=False,
                               vault=tmp_path)
    checks = _by_id(result)
    assert result["ready"] is True
    assert checks["voice"]["ok"] is False and "Windows-Stimme" in checks["voice"]["detail"]
    assert checks["microphone"]["ok"] is False and "Schreiben geht immer" in checks["microphone"]["detail"]
    xtts = function_test.run(local=FakeLocal(UP), model="qwen2.5:7b", tts=FakeTTS(None), mic_ok=True, vault=tmp_path)
    assert _by_id(xtts)["voice"]["ok"] is None


def test_ollama_down_skips_the_model_and_is_not_ready(tmp_path):
    local = FakeLocal({"enabled": True, "reachable": False, "models": []})
    result = function_test.run(local=local, model="qwen2.5:7b", tts=FakeTTS(True), mic_ok=True, vault=tmp_path)
    checks = _by_id(result)
    assert result["ready"] is False
    assert checks["ollama"]["ok"] is False and checks["model"]["ok"] is None
    assert local.calls == []


def test_model_not_pulled_or_failing_names_the_reason(tmp_path):
    local = FakeLocal(UP)
    missing = function_test.run(local=local, model="llama3.1:8b", tts=FakeTTS(True), mic_ok=True, vault=tmp_path)
    assert missing["ready"] is False and "nicht geladen" in _by_id(missing)["model"]["detail"]
    assert local.calls == []                         # kein Laden eines fremden Modells
    for kind, words in (("timeout", "2 Minuten"), ("memory", "Arbeitsspeicher"), ("other", "Details im Log")):
        failing = FakeLocal(UP, error=LocalLLMError("x", kind=kind))
        result = function_test.run(local=failing, model="qwen2.5:7b", tts=FakeTTS(True), mic_ok=True, vault=tmp_path)
        assert result["ready"] is False and words in _by_id(result)["model"]["detail"]
    empty = function_test.run(local=FakeLocal(UP, answer="  "), model="qwen2.5:7b", tts=FakeTTS(True), mic_ok=True,
                              vault=tmp_path)
    assert empty["ready"] is False and "leere Antwort" in _by_id(empty)["model"]["detail"]


def test_missing_vault_is_not_ready_and_disabled_ollama_is_skipped(tmp_path):
    result = function_test.run(local=FakeLocal(UP), model="qwen2.5:7b", tts=FakeTTS(True), mic_ok=True,
                               vault=tmp_path / "fehlt")
    assert result["ready"] is False and _by_id(result)["vault"]["ok"] is False
    off = function_test.run(local=FakeLocal({"enabled": False, "reachable": False, "models": []}), model="qwen2.5:7b",
                            tts=FakeTTS(True), mic_ok=True, vault=None)
    assert _by_id(off)["ollama"]["ok"] is None and _by_id(off)["model"]["ok"] is None
    assert off["ready"] is False                     # ohne Vault nie bereit
