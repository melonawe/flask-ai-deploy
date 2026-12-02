# 일본 생활 적합도 진단

한국인이 일본 생활에 얼마나 잘 맞는지 설문, 일본 생활 상식 퀴즈, 감정 분석으로 진단하는 Flask 웹앱.

## 로컬 실행

```bash
pip install -r requirements.txt
python app.py
```

- `DATABASE_URL`을 설정하지 않으면 프로젝트 폴더의 SQLite 파일(`responses.db`)에 저장한다.
- KOTE 감정 모델까지 쓰려면 `pip install -r requirements-model.txt` (모델 약 500MB, 메모리 1GB 이상).

## 배포 구성

| 구성 | 서비스 | 설정 |
|---|---|---|
| 웹 서버 | Render (무료 플랜, 오레곤) | `render.yaml` |
| 데이터베이스 | Neon 서버리스 PostgreSQL (무료 플랜, `aws-us-west-2`) | Render 환경 변수 `DATABASE_URL` |

### Neon 연결

1. Neon 프로젝트 `japan-life-fit`의 Connection string(pooled)을 복사한다.
2. Render 서비스의 Environment에서 `DATABASE_URL`에 넣는다. 저장하면 다시 배포된다.
3. 첫 응답이 저장될 때 `responses` 테이블이 자동으로 만들어진다. Neon에서 테이블을 따로 만들 필요는 없다.

- 연결 주소에는 비밀번호가 있으므로 저장소에 올리지 않는다.
- `postgres://`, `postgresql://` 주소는 `storage.py`가 SQLAlchemy의 psycopg 드라이버 형식으로 바꾼다. 추가 라이브러리는 필요 없다(SQLAlchemy, psycopg는 `requirements.txt`에 있음).
- Neon 무료 플랜은 쓰지 않으면 컴퓨트가 멈췄다가 접속하면 깨어나서, 오래 쉰 뒤 첫 저장은 1~2초 늦을 수 있다.

### 환경 변수

| 이름 | 설명 |
|---|---|
| `DATABASE_URL` | PostgreSQL 주소. 없으면 SQLite |
| `EMOTION_MODEL` | `off`면 KOTE 모델 대신 단어 찾기로 감정을 읽는다. 무료 플랜(512MB)에서는 `off` |

## 모델 학습

거주 경험과 만족도를 남긴 응답이 100개 이상 모이면 종합 점수 모델을 학습할 수 있다.

```bash
pip install -r requirements-train.txt
DATABASE_URL=<Neon 주소> python train.py
```

교차 검증 R²가 0.05 이상일 때만 `model.json`을 만들고, 앱은 그 파일이 있으면 가중 평균 대신 모델로 종합 점수를 계산한다.

## 데이터 출처

- KOTE 감정 모델: `searle-j/kote_for_easygoing_people`
- IPIP-FFM (Open Psychometrics, CC BY 4.0): `data/norms.json`, `scripts/build_norms.py`
- CulturalBench (CC BY 4.0): `data/culture_quiz.json`
- 일본 출입국재류관리청 「재류 외국인 기초조사」: `data/moj_survey.json`
