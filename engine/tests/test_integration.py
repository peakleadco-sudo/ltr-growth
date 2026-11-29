"""Integration tests on the populated database (run: SI_TEST_MODE=integration pytest -m integration)."""

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def nfl_games():
    from sportsintel.db.repo import load_games

    return load_games("NFL")


def test_nfl_features_have_no_lookahead(nfl_games):
    """Changing the result of one game must not change features of that game or any earlier game."""
    from sportsintel.features.nfl import build_features

    g = nfl_games[nfl_games.season.between(2019, 2021)].copy()
    target = g[(g.season == 2020) & (g.week == 10) & (g.status == "final")].iloc[0]
    base, meta = build_features(g.copy())
    g2 = g.copy()
    g2.loc[g2.id == target.id, "home_score"] = g2.loc[g2.id == target.id, "home_score"] + 35
    pert, _ = build_features(g2)
    feats = sorted(set(sum(meta["feature_sets"].values(), [])))
    b = base.set_index("id")
    p = pert.set_index("id")
    cutoff = pd.Timestamp(target.game_date)
    earlier = b.index[b.game_date <= cutoff]
    later = b.index[b.game_date > cutoff + pd.Timedelta(days=6)]
    pd.testing.assert_frame_equal(b.loc[earlier, feats], p.loc[earlier, feats], check_exact=False, rtol=1e-9)
    assert not np.allclose(b.loc[later, "elo_diff"], p.loc[later, "elo_diff"])


def test_split_protocol_never_trains_on_test_season():
    from sportsintel.backtest import split
    from sportsintel.features.nfl import build_features

    X, _ = build_features()
    sp = split(X, "NFL", 2024, 2002)
    assert sp["train"].season.max() == 2022
    assert set(sp["val"].season) == {2023} and set(sp["cal"].season) == {2023}
    assert sp["val"].game_date.max() < sp["cal"].game_date.min()
    assert set(sp["test"].season) == {2024}
    assert not set(sp["train"].id) & set(sp["test"].id)


def test_nba_box_scores_cross_check_team_totals():
    from sportsintel.validation import validate_data

    rep = validate_data("NBA", write_flags=False)
    checked = [i for i in rep["issues"] if i["check"] == "player_sum_vs_team_pts_checked"]
    mism = [i for i in rep["issues"] if i["check"] == "player_sum_vs_team_pts"]
    assert checked and checked[0]["count"] > 30000
    assert not mism or mism[0]["count"] / checked[0]["count"] < 0.001


def test_nflverse_live_connection():
    from sportsintel.providers import PROVIDERS

    res = PROVIDERS["nflverse"].test_connection()
    assert res.ok, res.detail
