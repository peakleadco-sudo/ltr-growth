"""Command-line interface:  sportsintel <command> [args]

  init-db                       create tables (local/dev; Supabase uses the SQL migration)
  ingest nfl | nba [BOX_FROM]   import historical data (NBA: optional first box-score season)
  validate NFL|NBA              run data validation
  test-integrations             test every provider connection and record status
  backtest NFL|NBA [trials]     walk-forward backtest + champion selection + activation
  research NFL|NBA              factor validation, weather significance, player-projection validation
  deploy NFL [trials]           train & register champion bundle with the backtested protocol
  publish-backtests NFL|NBA     store champion backtest predictions (kind=backtest) for history pages
  forecast GAME_ID              produce (and store) a forecast for one game
  job NAME [SPORT]              run an automation job (refresh_data, morning, stage_check, ...)
  serve [port]                  run the API server
  scheduler                     run the built-in scheduler (alternative to n8n)
"""

from __future__ import annotations

import json
import logging
import sys


def _print(x):
    print(json.dumps(x, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("httpx", "pymc", "pytensor", "matplotlib"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "init-db":
        from .db.session import init_db
        from .ingest.common import seed_reference

        init_db()
        seed_reference()
        _print({"ok": True})
    elif cmd == "ingest":
        if args[0].lower() == "nfl":
            from .ingest.nfl import ingest_all

            _print(ingest_all())
        else:
            from .ingest.nba import ingest_all

            # optional: first season of player box scores to store (smaller database), e.g. 2016
            _print(ingest_all(box_min_season=int(args[1]) if len(args) > 1 else 2010))
    elif cmd == "validate":
        from .validation import validate_data

        _print(validate_data(args[0].upper()))
    elif cmd == "test-integrations":
        from .jobs import test_integrations

        _print(test_integrations())
    elif cmd == "backtest":
        from .research import run_full_backtest

        r = run_full_backtest(args[0].upper(), n_trials=int(args[1]) if len(args) > 1 else 15)
        _print({"champions": {t: v["champion"] for t, v in r["champions"].items()}, "activation": r["activation"]})
    elif cmd == "research":
        from .research_extra import run_all

        _print(run_all(args[0].upper()))
    elif cmd == "deploy":
        from .pipeline import deploy_champions

        _print(deploy_champions(args[0].upper(), n_trials=int(args[1]) if len(args) > 1 else 15))
    elif cmd == "publish-backtests":
        from .pipeline import publish_backtest_history

        _print(publish_backtest_history(args[0].upper()))
    elif cmd == "forecast":
        from .pipeline import forecast_game

        fc = forecast_game(args[0].split("-", 1)[0], args[0], stage="manual")
        _print({k: fc.get(k) for k in ("status", "matchup", "projected_winner", "probabilities", "projected_score",
                                        "research_confidence", "reasons", "explanation", "prediction_id")})
    elif cmd == "job":
        from .jobs import run_job

        _print(run_job(args[0], args[1].upper() if len(args) > 1 else "NFL"))
    elif cmd == "serve":
        import uvicorn

        uvicorn.run("sportsintel.api.main:app", host="0.0.0.0", port=int(args[0]) if args else 8000)
    elif cmd == "scheduler":
        from .jobs import start_scheduler

        start_scheduler(blocking=True)
    else:
        print(f"unknown command {cmd}\n{__doc__}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
