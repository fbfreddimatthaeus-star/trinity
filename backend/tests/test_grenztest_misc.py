"""Grenztest 2026-11-02 (echt): u02 „Brauche ich morgen in Bamberg eine Jacke?“ war keine Wetterfrage (lokal: „keine
Live-Daten“), u04 „Lösche mein Ziel mit den Büchern.“ -> „Ein Ziel „mit den Büchern“ finde ich nicht.“ (das Ziel hieß
„Bis Jahresende fünf Bücher lesen“)."""
from __future__ import annotations

import pytest

from backend.agents.goal_agent import GoalAgent
from backend.agents.orchestrator import classify_intent


@pytest.mark.parametrize("text", [
    "Brauche ich morgen in Bamberg eine Jacke?",
    "Brauch ich heute eine Mütze?",
    "Brauche ich am Wochenende in Hamburg Sonnencreme?",
])
def test_clothing_for_a_day_is_a_weather_question(text):
    assert classify_intent(text) == "weather"


@pytest.mark.parametrize("text", [
    "Ich brauche eine neue Jacke, was empfiehlst du?",
    "Wo kaufe ich eine gute Mütze?",
])
def test_clothing_without_a_day_is_not_weather(text):
    assert classify_intent(text) != "weather"


@pytest.mark.parametrize("query", ["mit den Büchern", "Bücher", "das mit dem Lesen", "fünf Bücher"])
def test_find_goal_ignores_filler_words_and_word_forms(query):
    agent = GoalAgent.__new__(GoalAgent)
    goals = [{"slug": "buecher", "title": "Bis Jahresende fünf Bücher lesen", "status": "active"},
             {"slug": "spanisch", "title": "Spanisch lernen", "status": "active"}]
    assert agent.find_goal(query, goals)["slug"] == "buecher"


def test_find_goal_still_needs_a_real_match():
    agent = GoalAgent.__new__(GoalAgent)
    goals = [{"slug": "buecher", "title": "Bis Jahresende fünf Bücher lesen", "status": "active"},
             {"slug": "spanisch", "title": "Spanisch lernen", "status": "active"}]
    assert agent.find_goal("mit dem Joggen", goals) is None
    assert agent.find_goal("Spanisch", goals)["slug"] == "spanisch"


def test_table_stats_name_the_largest_value_and_add_up_rows():
    """p03/p04: „Technik hat im März am meisten ausgegeben, 3.200 Euro“ (richtig: Vertrieb, 3.600) und „Technik im
    Quartal 8.000“ (richtig 9.000) — Höchstwert je Spalte und Zeilensummen rechnet jetzt der Code."""
    from backend.services import attachments as att

    excel = att.Attachment("kosten.xlsx", "excel", 5, text=(
        "## Blatt: Q1\nAbteilung\tJanuar\tFebruar\tMärz\nEinkauf\t2100\t1900\t2500\nVertrieb\t2800\t2900\t3600\n"
        "Technik\t3100\t2700\t3200\nPersonal\t900\t1100\t1000"))
    stats = att.table_stats(excel)
    assert "„März“: Summe 10.300, 4 Werte" in stats
    assert "„März“: höchster Wert 3.600 (Vertrieb), niedrigster 1.000 (Personal)" in stats
    assert "Zeile „Vertrieb“: Summe 9.300" in stats and "Zeile „Technik“: Summe 9.000" in stats


def test_table_stats_without_label_column_or_with_one_number_column():
    from backend.services import attachments as att

    csv = att.Attachment("werte.csv", "text", 20, text="a;b\n1;2\n3;4\n5;6")
    stats = att.table_stats(csv)
    assert "„a“: Summe 9, 3 Werte" in stats and "Zeile" not in stats and "höchster" not in stats
    single = att.Attachment("ausgaben.csv", "text", 40, text="Posten;Betrag\nMiete;850,00\nStrom;62,50\nNetz;39,99")
    stats = att.table_stats(single)
    assert "höchster Wert 850,00 (Miete)" in stats and "Zeile" not in stats


def test_cyrillic_lookalikes_inside_latin_words_are_replaced():
    """s04: „Nein, ich verarbeitе und speichеre …“ — kyrillische е mitten im deutschen Wort, die Stimme liest es falsch."""
    from backend.main import _fix_homoglyphs

    assert _fix_homoglyphs("ich verarbeit\u0435 und speich\u0435re alles") == "ich verarbeite und speichere alles"
    assert _fix_homoglyphs("Привет heißt Hallo") == "Привет heißt Hallo"          # echtes Russisch bleibt
    assert _fix_homoglyphs("Alles normal.") == "Alles normal."


@pytest.mark.parametrize("query, slug", [("mit den Museen", "museum"), ("Museumsbesuche", "museum"),
                                         ("das Spanische", "spanisch")])
def test_find_goal_with_other_word_forms(query, slug):
    agent = GoalAgent.__new__(GoalAgent)
    goals = [{"slug": "museum", "title": "Jeden Monat ein Museum besuchen", "status": "active"},
             {"slug": "spanisch", "title": "Spanisch lernen", "status": "active"}]
    assert agent.find_goal(query, goals)["slug"] == slug


def test_putting_on_clothes_for_a_day_is_weather():
    assert classify_intent("Soll ich morgen eine Jacke anziehen?") == "weather"


def test_table_stats_add_up_per_category():
    """g01: „insgesamt 64,20 Euro für Lebensmittel“ — richtig 187,40 aus drei Zeilen."""
    from backend.services import attachments as att

    csv = att.Attachment("ausgaben.csv", "text", 200, text=(
        "Datum;Kategorie;Betrag\n01.10.;Miete;780,00\n03.10.;Lebensmittel;64,20\n08.10.;Tanken;55,00\n"
        "12.10.;Lebensmittel;81,70\n20.10.;Kino;24,00\n27.10.;Lebensmittel;41,50\n"))
    stats = att.table_stats(csv)
    assert "„Betrag“ je „Kategorie“: Miete 780,00 (1×); Lebensmittel 187,40 (3×)" in stats
    assert "je „Datum“" not in stats                        # jedes Datum nur einmal -> keine Gruppe


def test_table_stats_no_groups_for_unique_labels():
    from backend.services import attachments as att

    excel = att.Attachment("kosten.xlsx", "excel", 5, text=(
        "## Blatt: Q1\nAbteilung\tJanuar\tFebruar\nEinkauf\t2100\t1900\nVertrieb\t2800\t2900\nTechnik\t3100\t2700"))
    assert " je " not in att.table_stats(excel)


@pytest.mark.parametrize("answer, expected", [
    ("You're welcome! If you have any other questions or need further assistance, feel free to ask!", "You're welcome!"),
    ("You're welcome! If you have any other questions or need further assistance,", "You're welcome!"),
    ("Paris is the capital. If you need more help, let me know.", "Paris is the capital."),
    ("If you have a dog, walk it twice a day.", "If you have a dog, walk it twice a day."),
])
def test_english_closing_fillers_go_away_completely(answer, expected):
    from backend.main import strip_fillers

    assert strip_fillers(answer) == expected
