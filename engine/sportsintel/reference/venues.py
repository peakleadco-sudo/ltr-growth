"""Static geographic reference data (venue coordinates, time zones, elevation).

Values are approximate public geographic coordinates (≈0.01° precision) used
only to compute travel distance, time-zone shifts and altitude features.
They are reference facts, not statistics; any feature built from them must
still earn its place through historical validation.
"""

from __future__ import annotations

import math

# (lat, lon, tz, elevation_m)
NFL_STADIUMS: dict[str, tuple[float, float, str, float]] = {
    "ATL00": (33.758, -84.401, "America/New_York", 300), "ATL97": (33.755, -84.401, "America/New_York", 300),
    "BAL00": (39.278, -76.623, "America/New_York", 10), "BOS00": (42.091, -71.264, "America/New_York", 80),
    "BOS99": (42.091, -71.264, "America/New_York", 80), "BRG00": (30.412, -91.184, "America/Chicago", 15),
    "BUF00": (42.774, -78.787, "America/New_York", 190), "BUF01": (43.641, -79.389, "America/Toronto", 80),
    "CAR00": (35.226, -80.853, "America/New_York", 230), "CHI98": (41.862, -87.617, "America/Chicago", 180),
    "CHI99": (40.099, -88.236, "America/Chicago", 220), "CIN00": (39.095, -84.516, "America/New_York", 150),
    "CIN99": (39.097, -84.508, "America/New_York", 150), "CLE00": (41.506, -81.700, "America/New_York", 180),
    "DAL00": (32.748, -97.093, "America/Chicago", 180), "DAL99": (32.840, -96.911, "America/Chicago", 140),
    "DEN00": (39.744, -105.020, "America/Denver", 1609), "DEN99": (39.744, -105.020, "America/Denver", 1609),
    "DET00": (42.340, -83.046, "America/Detroit", 180), "DET99": (42.646, -83.255, "America/Detroit", 290),
    "FRA00": (50.069, 8.646, "Europe/Berlin", 110), "GER00": (48.219, 11.625, "Europe/Berlin", 520),
    "MUN01": (48.219, 11.625, "Europe/Berlin", 520), "GNB00": (44.501, -88.062, "America/Chicago", 200),
    "HOU00": (29.685, -95.411, "America/Chicago", 15), "IND00": (39.760, -86.164, "America/Indiana/Indianapolis", 220),
    "IND99": (39.764, -86.163, "America/Indiana/Indianapolis", 220), "JAX00": (30.324, -81.637, "America/New_York", 5),
    "KAN00": (39.049, -94.484, "America/Chicago", 270), "LAX01": (33.953, -118.339, "America/Los_Angeles", 30),
    "LAX97": (33.864, -118.261, "America/Los_Angeles", 20), "LAX99": (34.014, -118.288, "America/Los_Angeles", 60),
    "LON00": (51.556, -0.280, "Europe/London", 40), "LON01": (51.456, -0.342, "Europe/London", 10),
    "LON02": (51.604, -0.066, "Europe/London", 20), "MAD01": (40.453, -3.688, "Europe/Madrid", 660),
    "MEL00": (-37.820, 144.983, "Australia/Melbourne", 20), "MEX00": (19.303, -99.150, "America/Mexico_City", 2240),
    "MIA00": (25.958, -80.239, "America/New_York", 3), "MIN00": (44.974, -93.258, "America/Chicago", 250),
    "MIN01": (44.974, -93.258, "America/Chicago", 250), "MIN98": (44.976, -93.225, "America/Chicago", 250),
    "NAS00": (36.166, -86.771, "America/Chicago", 130), "NOR00": (29.951, -90.081, "America/Chicago", 3),
    "NYC00": (40.813, -74.074, "America/New_York", 5), "NYC01": (40.813, -74.074, "America/New_York", 5),
    "OAK00": (37.752, -122.201, "America/Los_Angeles", 5), "PAR00": (48.924, 2.360, "Europe/Paris", 40),
    "PHI00": (39.901, -75.168, "America/New_York", 5), "PHI99": (39.906, -75.171, "America/New_York", 5),
    "PHO00": (33.528, -112.263, "America/Phoenix", 330), "PHO99": (33.426, -111.933, "America/Phoenix", 360),
    "PIT00": (40.447, -80.016, "America/New_York", 220), "PIT99": (40.447, -80.013, "America/New_York", 220),
    "RIO00": (-22.912, -43.230, "America/Sao_Paulo", 10), "SAN00": (29.417, -98.479, "America/Chicago", 200),
    "SAO00": (-23.545, -46.474, "America/Sao_Paulo", 760), "SDG00": (32.783, -117.120, "America/Los_Angeles", 20),
    "SEA00": (47.595, -122.332, "America/Los_Angeles", 5), "SEA98": (47.595, -122.332, "America/Los_Angeles", 5),
    "SEA99": (47.650, -122.302, "America/Los_Angeles", 20), "SFO00": (37.714, -122.386, "America/Los_Angeles", 10),
    "SFO01": (37.403, -121.970, "America/Los_Angeles", 5), "STL00": (38.633, -90.188, "America/Chicago", 140),
    "TAM00": (27.976, -82.503, "America/New_York", 10), "VEG00": (36.091, -115.184, "America/Los_Angeles", 620),
    "WAS00": (38.908, -76.865, "America/New_York", 50), "DUB00": (53.361, -6.251, "Europe/Dublin", 10),
    "BER00": (52.515, 13.239, "Europe/Berlin", 50),
}

# Current canonical franchise code -> (full name, default stadium id)
NFL_TEAMS: dict[str, tuple[str, str]] = {
    "ARI": ("Arizona Cardinals", "PHO00"), "ATL": ("Atlanta Falcons", "ATL97"), "BAL": ("Baltimore Ravens", "BAL00"),
    "BUF": ("Buffalo Bills", "BUF00"), "CAR": ("Carolina Panthers", "CAR00"), "CHI": ("Chicago Bears", "CHI98"),
    "CIN": ("Cincinnati Bengals", "CIN00"), "CLE": ("Cleveland Browns", "CLE00"), "DAL": ("Dallas Cowboys", "DAL00"),
    "DEN": ("Denver Broncos", "DEN00"), "DET": ("Detroit Lions", "DET00"), "GB": ("Green Bay Packers", "GNB00"),
    "HOU": ("Houston Texans", "HOU00"), "IND": ("Indianapolis Colts", "IND00"), "JAX": ("Jacksonville Jaguars", "JAX00"),
    "KC": ("Kansas City Chiefs", "KAN00"), "LA": ("Los Angeles Rams", "LAX01"), "LAC": ("Los Angeles Chargers", "LAX01"),
    "LV": ("Las Vegas Raiders", "VEG00"), "MIA": ("Miami Dolphins", "MIA00"), "MIN": ("Minnesota Vikings", "MIN01"),
    "NE": ("New England Patriots", "BOS00"), "NO": ("New Orleans Saints", "NOR00"), "NYG": ("New York Giants", "NYC01"),
    "NYJ": ("New York Jets", "NYC01"), "PHI": ("Philadelphia Eagles", "PHI00"), "PIT": ("Pittsburgh Steelers", "PIT00"),
    "SEA": ("Seattle Seahawks", "SEA00"), "SF": ("San Francisco 49ers", "SFO01"), "TB": ("Tampa Bay Buccaneers", "TAM00"),
    "TEN": ("Tennessee Titans", "NAS00"), "WAS": ("Washington Commanders", "WAS00"),
}
# Relocated franchises: historical code -> canonical franchise code
NFL_FRANCHISE_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}

# NBA: franchise code -> (name, lat, lon, tz, elevation_m). City-level precision.
NBA_TEAMS: dict[str, tuple[str, float, float, str, float]] = {
    "ATL": ("Atlanta Hawks", 33.757, -84.396, "America/New_York", 300),
    "BOS": ("Boston Celtics", 42.366, -71.062, "America/New_York", 5),
    "BKN": ("Brooklyn Nets", 40.683, -73.976, "America/New_York", 10),
    "CHA": ("Charlotte Hornets", 35.225, -80.839, "America/New_York", 230),
    "CHI": ("Chicago Bulls", 41.881, -87.674, "America/Chicago", 180),
    "CLE": ("Cleveland Cavaliers", 41.497, -81.688, "America/New_York", 180),
    "DAL": ("Dallas Mavericks", 32.790, -96.810, "America/Chicago", 140),
    "DEN": ("Denver Nuggets", 39.749, -105.008, "America/Denver", 1600),
    "DET": ("Detroit Pistons", 42.341, -83.055, "America/Detroit", 180),
    "GSW": ("Golden State Warriors", 37.768, -122.388, "America/Los_Angeles", 5),
    "HOU": ("Houston Rockets", 29.751, -95.362, "America/Chicago", 15),
    "IND": ("Indiana Pacers", 39.764, -86.155, "America/Indiana/Indianapolis", 220),
    "LAC": ("LA Clippers", 33.945, -118.343, "America/Los_Angeles", 30),
    "LAL": ("Los Angeles Lakers", 34.043, -118.267, "America/Los_Angeles", 80),
    "MEM": ("Memphis Grizzlies", 35.138, -90.051, "America/Chicago", 80),
    "MIA": ("Miami Heat", 25.781, -80.188, "America/New_York", 3),
    "MIL": ("Milwaukee Bucks", 43.045, -87.917, "America/Chicago", 190),
    "MIN": ("Minnesota Timberwolves", 44.980, -93.276, "America/Chicago", 250),
    "NOP": ("New Orleans Pelicans", 29.949, -90.082, "America/Chicago", 3),
    "NYK": ("New York Knicks", 40.751, -73.994, "America/New_York", 10),
    "OKC": ("Oklahoma City Thunder", 35.463, -97.515, "America/Chicago", 370),
    "ORL": ("Orlando Magic", 28.539, -81.384, "America/New_York", 30),
    "PHI": ("Philadelphia 76ers", 39.901, -75.172, "America/New_York", 5),
    "PHX": ("Phoenix Suns", 33.446, -112.071, "America/Phoenix", 330),
    "POR": ("Portland Trail Blazers", 45.532, -122.667, "America/Los_Angeles", 15),
    "SAC": ("Sacramento Kings", 38.580, -121.500, "America/Los_Angeles", 10),
    "SAS": ("San Antonio Spurs", 29.427, -98.438, "America/Chicago", 200),
    "TOR": ("Toronto Raptors", 43.643, -79.379, "America/Toronto", 80),
    "UTA": ("Utah Jazz", 40.768, -111.901, "America/Denver", 1290),
    "WAS": ("Washington Wizards", 38.898, -77.021, "America/New_York", 10),
}
NBA_FRANCHISE_ALIASES = {"NJN": "BKN", "NOH": "NOP", "NOK": "NOP", "CHH": "CHA", "SEA": "OKC"}
# 2019-20 season restart "bubble" (Walt Disney World, Florida): all games neutral.
NBA_BUBBLE = {"start": "2020-07-30", "end": "2020-10-11", "lat": 28.337, "lon": -81.556, "tz": "America/New_York"}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def tz_offset_hours(tz: str, when) -> float:
    """UTC offset (hours) of `tz` at datetime `when` (naive treated as UTC)."""
    import datetime as dt
    from zoneinfo import ZoneInfo

    if when is None:
        when = dt.datetime(2020, 1, 1)
    if getattr(when, "tzinfo", None) is None:
        when = dt.datetime(when.year, when.month, when.day, 12, tzinfo=dt.timezone.utc)
    off = when.astimezone(ZoneInfo(tz)).utcoffset()
    return off.total_seconds() / 3600 if off else 0.0
