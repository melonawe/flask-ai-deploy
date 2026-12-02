"""IPIP-FFM 실제 응답으로 성격 점수 보정 모델을 학습한다.

    pip install -r requirements-train.txt
    python scripts/train_personality.py

문제: 서비스는 성격 항목(먼저 다가가기, 친화성, 성실성, 정서 안정성)마다 IPIP 문항을 2개씩만
묻는다. 2문항 평균은 가능한 점수가 9가지뿐이고, 원래 검사(요인마다 10문항)의 점수와 차이가 크다.

학습: 같은 사람이 답한 IPIP-FFM 데이터에서
    입력(X) = 서비스가 묻는 8문항의 응답 (역채점한 1~5 값)
    정답(y) = 그 사람의 요인별 10문항 전체 점수 (0~100)
로 다중 출력 릿지 회귀를 학습한다. 8문항을 모두 입력으로 쓰므로, 다른 요인의 문항에 담긴 정보도
점수 추정에 쓰인다.

검증: 데이터를 학습용 80%, 평가용 20%로 나누고, 평가용 데이터에서 '2문항 평균'과 '학습 모델' 중
어느 쪽이 10문항 점수에 더 가까운지 R²와 평균 절대 오차(MAE)로 비교한다.
모든 항목에서 모델이 2문항 평균보다 나을 때만 data/personality_model.json을 저장한다.

데이터: Open Psychometrics IPIP-FFM (CC BY 4.0) 중 한국·일본 응답자. 처음 실행할 때
Hugging Face에서 받아 data/cache/ipip/에 저장하고, 다음부터는 저장한 파일을 쓴다.
"""

import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, train_test_split

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_norms import COUNTRIES, DATASET, ITEMS, KEYS, SPLITS, fetch, usable  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data", "cache", "ipip")
OUT = os.path.join(ROOT, "data", "personality_model.json")

# 성격 항목과 IPIP 요인(10문항 전체 점수의 기준)
FACTORS = {
    "social_initiative": "EXT",
    "agreeableness": "AGR",
    "conscientiousness": "CSN",
    "stability": "EST",
}
AXES = list(ITEMS)
ALPHAS = [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0]


def load_rows():
    """국가·분할마다 받은 데이터를 따로 저장해, 중간에 서버 오류로 멈춰도 다음 실행에서 이어 받는다."""
    rows = []
    for code in COUNTRIES:
        for split in SPLITS:
            path = os.path.join(CACHE_DIR, f"{code}_{split}.json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as file:
                    fetched = json.load(file)
            else:
                fetched = fetch(split, code)
                os.makedirs(CACHE_DIR, exist_ok=True)
                with open(path, "w", encoding="utf-8") as file:
                    json.dump(fetched, file)
            print(f"{code} {split}: {len(fetched)}개", flush=True)
            rows += fetched
    return rows


def to_score(mean):
    """1~5 평균을 서비스와 같은 0~100 점수로 바꾼다."""
    return (mean - 1) / 4 * 100


def features(row):
    """서비스가 묻는 8문항을 서비스와 같은 순서, 같은 역채점으로 만든다."""
    return [6 - row[col] if reverse else row[col] for axis in AXES for col, reverse in ITEMS[axis]]


def short_scores(row):
    """기존 방식: 항목마다 2문항 평균."""
    return [
        to_score(sum(6 - row[col] if reverse else row[col] for col, reverse in ITEMS[axis]) / 2)
        for axis in AXES
    ]


def full_scores(row):
    """정답: 요인마다 10문항 전체 평균 (방향은 build_norms.KEYS)."""
    result = []
    for axis in AXES:
        factor = FACTORS[axis]
        values = [
            row[f"{factor}{i}"] if KEYS[factor][i - 1] > 0 else 6 - row[f"{factor}{i}"]
            for i in range(1, 11)
        ]
        result.append(to_score(sum(values) / 10))
    return result


def percentile_table(scores):
    """0~100 정수 점수마다 '이 점수보다 낮은 사람 + 같은 점수의 절반'의 비율(%)."""
    rounded = np.clip(np.rint(scores), 0, 100).astype(int)
    n = len(rounded)
    table = {}
    for level in range(101):
        below = int((rounded < level).sum())
        same = int((rounded == level).sum())
        table[str(level)] = round((below + same / 2) / n * 100)
    return table


def main():
    rows = [row for row in load_rows() if usable(row)]
    country = np.array([row["country"] for row in rows])
    X = np.array([features(row) for row in rows], dtype=float)
    Y = np.array([full_scores(row) for row in rows])
    S = np.array([short_scores(row) for row in rows])
    print(f"사용 가능한 응답: {len(rows)}명 "
          + ", ".join(f"{code} {int((country == code).sum())}명" for code in COUNTRIES))

    X_tr, X_te, Y_tr, Y_te, S_tr, S_te = train_test_split(
        X, Y, S, test_size=0.2, random_state=0, stratify=country
    )
    model = RidgeCV(alphas=ALPHAS, cv=KFold(n_splits=5, shuffle=True, random_state=0))
    model.fit(X_tr, Y_tr)
    pred = np.clip(model.predict(X_te), 0, 100)
    print(f"교차 검증으로 고른 alpha: {model.alpha_}")
    print(f"평가용 데이터 {len(X_te)}명에서 10문항 점수와 비교:")
    print(f"  {'항목':20s} {'2문항 R²':>9s} {'모델 R²':>8s} {'2문항 MAE':>10s} {'모델 MAE':>9s}")

    metrics, better = {}, True
    for i, axis in enumerate(AXES):
        base_r2 = r2_score(Y_te[:, i], S_te[:, i])
        model_r2 = r2_score(Y_te[:, i], pred[:, i])
        base_mae = mean_absolute_error(Y_te[:, i], S_te[:, i])
        model_mae = mean_absolute_error(Y_te[:, i], pred[:, i])
        better = better and model_r2 > base_r2 and model_mae < base_mae
        metrics[axis] = {
            "short_r2": round(base_r2, 3), "model_r2": round(model_r2, 3),
            "short_mae": round(base_mae, 1), "model_mae": round(model_mae, 1),
        }
        print(f"  {axis:20s} {base_r2:9.3f} {model_r2:8.3f} {base_mae:10.1f} {model_mae:9.1f}")

    if not better:
        print("모든 항목에서 2문항 평균보다 낫지 않아 모델을 저장하지 않았습니다.")
        return 1

    # 평가가 끝났으므로, 고른 alpha로 전체 데이터를 다시 학습해 저장한다.
    final = RidgeCV(alphas=[model.alpha_]).fit(X, Y)
    fitted = np.clip(final.predict(X), 0, 100)
    norms = {}
    for code, name in COUNTRIES.items():
        mask = country == code
        norms[code] = {
            "name": name,
            "n": int(mask.sum()),
            "axes": {
                axis: {
                    "mean": round(float(Y[mask, i].mean()), 1),
                    "percentile": percentile_table(fitted[mask, i]),
                }
                for i, axis in enumerate(AXES)
            },
        }

    payload = {
        "source": "Open Psychometrics IPIP-FFM (2016-2018), Hugging Face: " + DATASET,
        "license": "CC BY 4.0",
        "target": "요인별 IPIP 10문항 전체 점수 (0~100)",
        "inputs": [f"{axis}_{index}" for axis in AXES for index in range(2)],
        "outputs": AXES,
        "alpha": float(model.alpha_),
        "intercept": [float(v) for v in final.intercept_],
        "coef": [[float(v) for v in row] for row in final.coef_],
        "n_train": len(X_tr),
        "n_test": len(X_te),
        "metrics": metrics,
        "countries": norms,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    print(f"모델을 저장했습니다: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
