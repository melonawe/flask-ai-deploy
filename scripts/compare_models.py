"""성격 점수 보정 문제에서 릿지 회귀와 다른 모델을 같은 조건으로 비교한다.

    pip install -r requirements-train.txt
    python scripts/train_personality.py   # 처음 한 번: 데이터를 data/cache/ipip/에 받는다
    python scripts/compare_models.py

조건은 train_personality.py와 같다.
- 데이터: IPIP-FFM 한국·일본 응답자, 입력 8문항 → 정답 요인별 10문항 점수 4개
- 평가 1: 학습용 80% / 평가용 20% (국가 비율 유지, random_state=0)
- 평가 2: 전체 데이터 5-Fold 교차 검증 (나누는 방식에 따른 흔들림 확인)
지표는 4개 항목 평균 R²와 평균 절대 오차(MAE, 0~100점 기준)다.
결과를 화면에 출력하고 data/model_comparison.json에 저장한다. 서비스 모델은 바꾸지 않는다.
"""

import json
import os
import sys
import time
import warnings

import numpy as np
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LassoCV, LinearRegression, RidgeCV
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, StratifiedKFold, train_test_split
from sklearn.multioutput import MultiOutputRegressor
from sklearn.neighbors import KNeighborsRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from train_personality import AXES, ALPHAS, features, full_scores, load_rows, short_scores, usable  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "model_comparison.json")


class ShortMean:
    """기존 방식: 항목마다 2문항 평균. 학습하지 않는다."""

    def fit(self, X, Y):
        return self

    def predict(self, X):
        cols = [(X[:, 2 * i] + X[:, 2 * i + 1]) / 2 for i in range(len(AXES))]
        return (np.column_stack(cols) - 1) / 4 * 100

    def get_params(self, deep=True):
        return {}

    def set_params(self, **params):
        return self


class OwnItems:
    """같은 항목의 2문항만 쓰는 선형 회귀(척도 보정만 하는 모델)."""

    def fit(self, X, Y):
        self.models = [LinearRegression().fit(X[:, 2 * i:2 * i + 2], Y[:, i]) for i in range(len(AXES))]
        return self

    def predict(self, X):
        return np.column_stack([m.predict(X[:, 2 * i:2 * i + 2]) for i, m in enumerate(self.models)])

    def get_params(self, deep=True):
        return {}

    def set_params(self, **params):
        return self


def candidates():
    folds = KFold(n_splits=5, shuffle=True, random_state=0)
    return [
        ("기존: 2문항 평균", "학습 없음", ShortMean()),
        ("같은 항목 2문항 선형 보정", "선형", OwnItems()),
        ("일반 선형 회귀 (OLS)", "선형", LinearRegression()),
        ("릿지 회귀 (서비스 모델)", "선형 + L2", RidgeCV(alphas=ALPHAS, cv=folds)),
        ("라쏘 회귀", "선형 + L1", MultiOutputRegressor(LassoCV(cv=folds, random_state=0))),
        ("K-최근접 이웃 (k=25)", "거리 기반", make_pipeline(StandardScaler(), KNeighborsRegressor(n_neighbors=25))),
        ("랜덤 포레스트", "트리 앙상블", RandomForestRegressor(n_estimators=300, min_samples_leaf=10, random_state=0, n_jobs=-1)),
        ("그래디언트 부스팅", "트리 앙상블", MultiOutputRegressor(HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, random_state=0))),
        ("신경망 (MLP 32-16)", "딥러닝 계열", make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(32, 16), alpha=1e-3, max_iter=2000, early_stopping=True, random_state=0))),
    ]


def scores(Y, P):
    P = np.clip(P, 0, 100)
    r2 = float(np.mean([r2_score(Y[:, i], P[:, i]) for i in range(Y.shape[1])]))
    mae = float(np.mean([mean_absolute_error(Y[:, i], P[:, i]) for i in range(Y.shape[1])]))
    return r2, mae


def main():
    warnings.filterwarnings("ignore")
    rows = [row for row in load_rows() if usable(row)]
    country = np.array([row["country"] for row in rows])
    X = np.array([features(row) for row in rows], dtype=float)
    Y = np.array([full_scores(row) for row in rows])
    assert np.allclose(ShortMean().predict(X), np.array([short_scores(row) for row in rows]))
    X_tr, X_te, Y_tr, Y_te, c_tr, _ = train_test_split(X, Y, country, test_size=0.2, random_state=0, stratify=country)
    print(f"응답자 {len(rows)}명 (학습 {len(X_tr)}, 평가 {len(X_te)})\n")
    print(f"{'모델':28s} {'평가 R²':>8s} {'평가 MAE':>9s} {'5-Fold R² (평균±표준편차)':>26s} {'학습 시간':>9s}")

    results = []
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=1)
    for name, kind, model in candidates():
        start = time.perf_counter()
        fitted = clone(model) if hasattr(model, "get_params") else model
        fitted.fit(X_tr, Y_tr)
        seconds = time.perf_counter() - start
        r2, mae = scores(Y_te, fitted.predict(X_te))
        fold_r2 = []
        for tr, te in cv.split(X, country):
            m = clone(model)
            m.fit(X[tr], Y[tr])
            fold_r2.append(scores(Y[te], m.predict(X[te]))[0])
        results.append({
            "model": name, "kind": kind,
            "test_r2": round(r2, 3), "test_mae": round(mae, 2),
            "cv_r2_mean": round(float(np.mean(fold_r2)), 3), "cv_r2_std": round(float(np.std(fold_r2)), 3),
            "fit_seconds": round(seconds, 3),
        })
        print(f"{name:28s} {r2:8.3f} {mae:9.2f} {np.mean(fold_r2):17.3f} ± {np.std(fold_r2):.3f} {seconds:8.2f}s")

    # 만족도 모델처럼 학습 데이터가 적을 때: 학습용에서 n명만 뽑아 학습하고 같은 평가용 524명으로 평가, 30번 반복
    print(f"\n학습 데이터가 적을 때 (같은 평가용 {len(X_te)}명, 30번 반복 평균 R², 괄호는 가장 나빴던 회)")
    small_models = [m for m in candidates() if m[0] in ("일반 선형 회귀 (OLS)", "릿지 회귀 (서비스 모델)", "랜덤 포레스트", "신경망 (MLP 32-16)")]
    rng = np.random.default_rng(0)
    small = []
    print(f"{'모델':28s}" + "".join(f"{f'n={n}':>18s}" for n in (30, 50, 100, 200)))
    picks = {n: [rng.choice(len(X_tr), n, replace=False) for _ in range(30)] for n in (30, 50, 100, 200)}
    for name, _, model in small_models:
        line, entry = f"{name:28s}", {"model": name}
        for n, draws in picks.items():
            r2s = []
            for idx in draws:
                m = clone(model)
                if isinstance(m, RidgeCV):
                    m.set_params(cv=KFold(n_splits=5, shuffle=True, random_state=0))
                if hasattr(m, "steps") and isinstance(m.steps[-1][1], MLPRegressor):
                    m.set_params(mlpregressor__early_stopping=False)
                m.fit(X_tr[idx], Y_tr[idx])
                r2s.append(scores(Y_te, m.predict(X_te))[0])
            entry[f"n{n}"] = {"mean": round(float(np.mean(r2s)), 3), "worst": round(float(np.min(r2s)), 3)}
            line += f"{np.mean(r2s):11.3f} ({np.min(r2s):.2f})"
        small.append(entry)
        print(line)

    payload = {
        "task": "IPIP-FFM 성격 8문항 → 요인별 10문항 점수 4개",
        "n": len(rows), "n_train": len(X_tr), "n_test": len(X_te),
        "metrics": "4개 항목 평균 R²와 MAE(0~100점). 예측은 0~100으로 자름",
        "results": results,
        "small_samples": small,
    }
    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    print(f"\n저장했습니다: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
