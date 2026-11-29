# 해금 초견 프로 — HAEGEUM SIGHT-READING PRO (200곡)

현대 창작국악 · 고난도 초견 챌린지. `winningiron/haegeum-lounge`와는 별개의 제2 연습 사이트입니다.
공개 주소: **https://winningiron.github.io/haegeum-sightreading-pro/**

## 무엇이 들어 있나

- **오리지널 초견곡 200곡** — 기초 50 · 중급 100 · 고급 50.
  - 조표는 해금 교본 기준(E♭ > A♭ > B♭·D♭ > F·G♭)으로 배분했습니다.
  - 음역 A3(낮은 라)~C6(높은 도), 한 곡에 박자 바뀜 3번 안팎과 조바꿈을 넣었습니다.
  - 중급·고급(101~200번)에는 5/8(2+3)·7/8(2+3+2, 2+2+3)·12/8 혼합 묶음 마디가 들어 있습니다.
- **악보**: A4 세로 1페이지, 7단. `scores/NNN.png`(2093×3074) · `NNN.pdf` · `NNN.musicxml`.
  모든 악보는 **Verovio 6.4.1 + Leland** 폰트로 조판했고, 직접 도형 그리기는 쓰지 않았습니다.
- **재생 타임라인**: `scores/NNN.timeline.json` (음높이·음가·템포·박자 변화·메트로놈 클릭·예비박).
- **마디 박스**: `measure-boxes/NNN.json` (PNG 분수 좌표, 마디 하이라이트·A-B 선택용).
- **썸네일**: `scores/thumbs/NNN.png`.
- **피아노 샘플**: `assets/piano/*.mp3` — Salamander Grand Piano (CC BY 3.0). 출처는 `NOTICE`.

## 기능

- **가이드 재생**: 타임라인을 그대로 읽어 피아노로 멜로디를 재생. 템포·박자 변화 반영,
  피아노+메트로놈 / 메트로놈만 / 피아노만 3모드, 속도 0.5x~1.1x(+Speed Trainer).
- **메트로놈**: 마디 첫 박 1568Hz · 그룹 첫 박 1245Hz · 약박 1046Hz의 3단 강세.
  5/8·7/8과 101~200번의 혼합 묶음 마디는 8분음표 묶음 경계에서 클릭합니다.
- **예비박**: 첫 마디 박자(복합박자는 점4분음표 박, 혼합 묶음은 묶음 수)만큼 먼저 칩니다.
- **조율**: 기준음 A4 = 442Hz 기본(440~450Hz 선택). 기준음·으뜸음·중현·유현 재생이 모두 이 값을 따릅니다.
- **실전 테스트(🎯)**: 홈에서는 현재 필터(없으면 전체 200곡)에서 한 곡을 랜덤으로,
  곡 화면에서는 그 곡으로 시작합니다. 30초 읽기 → 신호음 + "시작하세요!" →
  **피아노·메트로놈·마디 표시 없이** 마이너스 스톱워치가 목표 시간에서 `−M:SS → 0:00`으로
  줄어들고, **"다 쳤어요"**로 일찍 끝낼 수 있습니다. 끝나면 소요 시간·목표 대비 차이를 보여주고
  연습 1회를 기록합니다(되돌리기 가능).
- **마디 표시 켬/끔**: 재생 중 마디 하이라이트를 끌 수 있습니다(`localStorage hspro-marks`).
  실전 테스트 중에는 항상 숨깁니다.
- **모바일 좌우 스와이프**: 악보를 좌우로 넘겨 이전/다음 곡. 확대(줌>1) 패닝 중과
  실전 테스트 중에는 막습니다.
- **A-B 구간 반복**, **오늘의 모의고사**(날짜 시드 3곡), **진도·메모**(localStorage, JSON 내보내기/가져오기),
  **집중 연습 뷰**, **단축키**(Space/M/←→), **PWA(오프라인)**.
- 악보에는 워터마크와 `LEE SEUNG CHUL (with AI)` 표기가 들어 있고, **MusicXML 다운로드 버튼은 없습니다**
  (PDF만 제공). MusicXML은 타임라인 생성 원본으로 서버에만 둡니다.

## 저장소 도구 (`tools/`)

| 파일 | 하는 일 | 지금 실행되나 |
|---|---|---|
| `make_timeline.py` | MusicXML → `scores/NNN.timeline.json` (200곡) | ✅ |
| `verify_timeline.py` | 타임라인 검증: 붙임줄 재타격·길이, 장식음, 정렬, 메트로놈 클릭 | ✅ |
| `extract_measure_boxes.py` | `tools/svg/NNN.svg` → `measure-boxes/NNN.json` | ✅ |
| `make_thumbs.py` | 악보 PNG → 카드 썸네일 | ✅ |
| `verify_final.py` | 악보·산출물 최종 점검 | ✅ |
| `build_scores.py` | 200곡 일괄 빌드 러너 | ❌ (`gen_scores.py` 필요) |
| `verify_grouping.py`, `verify_slur_placement.py` | 묶음·슬러 검증 | ❌ (`gen_scores.py` 필요) |

**솔직히 적어 둡니다**: 사보 생성기 `gen_scores.py`(Verovio 호출·음악 생성 규칙)는 이 저장소에
포함되어 있지 않습니다. 그래서 `build_scores.py`로 악보를 **다시 만들 수는 없습니다**. 지금 있는
MusicXML·SVG(=`tools/svg/`)에서 타임라인·마디 박스·썸네일을 다시 뽑는 것은 위 ✅ 도구로 가능합니다.

```bash
python3 tools/make_timeline.py scores      # 200곡 타임라인 재생성
python3 tools/verify_timeline.py scores    # 검증 (문제 0이면 종료 코드 0)
python3 tools/extract_measure_boxes.py     # 마디 박스 재생성 + 오버레이 확인
```

### 타임라인 규칙 (2026-11-29 수정)

- **붙임줄**: 마디를 넘어가는 타이도 하나의 음으로 합칩니다(200곡 990건). 예전에는 마디마다
  대기 상태를 지워서 마디 경계의 이어지는 음을 다시 때렸습니다(978건).
- **장식음**: `<grace/>` 3,769개를 재생에서 빼지 않고 본음표 바로 앞의 선행 타격으로 넣습니다
  (`"grace": true`).
- 검증 결과: 재타격 0건, 길이 부족 0건, 장식음 누락 0건, 메트로놈 클릭 재계산 오차 ≤ 0.001초.

## 로컬 확인

```bash
cd haegeum-sightreading-pro
python3 -m http.server 8000
# http://localhost:8000
```

## 배포

GitHub Pages(`main` 브랜치 `/ (root)`)로 배포합니다. `pieces.json`의 `version`이 자산 URL의
`?v=` 값이고, `sw.js`의 캐시 이름과 함께 올려야 새 화면이 바로 보입니다.

## 라이선스 · 출처

- 곡·악보·앱: LEE SEUNG CHUL (with AI). 개인 연습용이며 무단 복제·배포를 금합니다.
- 피아노 음색: Salamander Grand Piano Samples — Alexander Holm, CC BY 3.0.
- 조판: Verovio 6.4.1 (LGPL-3.0), Leland 폰트 (SIL OFL 1.1).
- 자세한 내용은 [`NOTICE`](NOTICE).
