"""Sport-agnostic, strictly point-in-time feature builders.

Every feature for game G is computed only from games that finished before
G started: sequential rating systems record the *pre-game* value before
updating, and all rolling statistics are shifted by one game per team.
`tests/test_leakage.py` verifies this by perturbing outcomes.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..reference.venues import haversine_km, tz_offset_hours


# ---------------------------------------------------------------------------
# Elo
# ---------------------------------------------------------------------------
def elo_ratings(games: pd.DataFrame, k: float, hfa: float, season_regress: float = 1 / 3,
                mov: bool = True, scale: float = 400.0) -> pd.DataFrame:
    """Pre-game Elo for each game. `games` must be sorted chronologically.

    Margin-of-victory multiplier follows FiveThirtyEight's published form
    (log(|MOV|+1) * 2.2 / (elo_diff*0.001 + 2.2)) to dampen autocorrelation.
    """
    rating: dict[str, float] = {}
    last_season: dict[str, int] = {}
    pre_h = np.empty(len(games))
    pre_a = np.empty(len(games))
    for i, r in enumerate(games.itertuples(index=False)):
        for t in (r.home_team_id, r.away_team_id):
            if t not in rating:
                rating[t] = 1500.0
            elif last_season.get(t) != r.season:
                rating[t] = 1500.0 + (rating[t] - 1500.0) * (1 - season_regress)
            last_season[t] = r.season
        rh, ra = rating[r.home_team_id], rating[r.away_team_id]
        pre_h[i], pre_a[i] = rh, ra
        if pd.isna(r.home_score) or pd.isna(r.away_score) or getattr(r, "_excluded", False):
            continue
        h = 0.0 if r.neutral_site else hfa
        exp_h = 1.0 / (1.0 + 10 ** (-(rh + h - ra) / scale))
        margin = r.home_score - r.away_score
        s = 1.0 if margin > 0 else (0.0 if margin < 0 else 0.5)
        mult = 1.0
        if mov:
            diff = (rh + h - ra) if margin > 0 else (ra - rh - h)
            mult = math.log(abs(margin) + 1) * 2.2 / (diff * 0.001 + 2.2)
        delta = k * mult * (s - exp_h)
        rating[r.home_team_id] = rh + delta
        rating[r.away_team_id] = ra - delta
    out = pd.DataFrame({"elo_home": pre_h, "elo_away": pre_a}, index=games.index)
    hadv = np.where(games["neutral_site"].astype(bool), 0.0, hfa)
    out["elo_diff"] = out.elo_home + hadv - out.elo_away
    out["elo_prob_home"] = 1.0 / (1.0 + 10 ** (-out.elo_diff / scale))
    return out


# ---------------------------------------------------------------------------
# Kalman-filter team strength (time-series state-space model, in points)
# ---------------------------------------------------------------------------
def kalman_ratings(games: pd.DataFrame, obs_var: float, drift_var_per_day: float, hfa_init: float,
                   season_carry: float = 0.7, season_var_add: float | None = None,
                   hfa_var: float = 1e-4) -> pd.DataFrame:
    """Local-level model: strength_t = strength_{t-1} + w,  margin = s_h - s_a + hfa + e.

    Also learns the home-field advantage as a slowly varying state.
    Returns pre-game strengths, their variance and predicted margin/variance.
    """
    s: dict[str, float] = {}
    P: dict[str, float] = {}
    last_date: dict[str, pd.Timestamp] = {}
    last_season: dict[str, int] = {}
    hfa, P_hfa = hfa_init, 4.0
    init_var = obs_var / 4
    season_var_add = init_var / 2 if season_var_add is None else season_var_add
    n = len(games)
    cols = {k: np.empty(n) for k in ("kal_home", "kal_away", "kal_var_home", "kal_var_away", "kal_pred_margin",
                                     "kal_pred_var", "kal_hfa")}
    for i, r in enumerate(games.itertuples(index=False)):
        for t in (r.home_team_id, r.away_team_id):
            if t not in s:
                s[t], P[t] = 0.0, init_var
            else:
                if last_season.get(t) != r.season:
                    s[t] *= season_carry
                    P[t] += season_var_add
                if t in last_date and pd.notna(r.game_date):
                    days = max((r.game_date - last_date[t]).days, 0)
                    P[t] += drift_var_per_day * days
            last_season[t] = r.season
            if pd.notna(r.game_date):
                last_date[t] = r.game_date
        h = 0.0 if r.neutral_site else hfa
        pred = s[r.home_team_id] - s[r.away_team_id] + h
        S = P[r.home_team_id] + P[r.away_team_id] + obs_var + (0 if r.neutral_site else P_hfa)
        cols["kal_home"][i], cols["kal_away"][i] = s[r.home_team_id], s[r.away_team_id]
        cols["kal_var_home"][i], cols["kal_var_away"][i] = P[r.home_team_id], P[r.away_team_id]
        cols["kal_pred_margin"][i], cols["kal_pred_var"][i], cols["kal_hfa"][i] = pred, S, h
        if pd.isna(r.home_score) or pd.isna(r.away_score) or getattr(r, "_excluded", False):
            continue
        y = (r.home_score - r.away_score) - pred
        kh, ka = P[r.home_team_id] / S, P[r.away_team_id] / S
        s[r.home_team_id] += kh * y
        s[r.away_team_id] -= ka * y
        P[r.home_team_id] -= kh * P[r.home_team_id]
        P[r.away_team_id] -= ka * P[r.away_team_id]
        if not r.neutral_site:
            kf = P_hfa / S
            hfa += kf * y
            P_hfa = P_hfa - kf * P_hfa + hfa_var
    return pd.DataFrame(cols, index=games.index)


# ---------------------------------------------------------------------------
# Long (team-game) table and rolling, shrunk statistics
# ---------------------------------------------------------------------------
def team_game_long(games: pd.DataFrame, team_venues: pd.DataFrame) -> pd.DataFrame:
    """One row per team per game with venue coordinates and points."""
    tv = team_venues.set_index("id")
    rows = []
    for side, opp in (("home", "away"), ("away", "home")):
        d = pd.DataFrame({
            "game_id": games["id"], "season": games["season"], "game_date": games["game_date"],
            "start_time_utc": games.get("start_time_utc"), "team_id": games[f"{side}_team_id"],
            "opp_id": games[f"{opp}_team_id"], "is_home": side == "home", "neutral": games["neutral_site"].astype(bool),
            "pts_for": games[f"{side}_score"], "pts_against": games[f"{opp}_score"],
            "excluded": games.get("_excluded", False),
        })
        home_team = games["home_team_id"]
        lat = games["venue_latitude"].where(games["venue_latitude"].notna(), home_team.map(tv["latitude"]))
        lon = games["venue_longitude"].where(games["venue_longitude"].notna(), home_team.map(tv["longitude"]))
        d["venue_lat"], d["venue_lon"] = lat.values, lon.values
        d["home_tz"] = home_team.map(tv["timezone"]).values
        d["venue_tz"] = games["venue_tz"].fillna(d["home_tz"]) if "venue_tz" in games else d["home_tz"]
        d["venue_alt"] = games["venue_elevation_m"].fillna(home_team.map(tv["altitude_m"])) if "venue_elevation_m" in games \
            else home_team.map(tv["altitude_m"]).values
        d["team_home_tz"] = d["team_id"].map(tv["timezone"]).values
        rows.append(d)
    long = pd.concat(rows, ignore_index=True)
    long = long.sort_values(["team_id", "game_date", "game_id"]).reset_index(drop=True)
    long["margin"] = long["pts_for"] - long["pts_against"]
    return long


def add_schedule_features(long: pd.DataFrame) -> pd.DataFrame:
    g = long.groupby("team_id", sort=False)
    prev_date = g["game_date"].shift(1)
    long["rest_days"] = (long["game_date"] - prev_date).dt.days.clip(upper=30)
    long["first_game_of_season"] = (g["season"].shift(1) != long["season"]).astype(float)
    long.loc[long["first_game_of_season"] == 1, "rest_days"] = np.nan  # offseason rest is not comparable
    long["b2b"] = (long["rest_days"] == 1).astype(float)
    # games in previous N days (congestion), point-in-time
    dates = long["game_date"]
    for days in (4, 7):
        cnt = np.zeros(len(long))
        for team, idx in long.groupby("team_id", sort=False).indices.items():
            d = dates.values[idx].astype("datetime64[D]").astype(np.int64)
            j = 0
            for k in range(len(idx)):
                while d[j] < d[k] - days:
                    j += 1
                cnt[idx[k]] = k - j  # strictly earlier games within window
        long[f"games_last_{days}d"] = cnt
    plat, plon = g["venue_lat"].shift(1), g["venue_lon"].shift(1)
    # travel from previous game venue (first game of season: from home city)
    home_lat = long["team_id"].map(long[long.is_home & ~long.neutral].groupby("team_id")["venue_lat"].median())
    home_lon = long["team_id"].map(long[long.is_home & ~long.neutral].groupby("team_id")["venue_lon"].median())
    plat = plat.where(long["first_game_of_season"] == 0, home_lat)
    plon = plon.where(long["first_game_of_season"] == 0, home_lon)
    long["travel_km"] = [haversine_km(a, b, c, d) if not any(pd.isna(x) for x in (a, b, c, d)) else np.nan
                         for a, b, c, d in zip(plat, plon, long["venue_lat"], long["venue_lon"])]
    # time-zone shift relative to the team's home time zone (body-clock proxy)
    tz_cache: dict = {}

    def off(tz, when):
        if not isinstance(tz, str):
            return np.nan
        key = (tz, when.year if pd.notna(when) else 0, when.month if pd.notna(when) else 0)
        if key not in tz_cache:
            tz_cache[key] = tz_offset_hours(tz, when if pd.notna(when) else None)
        return tz_cache[key]

    long["tz_shift_h"] = [off(v, w) - off(h, w) for v, h, w in zip(long["venue_tz"], long["team_home_tz"], long["game_date"])]
    long["altitude_m"] = long["venue_alt"].astype(float)
    return long


def rolling_features(long: pd.DataFrame, metrics: list[str], halflife: float, shrink_k: float,
                     windows: tuple[int, ...] = (5, 10, 20)) -> pd.DataFrame:
    """For each metric: exponentially weighted mean and shrunk season-to-date mean (pre-game).

    Shrinkage: season-to-date mean is pulled toward the team's prior EWMA (or
    league mean) with weight k/(n+k) — small samples move little.
    """
    out = pd.DataFrame(index=long.index)
    g = long.groupby("team_id", sort=False)
    has_date = "game_date" in long
    for m in metrics:
        x = long[m].where(~long["excluded"].astype(bool))
        # point-in-time league mean: only games on strictly earlier dates
        if has_date:
            daily = pd.DataFrame({"d": long["game_date"], "v": x}).groupby("d")["v"].agg(["sum", "count"]).sort_index()
            cum = daily.cumsum().shift(1)
            lm = (cum["sum"] / cum["count"].replace(0, np.nan)).reindex(long["game_date"]).values
            league_mean = pd.Series(lm, index=long.index)
        else:
            league_mean = x.expanding().mean().shift(1)
        shifted = x.groupby(long["team_id"], sort=False).shift(1)
        ew = shifted.groupby(long["team_id"], sort=False).transform(
            lambda s: s.ewm(halflife=halflife, ignore_na=True, min_periods=1).mean())
        out[f"ewm_{m}"] = ew.fillna(league_mean)
        grp = [long["team_id"], long["season"]]
        n = shifted.groupby(grp, sort=False).transform(lambda s: s.notna().cumsum())
        ssum = shifted.groupby(grp, sort=False).transform(lambda s: s.fillna(0).cumsum())
        prior = out[f"ewm_{m}"]
        out[f"std_{m}"] = (ssum + shrink_k * prior.fillna(league_mean)) / (n + shrink_k)
        out[f"n_{m}"] = n
    for w in windows:
        sh = long["margin"].where(~long["excluded"].astype(bool)).groupby(long["team_id"], sort=False).shift(1)
        roll = sh.groupby(long["team_id"], sort=False).transform(lambda s: s.rolling(w, min_periods=1).mean())
        cnt = sh.groupby(long["team_id"], sort=False).transform(lambda s: s.rolling(w, min_periods=1).count())
        out[f"last{w}_margin"] = (roll.fillna(0) * cnt) / (cnt + shrink_k)  # shrink toward 0
    _ = g
    return out


def to_game_level(long: pd.DataFrame, cols: list[str], games: pd.DataFrame) -> pd.DataFrame:
    """Pivot team-level pre-game features back to game rows as home_* / away_*."""
    keep = long[["game_id", "is_home"] + cols]
    h = keep[keep.is_home].drop(columns="is_home").set_index("game_id").add_prefix("home_")
    a = keep[~keep.is_home].drop(columns="is_home").set_index("game_id").add_prefix("away_")
    return games[["id"]].join(h, on="id").join(a, on="id").drop(columns="id").set_index(games.index)


def era_flags(games: pd.DataFrame, league: str) -> pd.Series:
    """Seasons with restricted attendance (documented league conditions, 2020)."""
    if league == "NFL":
        return (games["season"] == 2020).astype(float)
    # NBA: 2019-20 bubble (neutral) and 2020-21 (limited/no fans for most of season)
    return (games["season"] == 2020).astype(float)
