"""Model zoo. Every model implements fit(train, val) and predict(df).

Probability models (target home_win) return P(home win).
Regression models (targets margin, total) return the expected value and
expose `resid_sd` (estimated on validation data) so that a predictive
distribution — and a win probability via P(margin > 0) — is available.
Complexity rank is used by champion selection: a more complex model must
beat a simpler one with statistical significance.
"""

from __future__ import annotations

import logging
import os
import warnings

import numpy as np
import optuna
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..evaluation import log_loss

optuna.logging.set_verbosity(optuna.logging.WARNING)
warnings.filterwarnings("ignore", category=UserWarning)
log = logging.getLogger(__name__)
N_JOBS = int(os.environ.get("SI_N_JOBS", "4"))


def _xy(df: pd.DataFrame, feats: list[str], target: str, drop_ties: bool = False):
    d = df[df[target].notna()]
    if drop_ties and target == "home_win":
        d = d[d[target] != 0.5]
    return d[feats].astype(float), d[target].astype(float).values


class Model:
    name = "base"
    kind = "prob"  # prob | reg
    complexity = 0

    def __init__(self, target: str, feats: list[str], seed: int = 0, n_trials: int = 20):
        self.target, self.feats, self.seed, self.n_trials = target, list(feats), seed, n_trials
        self.resid_sd: float | None = None
        self.params: dict = {}

    def fit(self, train: pd.DataFrame, val: pd.DataFrame) -> "Model":
        raise NotImplementedError

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        raise NotImplementedError

    def predict_prob(self, df: pd.DataFrame) -> np.ndarray:
        """P(home win). Regression models on margin convert via the predictive distribution."""
        if self.kind == "prob":
            return self.predict(df)
        if self.target != "margin":
            raise ValueError("only margin models yield win probabilities")
        mu = self.predict(df)
        return stats.norm.cdf(mu / max(self.resid_sd or 1.0, 1e-3))

    def _set_resid(self, val: pd.DataFrame) -> None:
        if self.kind == "reg":
            Xv, yv = _xy(val, self.feats, self.target)
            if len(yv) > 10:
                self.resid_sd = float(np.std(self.predict(val.loc[Xv.index]) - yv, ddof=1))


# ---------------------------------------------------------------------------
# Baselines
# ---------------------------------------------------------------------------
class HomeRate(Model):
    name, kind, complexity = "home_rate_baseline", "prob", 0

    def fit(self, train, val):
        y = train[self.target].dropna()
        neutral = train.loc[y.index, "neutral"] == 1
        self.p_home = float(y[~neutral].mean())
        self.params = {"p_home": self.p_home}
        return self

    def predict(self, df):
        return np.where(df["neutral"] == 1, 0.5, self.p_home)


class MeanBaseline(Model):
    name, kind, complexity = "mean_baseline", "reg", 0

    def fit(self, train, val):
        y = train[self.target].dropna()
        nn = train.loc[y.index, "neutral"] == 1
        self.mu_home, self.mu_neutral = float(y[~nn].mean()), float(y[nn].mean()) if nn.any() else float(y.mean())
        if self.target == "margin":
            self.mu_neutral = 0.0
        self._set_resid(val)
        return self

    def predict(self, df):
        return np.where(df["neutral"] == 1, self.mu_neutral, self.mu_home)


class EloProb(Model):
    """Pure rating model: Elo expected score, logistic-rescaled on training data."""

    name, kind, complexity = "elo", "prob", 1

    def fit(self, train, val):
        X, y = _xy(train, ["elo_diff"], self.target, drop_ties=True)
        self.lr = LogisticRegression(C=1e4).fit(X.values, y)
        self.params = {"coef": float(self.lr.coef_[0][0]), "intercept": float(self.lr.intercept_[0])}
        return self

    def predict(self, df):
        return self.lr.predict_proba(df[["elo_diff"]].astype(float).values)[:, 1]


class KalmanMargin(Model):
    """State-space (time-series) team strength; margin = slope * predicted margin."""

    name, kind, complexity = "kalman_state_space", "reg", 1

    def fit(self, train, val):
        X, y = _xy(train, ["kal_pred_margin"], self.target)
        self.m = Ridge(alpha=1.0).fit(X.values, y)
        self.params = {"slope": float(self.m.coef_[0]), "intercept": float(self.m.intercept_)}
        self._set_resid(val)
        return self

    def predict(self, df):
        return self.m.predict(df[["kal_pred_margin"]].astype(float).values)


# ---------------------------------------------------------------------------
# Regularised linear / GLM
# ---------------------------------------------------------------------------
def _linear_pipe(est):
    return make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), est)


class Logistic(Model):
    name, kind, complexity = "logistic_regression", "prob", 2

    def fit(self, train, val):
        X, y = _xy(train, self.feats, self.target, drop_ties=True)
        Xv, yv = _xy(val, self.feats, self.target, drop_ties=True)
        best = None
        for C in (0.003, 0.01, 0.03, 0.1, 0.3, 1.0):
            m = _linear_pipe(LogisticRegression(C=C, max_iter=2000)).fit(X, y)
            ll = log_loss(m.predict_proba(Xv)[:, 1], yv)
            if best is None or ll < best[0]:
                best = (ll, C, m)
        self.m, self.params = best[2], {"C": best[1]}
        return self

    def predict(self, df):
        return self.m.predict_proba(df[self.feats].astype(float))[:, 1]


class RidgeReg(Model):
    name, kind, complexity = "ridge_regression", "reg", 2

    def fit(self, train, val):
        X, y = _xy(train, self.feats, self.target)
        Xv, yv = _xy(val, self.feats, self.target)
        best = None
        for a in (0.1, 1, 10, 30, 100, 300, 1000):
            m = _linear_pipe(Ridge(alpha=a)).fit(X, y)
            mse = float(np.mean((m.predict(Xv) - yv) ** 2))
            if best is None or mse < best[0]:
                best = (mse, a, m)
        self.m, self.params = best[2], {"alpha": best[1]}
        self._set_resid(val)
        return self

    def predict(self, df):
        return self.m.predict(df[self.feats].astype(float))


class PoissonGLM(Model):
    """statsmodels GLM for game totals; switches to negative binomial if overdispersed."""

    name, kind, complexity = "poisson_negbin_glm", "reg", 2

    def fit(self, train, val):
        import statsmodels.api as sm

        X, y = _xy(train, self.feats, self.target)
        self.imp = SimpleImputer(strategy="median").fit(X)
        self.sc = StandardScaler().fit(self.imp.transform(X))
        Z = sm.add_constant(self.sc.transform(self.imp.transform(X)), has_constant="add")
        pois = sm.GLM(y, Z, family=sm.families.Poisson()).fit()
        dispersion = float(pois.pearson_chi2 / pois.df_resid)
        if dispersion > 1.5:
            alpha = max((dispersion - 1) / max(float(np.mean(y)), 1e-6), 1e-4)
            self.res = sm.GLM(y, Z, family=sm.families.NegativeBinomial(alpha=alpha)).fit()
            fam = "negative_binomial"
        else:
            self.res, fam = pois, "poisson"
        self.params = {"family": fam, "dispersion": dispersion}
        self._set_resid(val)
        return self

    def predict(self, df):
        import statsmodels.api as sm

        Z = sm.add_constant(self.sc.transform(self.imp.transform(df[self.feats].astype(float))), has_constant="add")
        return np.asarray(self.res.predict(Z))


# ---------------------------------------------------------------------------
# Tree ensembles (Optuna-tuned on the validation split)
# ---------------------------------------------------------------------------
class _Tuned(Model):
    complexity = 3

    def _space(self, trial) -> dict:
        raise NotImplementedError

    def _make(self, params: dict):
        raise NotImplementedError

    def _fit_one(self, est, X, y, Xv, yv):
        return est.fit(X, y)

    def _score(self, est, Xv, yv) -> float:
        if self.kind == "prob":
            return log_loss(est.predict_proba(Xv)[:, 1], yv)
        return float(np.mean((est.predict(Xv) - yv) ** 2))

    def fit(self, train, val):
        X, y = _xy(train, self.feats, self.target, drop_ties=True)
        Xv, yv = _xy(val, self.feats, self.target, drop_ties=True)
        X, Xv = self._prep(X, fit=True), self._prep(Xv)

        def objective(trial):
            est = self._fit_one(self._make(self._space(trial)), X, y, Xv, yv)
            return self._score(est, Xv, yv)

        study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=self.seed))
        study.optimize(objective, n_trials=self.n_trials, show_progress_bar=False)
        self.params = dict(study.best_params)
        self.est = self._fit_one(self._make(self.params), X, y, Xv, yv)
        self._set_resid(val)
        return self

    def _prep(self, X, fit=False):
        return X

    def predict(self, df):
        X = self._prep(df[self.feats].astype(float))
        return self.est.predict_proba(X)[:, 1] if self.kind == "prob" else self.est.predict(X)


class XGB(_Tuned):
    name = "xgboost"

    def _space(self, t):
        return {"max_depth": t.suggest_int("max_depth", 2, 5), "learning_rate": t.suggest_float("learning_rate", 0.01, 0.1, log=True),
                "n_estimators": t.suggest_int("n_estimators", 100, 600, step=50),
                "subsample": t.suggest_float("subsample", 0.6, 1.0), "colsample_bytree": t.suggest_float("colsample_bytree", 0.5, 1.0),
                "min_child_weight": t.suggest_float("min_child_weight", 1, 50, log=True),
                "reg_lambda": t.suggest_float("reg_lambda", 0.1, 50, log=True)}

    def _make(self, p):
        import xgboost as xgb

        cls = xgb.XGBClassifier if self.kind == "prob" else xgb.XGBRegressor
        return cls(**p, random_state=self.seed, n_jobs=N_JOBS, tree_method="hist", verbosity=0)


class LGBM(_Tuned):
    name = "lightgbm"

    def _space(self, t):
        return {"num_leaves": t.suggest_int("num_leaves", 4, 31), "learning_rate": t.suggest_float("learning_rate", 0.01, 0.1, log=True),
                "n_estimators": t.suggest_int("n_estimators", 100, 600, step=50),
                "min_child_samples": t.suggest_int("min_child_samples", 20, 200),
                "subsample": t.suggest_float("subsample", 0.6, 1.0), "subsample_freq": 1,
                "colsample_bytree": t.suggest_float("colsample_bytree", 0.5, 1.0),
                "reg_lambda": t.suggest_float("reg_lambda", 0.1, 50, log=True)}

    def _make(self, p):
        import lightgbm as lgb

        cls = lgb.LGBMClassifier if self.kind == "prob" else lgb.LGBMRegressor
        return cls(**p, random_state=self.seed, n_jobs=N_JOBS, verbose=-1)


class CatB(_Tuned):
    name = "catboost"

    def _space(self, t):
        return {"depth": t.suggest_int("depth", 3, 6), "learning_rate": t.suggest_float("learning_rate", 0.02, 0.15, log=True),
                "iterations": t.suggest_int("iterations", 200, 800, step=100),
                "l2_leaf_reg": t.suggest_float("l2_leaf_reg", 1, 30, log=True)}

    def _make(self, p):
        from catboost import CatBoostClassifier, CatBoostRegressor

        cls = CatBoostClassifier if self.kind == "prob" else CatBoostRegressor
        return cls(**p, random_seed=self.seed, verbose=False, thread_count=N_JOBS, allow_writing_files=False)


class RForest(_Tuned):
    name = "random_forest"

    def _space(self, t):
        return {"n_estimators": t.suggest_int("n_estimators", 200, 500, step=100),
                "max_depth": t.suggest_int("max_depth", 3, 10),
                "min_samples_leaf": t.suggest_int("min_samples_leaf", 10, 100),
                "max_features": t.suggest_float("max_features", 0.2, 0.8)}

    def _make(self, p):
        cls = RandomForestClassifier if self.kind == "prob" else RandomForestRegressor
        return cls(**p, random_state=self.seed, n_jobs=N_JOBS)

    def _prep(self, X, fit=False):
        if fit:
            self.imp = SimpleImputer(strategy="median").fit(X)
        return self.imp.transform(X)


# ---------------------------------------------------------------------------
# Bayesian hierarchical model (PyMC)
# ---------------------------------------------------------------------------
class BayesHierarchical(Model):
    """margin = hfa_team[home] * (1 - neutral) + X·beta + eps,  eps ~ StudentT.

    Team-specific home advantages are partially pooled toward the league
    mean (hierarchical prior); coefficients have a shared half-normal
    shrinkage scale. Fitted with ADVI; posterior predictive draws give the
    win probability and prediction intervals.
    """

    name, kind, complexity = "bayesian_hierarchical", "reg", 4

    def fit(self, train, val):
        import pymc as pm

        d = train[train[self.target].notna()]
        X = d[self.feats].astype(float)
        self.imp = SimpleImputer(strategy="median").fit(X)
        self.sc = StandardScaler().fit(self.imp.transform(X))
        Z = self.sc.transform(self.imp.transform(X))
        self.teams = sorted(set(d["home_team_id"]))
        tix = d["home_team_id"].map({t: i for i, t in enumerate(self.teams)}).values
        nn = 1.0 - d["neutral"].astype(float).values
        y = d[self.target].astype(float).values
        with pm.Model():
            mu_h = pm.Normal("mu_hfa", 2.5, 3.0)
            sd_h = pm.HalfNormal("sd_hfa", 2.0)
            hfa = pm.Normal("hfa", mu_h, sd_h, shape=len(self.teams))
            tau = pm.HalfNormal("tau", 2.0)
            beta = pm.Normal("beta", 0, tau, shape=Z.shape[1])
            sigma = pm.HalfNormal("sigma", 20.0)
            nu = pm.Gamma("nu", 2, 0.1)
            pm.StudentT("obs", nu=nu, mu=hfa[tix] * nn + pm.math.dot(Z, beta), sigma=sigma, observed=y)
            approx = pm.fit(n=15000, method="advi", random_seed=self.seed, progressbar=False)
            tr = approx.sample(400, random_seed=self.seed)
        post = tr.posterior
        self.beta = post["beta"].values.reshape(-1, Z.shape[1])
        self.hfa = post["hfa"].values.reshape(-1, len(self.teams))
        self.mu_hfa = post["mu_hfa"].values.reshape(-1)
        self.sigma = post["sigma"].values.reshape(-1)
        self.nu = post["nu"].values.reshape(-1)
        self.params = {"mu_hfa_mean": float(self.mu_hfa.mean()), "sd_hfa_mean": float(post["sd_hfa"].values.mean()),
                       "sigma_mean": float(self.sigma.mean()), "nu_mean": float(self.nu.mean())}
        self._set_resid(val)
        return self

    def _draws(self, df) -> np.ndarray:
        Z = self.sc.transform(self.imp.transform(df[self.feats].astype(float)))
        tmap = {t: i for i, t in enumerate(self.teams)}
        hf = np.stack([self.hfa[:, tmap[t]] if t in tmap else self.mu_hfa for t in df["home_team_id"]], axis=1)
        nn = 1.0 - df["neutral"].astype(float).values
        return hf * nn + self.beta @ Z.T  # (draws, games) of expected margin

    def predict(self, df):
        return self._draws(df).mean(axis=0)

    def predict_prob(self, df):
        mu = self._draws(df)
        sd = self.sigma[:, None]
        # Student-t predictive P(margin > 0), averaged over posterior draws
        return stats.t.cdf(mu / sd, df=self.nu[:, None]).mean(axis=0)


PROB_MODELS = [HomeRate, EloProb, Logistic, RForest, XGB, LGBM, CatB]
REG_MODELS = [MeanBaseline, KalmanMargin, RidgeReg, RForest, XGB, LGBM, CatB, BayesHierarchical]
TOTAL_MODELS = [MeanBaseline, RidgeReg, PoissonGLM, RForest, XGB, LGBM, CatB]


def candidates(target: str) -> list[type[Model]]:
    return {"home_win": PROB_MODELS, "margin": REG_MODELS, "total": TOTAL_MODELS}[target]


def build(cls: type[Model], target: str, feats: list[str], **kw) -> Model:
    m = cls(target, feats, **kw)
    if cls in (RForest, XGB, LGBM, CatB):
        m.kind = "prob" if target == "home_win" else "reg"
    return m
