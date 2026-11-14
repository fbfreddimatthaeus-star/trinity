"""Datenschleuse (Linie S Phase 2, S1.6) — Regeln, Erlaubnisliste, Pseudonymisierung, Kürzen, Log, Einbindung."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.services.cloud_llm_service import CloudLLMService, CloudProviderError
from backend.services.data_gate import DataGate, GateBlocked, local_query_shortener
from backend.services.llm_service import FALLBACK_TEXT, LLMService

KEY = "sk-or-v1-" + "a1b2c3d4" * 6


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "vault" / "Fakten").mkdir(parents=True)
    (tmp_path / "vault" / "Fakten" / "trinity-fakten.md").write_text(
        "# Fakten\n\n- Hat am Dienstag einen Termin beim Kardiologen\n- Tee\n", encoding="utf-8")
    (tmp_path / "vault" / "rag_index").mkdir()
    (tmp_path / "vault" / "rag_index" / "x.md").write_text("Zeile aus dem Index, die egal ist und lang", encoding="utf-8")
    return tmp_path / "vault"


def gate(vault=None, log=None, **cfg):
    settings = {"data_gate": cfg, "memory": {"vault_path": str(vault) if vault else ""},
                "api_providers": {"groq": {"api_key": "gsk-echter-schluessel-12345"}},
                "telegram": {"bot_token": "123456:geheimer-bot-token-xyz"}}
    return DataGate(settings, log_fn=log or (lambda *a, **k: None))


def user(text):
    return [{"role": "user", "content": text}]


def test_conversations_leave_only_to_groq_by_default():
    """Nutzer-Entscheidung 2026-10-22: Gespräche dürfen zu Groq (Eil-/Sprachantworten), sonst nirgendwohin."""
    for provider in ("openrouter", "gemini", "anthropic", "openai"):
        with pytest.raises(GateBlocked):
            gate().apply(provider, "m", "chat", user("Wie geht's?"), "Du bist Trinity.")
    assert gate().apply("groq", "m", "chat", user("Wie geht's?"), "Du bist Trinity.").messages
    with pytest.raises(GateBlocked):
        gate(conversation_providers=[]).apply("groq", "m", "chat", user("Wie geht's?"), None)
    for task_type in ("default", "quick", "reasoning", "goal_planning", "fugu_thinker", ""):
        assert DataGate.policy_for(task_type) == "gespraech"


def test_groq_conversation_keeps_history_but_not_memory_or_keys(vault):
    from backend.services.data_gate import NEUTRAL_SYSTEM_PROMPTS

    memory_prompt = "Du bist Trinity.\nFakten: Hat am Dienstag einen Termin beim Kardiologen"
    history = [{"role": "user", "content": "Hat am Dienstag einen Termin beim Kardiologen"},
               {"role": "assistant", "content": "Notiert."}, {"role": "user", "content": f"Key {KEY} — wie spät?"}]
    passed = gate(vault).apply("groq", "llama-3.3-70b-versatile", "chat", history, memory_prompt)
    assert passed.system_prompt.startswith(NEUTRAL_SYSTEM_PROMPTS["gespraech"])      # + Datum/Uhrzeit
    assert len(passed.messages) == 3 and "Kardiologen" not in json.dumps(passed.messages, ensure_ascii=False)
    assert KEY not in json.dumps(passed.messages)
    # mit ausdrücklicher Erlaubnis darf das Gedächtnis mit — Schlüssel trotzdem nie
    passed = gate(vault, conversation_memory=True).apply("groq", "m", "chat", history, memory_prompt)
    assert passed.system_prompt == memory_prompt and "Kardiologen" in passed.messages[0]["content"]
    assert KEY not in json.dumps(passed.messages)


def test_whole_repositories_go_only_to_gemini():
    """Nutzer-Entscheidung 2026-10-22: Gemini darf ganze Repos bekommen (Ziel-Architektur Rolle 3)."""
    repo = "=== backend/a.py ===\n" + "x = 1\n" * 20000 + f'API = "{KEY}"\n'
    passed = gate().apply("gemini", "gemini-3.8-flash", "repo", [{"role": "assistant", "content": "alt"},
                                                                   {"role": "user", "content": repo}], "egal")
    out = passed.messages[0]["content"]
    assert len(passed.messages) == 1 and len(out) > 100000 and "gekürzt von der Datenschleuse" not in out
    assert KEY not in out and passed.policy == "repo"
    for provider in ("openrouter", "groq"):
        with pytest.raises(GateBlocked):
            gate().apply(provider, "m", "repo", user(repo), None)


def test_allowed_conversation_is_still_cleaned():
    passed = gate(allow_conversation=True).apply("groq", "m", "chat", user(f"Mein Key {KEY}"), None)
    assert KEY not in passed.messages[0]["content"] and "[SCHLÜSSEL]" in passed.messages[0]["content"]


def test_code_requests_lose_secrets_vault_lines_and_settings_fragments(vault):
    text = (f'API = "{KEY}"\ntoken = "gsk-echter-schluessel-12345"\n{{"bot_token": "123456:geheimer-bot-token-xyz"}}\n'
            "# Hat am Dienstag einen Termin beim Kardiologen\nTee ist kurz genug und bleibt\n"
            "AIzaSyAbcdefghijklmnopqrstuvwxyz123 und 1234567890:AAabcdefghijklmnopqrstuvwxyz12")
    passed = gate(vault).apply("openrouter", "x:free", "code", user(text), None)
    out = passed.messages[0]["content"]
    for secret in (KEY, "gsk-echter-schluessel-12345", "geheimer-bot-token", "Kardiologen", "AIzaSy", ":AAabc"):
        assert secret not in out, secret
    assert "[aus dem Gedächtnis entfernt]" in out and "Tee ist kurz genug" in out
    assert passed.redactions["schluessel"] >= 4 and passed.redactions["gedaechtnis"] == 1


def test_paths_emails_and_names_are_pseudonymized_and_restored():
    g = gate(private_terms=["Erika"], allow_conversation=True, conversation_memory=True)
    text = "Erika schreibt aus C:\\Users\\erika\\trinity\\a.py an erika@example.org — Erika fragt."
    passed = g.apply("openrouter", "x:free", "chat", user(text), "Hilf Erika.")
    out = passed.messages[0]["content"]
    assert "Erika" not in out and "erika@" not in out and "C:\\Users" not in out
    assert out.count("<NAME_1>") == 2 and "<PFAD_1>" in out and "<EMAIL_1>" in out and passed.system_prompt == "Hilf <NAME_1>."
    answer = "Für <NAME_1>: die Datei <PFAD_1> prüfen, Antwort an <EMAIL_1>, <NAME_9> bleibt."
    assert passed.restore(answer) == ("Für Erika: die Datei C:\\Users\\erika\\trinity\\a.py prüfen, "
                                      "Antwort an erika@example.org, <NAME_9> bleibt.")


def test_research_is_shortened_by_the_local_model_but_rules_run_again(vault):
    g = gate(vault)
    g.shortener = lambda text: f"Pegel Rhein Köln {KEY}"              # selbst ein schlechter Kürzer verrät nichts
    passed = g.apply("openrouter", "x:free", "research", user("Recherchiere ausführlich bitte: Pegel Rhein Köln, "
                                                                  "ich frage für meinen Termin"), None)
    assert passed.messages[0]["content"].startswith("Pegel Rhein Köln") and KEY not in passed.messages[0]["content"]
    assert passed.redactions["gekuerzt"] == 1
    g.shortener = MagicMock(side_effect=RuntimeError("Modell weg"))
    passed = g.apply("openrouter", "x:free", "research", user(f"Pegel? {KEY}"), None)
    assert "[SCHLÜSSEL]" in passed.messages[0]["content"]               # Regeln greifen trotzdem


def test_research_sends_only_the_question_and_learn_is_never_shortened():
    g = gate()
    g.shortener = MagicMock(return_value="kurz")
    history = [{"role": "user", "content": "Ich heiße Erika und bin krank."}, {"role": "assistant", "content": "Oh."},
               {"role": "user", "content": "Wie hoch ist der Rhein bei Köln, ganz ausführlich bitte?"}]
    passed = g.apply("openrouter", "x:free", "research", history, None)
    assert len(passed.messages) == 1 and passed.messages[0]["content"] == "kurz"
    assert passed.redactions["verlauf_entfernt"] == 2
    g.shortener.reset_mock()
    passed = g.apply("gemini", "m", "learn", user("Fasse diesen Wikipedia-Text als Lernkarte zusammen: …"), "sys")
    g.shortener.assert_not_called()
    assert passed.messages[0]["content"].startswith("Fasse diesen Wikipedia-Text")
    assert DataGate.policy_for("deep") == "gespraech"


def test_code_is_never_shortened_but_capped():
    g = gate(max_chars={"code": 50})
    g.shortener = MagicMock(return_value="kurz")
    passed = g.apply("openrouter", "x:free", "code", user("x" * 200), None)
    g.shortener.assert_not_called()
    assert passed.messages[0]["content"].startswith("x" * 50) and "gekürzt von der Datenschleuse" in passed.messages[0]["content"]


def test_switched_off_gate_lets_everything_through():
    passed = gate(enabled=False).apply("groq", "m", "chat", user(f"Key {KEY}"), None)
    assert passed.messages[0]["content"] == f"Key {KEY}"


def test_every_request_is_logged_without_the_original():
    entries = []
    g = gate(log=lambda kind, **e: entries.append((kind, e)))
    g.apply("openrouter", "x:free", "code", user(f"Key {KEY}"), None)
    with pytest.raises(GateBlocked):
        g.apply("openrouter", "m", "chat", user(f"Key {KEY}"), None)
    assert [e["decision"] for _, e in entries] == ["gesendet", "geblockt"]
    assert all(kind == "outbound_request" for kind, _ in entries)
    assert KEY not in json.dumps(entries) and entries[1][1]["preview"] == ""


def test_local_query_shortener_asks_for_structured_output():
    local = MagicMock()
    local.ask.return_value = json.dumps({"suchfrage": "Pegel Rhein Köln"})
    assert local_query_shortener(local, "qwen2.5:7b")("Ich bin X und will wissen, wie hoch der Rhein ist") == \
        "Pegel Rhein Köln"
    assert local.ask.call_args.kwargs["options"] == {"temperature": 0}


# ----------------------------------------------------------------------
# Einbindung: CloudLLMService und LLMService
# ----------------------------------------------------------------------
def cloud_service(**gate_cfg):
    return CloudLLMService({"api_providers": {"openrouter": {"enabled": True, "api_key": "sk-or-v1-dienst-0000"}},
                            "data_gate": {"local_shortening": False, **gate_cfg}})


def test_cloud_chat_is_blocked_and_nothing_is_sent():
    service = cloud_service()
    with patch.object(CloudLLMService, "_call_openai_compatible") as call:
        with pytest.raises(CloudProviderError) as info:
            service.call_sync("openrouter", "x:free", user("Wie geht's?"), "sys", task_type="chat")
    assert info.value.kind == "blocked" and not call.called


def test_cloud_code_call_sends_cleaned_text_and_restores_the_answer():
    service = cloud_service(private_terms=["Erika"])
    with patch.object(CloudLLMService, "_call_openai_compatible", return_value=("Hallo <NAME_1>", (1, 1))) as call:
        result = service.call_sync("openrouter", "x:free", user(f"Erika hat {KEY}"), "sys", task_type="code",
                                   on_chunk=lambda c: None)
    sent = call.call_args.args[3]
    assert "Erika" not in json.dumps(sent) and KEY not in json.dumps(sent)
    assert call.call_args.kwargs["on_chunk"] is None                   # Platzhalter nie streamen
    assert result["text"] == "Hallo Erika"


def test_claude_conversation_is_blocked_with_a_clean_fallback():
    llm = LLMService({"anthropic": {"api_key": "sk-ant-echt-genug-um-nicht-platzhalter-zu-sein"}})
    llm._client = MagicMock()
    chunks = []
    assert llm.ask("sys", user("Hallo"), task_type="chat", on_chunk=chunks.append) == FALLBACK_TEXT
    assert llm.last_error == "blocked" and chunks == [FALLBACK_TEXT]
    llm._client.messages.create.assert_not_called()


def test_claude_with_placeholders_answers_in_one_restored_piece():
    llm = LLMService({"anthropic": {"api_key": "sk-ant-echt-genug-um-nicht-platzhalter-zu-sein"},
                      "data_gate": {"private_terms": ["Erika"]}})
    llm._client = MagicMock()
    llm._client.messages.create.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="Gern, <NAME_1>.")],
        usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    chunks = []
    assert llm.ask("sys", user("Erika braucht Code"), task_type="code", on_chunk=chunks.append) == "Gern, Erika."
    assert chunks == ["Gern, Erika."]
    llm._client.messages.stream.assert_not_called()


def test_memory_built_system_prompts_never_leave_only_registered_fixed_ones():
    """Sicherheits-Review 2026-10-22: ein aus dem Gedächtnis gebauter System-Prompt (identity, Fakten, Sitzung in
    anderer Formatierung als im Vault) ginge sonst mit Recherche- und Code-Anfragen hinaus."""
    from backend.services.code_gen_service import SYSTEM_PROMPT
    from backend.services.data_gate import NEUTRAL_SYSTEM_PROMPTS, register_safe_system_prompt

    memory_prompt = "Du bist Trinity.\nFakten: Nutzer: hat Termin beim Kardiologen am Dienstag"
    for task_type, policy in (("research", "recherche"), ("code", "code")):
        passed = gate().apply("openrouter", "x:free", task_type, user("Frage?"), memory_prompt)
        assert passed.system_prompt == NEUTRAL_SYSTEM_PROMPTS[policy] and passed.redactions["systemprompt_ersetzt"] == 1
    assert gate().apply("openrouter", "x:free", "code", user("x"), SYSTEM_PROMPT).system_prompt == SYSTEM_PROMPT
    register_safe_system_prompt("Fester Lern-Text.")
    assert gate().apply("gemini", "m", "learn", user("x"), "Fester Lern-Text.").system_prompt == "Fester Lern-Text."


def test_code_from_a_chat_turn_sends_only_the_request_not_the_history():
    history = [{"role": "user", "content": "Ich bin krank."}, {"role": "assistant", "content": "Gute Besserung."},
               {"role": "user", "content": "Schreib mir eine Funktion, die Primzahlen findet."}]
    passed = gate().apply("openrouter", "x:free", "code", history, None)
    assert [m["content"] for m in passed.messages] == ["Schreib mir eine Funktion, die Primzahlen findet."]


def test_groq_conversation_prompt_knows_date_and_time_but_nothing_personal():
    passed = gate().apply("groq", "openai/gpt-oss-120b", "chat", user("Wie spät ist es?"), "")
    assert "Aktuell ist" in passed.system_prompt and "nenne genau das" in passed.system_prompt
    assert "Live-Daten" in passed.system_prompt
    english = gate().apply("groq", "openai/gpt-oss-120b", "chat", user("What is the capital of Australia?"), "")
    assert english.system_prompt.startswith("You are Trinity") and "give exactly this" in english.system_prompt
