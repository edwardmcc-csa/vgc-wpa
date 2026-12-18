"""Week 20 (PO, 10 Dec: "Agreed"): don't repeat a losing plan against the same
player. In the M-D pilot the bot led Rillaboom and Sneasler in all 8 games
against SilverGale24's Perish Trap, and lost 7. Against a player the opponent
book has met, a lead of ours that has lost to them at least twice, and won
fewer games than it lost, is left out of team preview's choice while another
lead is there to choose."""

from __future__ import annotations

from wpa.advise import Pick, avoid_lost_leads

SIX = ["Froslass", "Heatran", "Primarina", "Rillaboom", "Salamence", "Sneasler"]
CHOICES = [
    (Pick((3, 5), (0, 1)), 0.62, 0.3),  # Rillaboom + Sneasler, valued best
    (Pick((0, 1), (3, 5)), 0.60, 0.2),  # Froslass + Heatran
    (Pick((0, 5), (1, 3)), 0.55, 0.1),  # Froslass + Sneasler
]


def _leads(choices):
    return [c[0].leads for c in choices]


def test_a_lead_that_lost_twice_to_this_player_is_left_out():
    got = avoid_lost_leads(CHOICES, SIX, {("rillaboom", "sneasler"): [2, 0]})
    assert _leads(got) == [(0, 1), (0, 5)]


def test_a_lead_that_won_as_often_as_it_lost_stays():
    got = avoid_lost_leads(CHOICES, SIX, {("rillaboom", "sneasler"): [4, 2]})
    assert _leads(got) == _leads(CHOICES)


def test_one_loss_is_not_enough():
    got = avoid_lost_leads(CHOICES, SIX, {("rillaboom", "sneasler"): [1, 0]})
    assert _leads(got) == _leads(CHOICES)


def test_when_every_lead_has_lost_the_choice_is_unchanged():
    lost = {
        k: [3, 0]
        for k in (
            ("rillaboom", "sneasler"),
            ("froslass", "heatran"),
            ("froslass", "sneasler"),
        )
    }
    assert _leads(avoid_lost_leads(CHOICES, SIX, lost)) == _leads(CHOICES)


def test_no_record_changes_nothing():
    assert _leads(avoid_lost_leads(CHOICES, SIX, {})) == _leads(CHOICES)


def test_the_record_comes_from_the_book_by_the_players_name():
    from types import SimpleNamespace as NS

    from wpa.book import Book, Player, record_against

    book = Book(
        {
            "silvergale24": Player(
                "SilverGale24", 8, against={("rillaboom", "sneasler"): [8, 1]}
            )
        }
    )
    tools = NS(hidden=NS(book=book))
    assert record_against(tools, "SilverGale24") == {("rillaboom", "sneasler"): [8, 1]}
    assert record_against(tools, "someone else") == {}
    assert record_against(NS(hidden=object()), "SilverGale24") == {}  # no book


def test_our_six_come_from_team_previews_request():
    from wpa.bot import own_species

    req = {
        "side": {
            "pokemon": [{"details": "Froslass, L50, F"}, {"details": "Heatran, L50, M"}]
        }
    }
    assert own_species(req) == ["Froslass", "Heatran"]


def test_our_six_on_a_real_preview_request():
    from tests.test_bot import _battle_until
    from wpa.bot import own_species

    b, _ = _battle_until(1)
    assert own_species(b.last_request)[:2] == ["Arcanine-Hisui", "Gholdengo"]


def test_the_books_description_shows_how_our_leads_went_against_them():
    from wpa.book import Player, describe

    p = Player("SilverGale24", 8, against={("rillaboom", "sneasler"): [8, 1]})
    line = "  our leads against them: rillaboom + sneasler (8 games, won 1)"
    assert line in describe(p)


def test_a_request_without_details_names_the_pokemon_by_ident():
    from wpa.bot import own_species

    req = {"side": {"pokemon": [{"ident": "p1: Froslass"}, {"ident": "p1: Heatran"}]}}
    assert own_species(req) == ["Froslass", "Heatran"]


def test_the_bot_leads_with_the_next_choice_against_a_player_who_beat_its_lead(
    monkeypatch,
):
    from types import SimpleNamespace as NS

    from wpa import advise as AD
    from wpa import bot as BT
    from wpa.book import Book, Player

    monkeypatch.setattr(
        AD, "played_preview", lambda *a, **k: NS(choices=CHOICES, note="")
    )
    bot = object.__new__(BT.EngineBot)
    bot.records, bot.idents, bot.clocks, bot.lines, bot.four = [], {}, {}, {}, {}
    bot.lead_turns, bot.timed, bot.mix_leads, bot.mega_four = True, False, False, False
    book = Book(
        {
            "silvergale24": Player(
                "SilverGale24", 8, against={("rillaboom", "sneasler"): [8, 1]}
            )
        }
    )
    bot.paste, bot.fmt, bot.tools = "", "regmd", NS(hidden=NS(book=book))
    mons = [{"ident": f"p1: {n}", "details": f"{n}, L50"} for n in SIX]
    battle = NS(
        battle_tag="battle-1",
        player_role="p1",
        last_request={"side": {"pokemon": mons}},
        opponent_username="SilverGale24",
        team={n: NS() for n in SIX},
        turn=0,
    )
    assert bot._preview(battle) == "/team 1246"  # Froslass + Heatran lead
    (rec,) = bot.records
    assert rec["why"] == "" and "lost to them twice" in rec["note"]
    battle.opponent_username = "someone else"
    assert bot._preview(battle) == "/team 4612"  # the best, as valued


def test_a_fixed_team_preview_is_sent_without_asking_the_advice(monkeypatch):
    """Week 20 (PO, 10 Dec): the Perish test's "after" run brings Froslass and
    Heatran in front, Rillaboom and Sneasler behind, every game."""
    from types import SimpleNamespace as NS

    from wpa import advise as AD
    from wpa import bot as BT

    def no_advice(*a, **k):
        raise AssertionError("the advice was asked")

    monkeypatch.setattr(AD, "played_preview", no_advice)
    monkeypatch.setattr(AD, "advise_bring", no_advice)
    bot = object.__new__(BT.EngineBot)
    bot.records, bot.idents, bot.clocks, bot.lines, bot.four = [], {}, {}, {}, {}
    bot.lead_turns, bot.timed, bot.mix_leads, bot.mega_four = True, False, False, False
    bot.paste, bot.fmt, bot.tools = "", "regmd", None
    bot.fixed_preview = "1346"
    mons = [{"ident": f"p1: {n}", "details": f"{n}, L50"} for n in SIX]
    battle = NS(
        battle_tag="battle-1",
        player_role="p1",
        last_request={"side": {"pokemon": mons}},
        opponent_username="SilverGale24",
        team={n: NS() for n in SIX},
        turn=0,
    )
    assert bot._preview(battle) == "/team 1346"
    (rec,) = bot.records
    assert rec["why"] == "" and "fixed" in rec["note"]


def test_a_fixed_team_preview_is_four_different_places():
    import pytest

    from wpa.bot import fixed_pick

    assert fixed_pick("1346") == Pick((0, 2), (3, 5))
    for bad in ("134", "1134", "1347", "abcd"):
        with pytest.raises(ValueError):
            fixed_pick(bad)


def test_book_store_override_is_preserved():
    from types import SimpleNamespace as NS

    from wpa.book import Book, BookStore, Player, record_against

    store = object.__new__(BookStore)
    store.as_player = "practice"
    record = {("a", "b"): [3, 1]}
    store.book = Book({"practice": Player("Practice", 3, against=record)})
    assert record_against(NS(hidden=store), "other") == record
