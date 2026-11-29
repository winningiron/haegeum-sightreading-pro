#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""해금 초견 연습 사이트(제2 사이트) 200곡 빌드 스크립트.
Verovio 6.4.1 + Leland 렌더링. 직접 도형 그리기는 일절 하지 않는다.
~/workspace/haegeum-lounge-src/tools/gen_scores.py 의 build_piece /
validate_xml / render 를 그대로 쓰고, FONT_KR 경로만 이 VM의
NotoSansCJK-Regular.ttc 로 바꾼다.
후처리는 haegeum-gogeup-101-pretty/.src/verovio/build_101.py 로직을
일반화한 것이다:
  - trill: 고급곡은 전부 제거 후 46마디(없으면 가장 가까운 마디) 긴 음 1곳에만 부여 (기초/중급은 0개)
  - subito p와 같은 마디의 dynamics 겹침 정리 (101번 15마디식)
  - 슬러 시작점 교정: 빔 중간 시작 본슬러(number=1)를 빔 그룹 첫 음으로
    옮기고, 옮길 수 없으면 제거 (장식음 슬러 number=2는 건드리지 않음)
  - 전성 C~~~는 넣지 않는다.
venv: ~/workspace/.venv-verovio 로 실행한다.
출력: ../scores/001.png, 001.pdf, 001.musicxml ... 200.musicxml,
      ../scores/pieces.json, ../scores/validation.json
베이스: 로컬 v3 30곡(PIECES 1~30, seed 401~430)을 재배정했다.
  기초 1~10 유지, 중급 11~20 → 51~60번, 고급 21~30 → 151~160번.
  seed는 곡과 함께 이동(번호만 바뀜). 신규 170곡은 seed 501부터 순번.
  기초 11~50(40곡), 중급 61~150(90곡), 고급 161~200(40곡).
단건 재빌드: --only N (예: --only 123) — 해당 곡만 다시 만든다.
  pieces.json / validation.json 은 전체 곡을 다시 쓰지 않고, 기존 파일을
  읽어 해당 곡 항목만 교체한다(없으면 전체를 새로 쓴다).
"""
import os, sys, json, re, io, argparse
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, "/home/hatch/workspace/haegeum-lounge-src/tools")
import gen_scores
import fitz  # PDF 페이지 수 확인용

# ---------------------------------------------------------------- 200곡 패치
# (c) 올림표 조(G·D) 지원 — 라운지 gen_scores.py 원본은 건드리지 않는다.
#     gen_scores.KEY_FIFTHS에는 F(-1)·B♭(-2)·E♭(-3)·A♭(-4)·D♭(-5)·
#     G♭(-6)만 있다. 197번 G조(+1)·198번 D조(+2)는 이 dict를 프로 쪽에서
#     실행 시점에 확장해야 빌드된다. KEY_FIFTHS를 참조하는 곳
#     (PieceBuilder.set_key, build_piece의 조바꿈 출력)은 모두 dict 조회라
#     이 패치만으로 동작한다. key_alters()는 fifths>0을 SHARP_ORDER로
#     처리하므로 올림표 조표도 그려진다. (실행 전 검증은 "실행 대기".)
gen_scores.KEY_FIFTHS.update({"G": 1, "D": 2})
gen_scores.KEY_LABEL.update({"G": "G", "D": "D"})

# 으뜸음(440Hz 기준, app.js TONIC과 같은 값 + G/D). pieces.json에
# tonic/tonicLabel을 함께 넣어, app.js TONIC/KL에 G/D가 없어도 UI가
# 그대로 동작하게 한다(app.js는 x.tonic이 있으면 그것을 쓴다).
TONIC_HZ = {"Eb": (311.13, "E♭4"), "Ab": (415.30, "A♭4"),
            "Bb": (466.16, "B♭4"), "Db": (277.18, "D♭4"),
            "Gb": (369.99, "G♭4"), "F": (349.23, "F4"),
            "G": (392.00, "G4"), "D": (293.66, "D4")}
KEY_LABEL = {"Eb": "E♭", "Ab": "A♭", "Bb": "B♭", "Db": "D♭",
             "Gb": "G♭", "F": "F", "G": "G", "D": "D"}

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(BASE, "scores")
SVGDIR = os.path.join(BASE, "tools", "svg")
os.makedirs(OUTDIR, exist_ok=True)
os.makedirs(SVGDIR, exist_ok=True)

# 이 VM의 CJK 폰트 (원본 경로 /usr/share/fonts/pickle-hwp/... 는 없음)
gen_scores.FONT_KR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

DOCTYPE = ('<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 '
           'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">')
TRILL_MEASURE = 46  # 101번과 같은 기준 위치: 46마디 첫 긴 음 1곳. 없으면 가장 가까운 마디.

# 3단계: 자산 캐시 버스팅 버전. pieces.json의 version 필드와 PNG/PDF/MusicXML
# URL의 ?v=버전이 이 값을 쓴다. 악보를 다시 만들면 여기서 올린다.
# 200곡 격상(2단계): version 5. sw.js 캐시명은 hspro-v6으로 올린다.
# 4단계(슬러 재조판·피아노 샘플·헤어핀 수정): version 6. sw.js 캐시명은
# hspro-v7으로 올린다.
ASSET_VERSION = 6

WATERMARK_LINES = ["해금 초견 프로 · 개인 연습 전용", "무단 복제 금지"]
WATERMARK_FONT_SIZE = 66
WATERMARK_ALPHA = 20  # 0~255. 악보를 가리지 않을 만큼 희미하게.


def apply_watermark(canvas):
    """Verovio 렌더링이 끝난 PNG 캔버스에 PIL 폰트 렌더링으로만 희미한
    대각선 워터마크를 덧씌운다. 직접 도형 그리기는 쓰지 않는다
    (텍스트 렌더링만). 악보 위를 가로지르되 alpha가 낮아 음표가 그대로 보인다."""
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.truetype(gen_scores.FONT_KR, WATERMARK_FONT_SIZE)
    for line in WATERMARK_LINES:
        bb = draw.textbbox((0, 0), line, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        # 세 단으로 나눠 대각선 띠가 페이지 전체를 덮게 한다.
        # 두 줄은 위아래로 겹치지 않게 쌓는다 (줄마다 th+14 간격).
        li = WATERMARK_LINES.index(line)
        for k, fy in enumerate((0.28, 0.52, 0.76)):
            y = int(H * fy) + (k - 1) * (th + 26) - th // 2 + li * (th + 14)
            draw.text(((W - tw) / 2 - bb[0], y - bb[1]),
                      line, fill=(40, 40, 40, WATERMARK_ALPHA), font=font)
    overlay = overlay.rotate(-28, resample=Image.BICUBIC, center=(W / 2, H / 2))
    return Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")

# ---------------------------------------------------------------- 1단계 패치
# (a) 마지막 단 하단 여백: gen_scores.render() 안의 spread_systems()는
#     bottom=160으로 마지막 오선을 페이지 맨 아래에 두는데, 9번 45마디처럼
#     마지막 단에 subito p + 크레셴도 헤어핀이 함께 오면 오선 아래 요소가
#     SVG 페이지 높이를 넘어 반쯤 잘린다. haegeum-lounge-src의
#     gen_scores.py는 건드리지 않고, 이 스크립트에서만 spread_systems를
#     bottom=260으로 감싸서 쓴다(마지막 단이 약 100단위 위로 올라가
#     subito p 전체가 페이지 안에 들어간다. 단 사이 간격은 470->450으로
#     소폭만 줄고, 1단 위치·A4 1페이지·7단은 그대로다).
_SPREAD_ORIG = gen_scores.spread_systems


def _spread_patched(svg, page_h, top=200, bottom=260):
    return _SPREAD_ORIG(svg, page_h, top=top, bottom=bottom)


gen_scores.spread_systems = _spread_patched

# ---------------------------------------------------------------- 4단계(추가 지시 2): 혼합 박 묶음
# 라운지 gen_scores.py 원본은 건드리지 않고, 이 스크립트에서만
# PieceBuilder.make_measure와 apply_beams를 감싼다.
#   - 기본 묶음(1~100곡 유지): 5/8=3+2, 7/8=3+2+2, 12/8=3+3+3+3.
#   - 혼합 묶음(101~200곡에만 간헐 적용):
#       5/8: [2,3] / 7/8: [2,3,2], [2,2,3] /
#       12/8: [2,2,2,3,3], [3,2,2,2,3], [3,3,2,2,2], [2,2,2,2,2,2].
#   - 적용 방식(2패스): 1패스로 기본 묶음 악보(XML)를 만든 뒤, 마디별
#     리듬을 보고 혼합 묶음이 빔을 실제로 바꾸는지(보이는 빔이 있고
#     기본과 달라지는지) 따져 적용 마디를 고른다. 2패스에서 같은
#     cfg(seed 동일)로 다시 만들면 리듬·음높이는 그대로이고 빔만 바뀐다
#     (apply_beams는 난수를 쓰지 않고, 장식음·슬러는 빔보다 먼저
#     기본 경계로 정해지므로 1·2패스 간에 달라지지 않는다).
#   - 패치 범위: apply_beams가 실행되는 동안만 gen_scores.beat_bounds를
#     해당 마디의 혼합 경계로 바꾼다. add_graces(장식음 배치)는 그
#     바깥에서 기본 경계를 쓰므로 1·2패스 간 장식음 위치가 안 바뀐다.
#     슬러 시작점은 postprocess가 새 빔에 맞춰 다시 교정한다(규칙 1).
_DEFAULT_GROUPING = {"5/8": [3, 2], "7/8": [3, 2, 2], "12/8": [3, 3, 3, 3]}
_MIXED_CANDIDATES = {
    "5/8": [[2, 3]],
    "7/8": [[2, 3, 2], [2, 2, 3]],
    "12/8": [[2, 2, 2, 3, 3], [3, 2, 2, 2, 3],
             [3, 3, 2, 2, 2], [2, 2, 2, 2, 2, 2]],
}
# 전곡 누적 사용 횟수(패턴 쏠림 방지용)는 두지 않는다. 후보 선택은
# 곡 번호 + 곡 내 선택 순번으로만 정해 --only 재빌드와 전체 빌드가
# 같은 곡에 같은 패턴을 고르게 한다.


def _bounds_from_grouping(grouping):
    """8분음표 묶음 배열 -> duration 단위 경계. 8분음표 1개 = 6."""
    bounds = [0]
    for g in grouping:
        bounds.append(bounds[-1] + g * 6)
    return bounds


def _beam_groups_from_records(recs, bounds):
    """gen_scores.apply_beams의 묶음 부분만 재현한다.
    recs: {start, ntype, dot, rest, grace} 목록(마디 안 음표 순서).
    반환: 빔 묶음(레코드 인덱스 튜플) 목록. 점8분+16분 짝은 경계를
    넘어도 한 묶음으로 잇는 예외까지 같다."""
    def bindex(t0):
        for i in range(len(bounds) - 1):
            if bounds[i] <= t0 < bounds[i + 1]:
                return i
        return len(bounds) - 2

    beamable = [i for i, r in enumerate(recs)
                if not r["grace"] and not r["rest"]
                and r["ntype"] in ("eighth", "16th")]

    def rest_between(a, b):
        return any(recs[k]["rest"] for k in range(a + 1, b))

    def dot_pair(a, b):
        x, y = recs[a], recs[b]
        if x["ntype"] == "eighth" and x["dot"] and y["ntype"] == "16th":
            return True
        if x["ntype"] == "16th" and y["ntype"] == "eighth" and y["dot"]:
            return True
        return False

    groups = []
    cur = []
    for i in beamable:
        if not cur:
            cur = [i]
            continue
        prev = cur[-1]
        boundary = (bindex(recs[i]["start"]) != bindex(recs[prev]["start"])
                    or rest_between(prev, i))
        if not boundary:
            cur.append(i)
            continue
        if dot_pair(prev, i):
            cur.append(i)
            groups.append(cur)
            cur = []
            continue
        groups.append(cur)
        cur = [i]
    if cur:
        groups.append(cur)
    return [tuple(g) for g in groups]


def _measure_records(measure):
    """한 마디 <measure> -> _beam_groups_from_records용 레코드 목록."""
    recs = []
    t = 0
    for n in measure.findall("note"):
        grace = n.find("grace") is not None
        rest = n.find("rest") is not None
        dur_el = n.find("duration")
        dur = int(dur_el.text) if dur_el is not None else 0
        recs.append({"start": t, "ntype": n.findtext("type"),
                     "dot": n.find("dot") is not None,
                     "rest": rest, "grace": grace})
        if not grace:
            t += dur
    return recs


def _select_mixed_groupings(xml, cfg):
    """1패스 XML에서 혼합 묶음을 적용할 마디를 고른다. {마디: 묶음 배열}.
    규칙:
      - 101~200곡만. 1~100곡은 기본 묶음만 쓴다.
      - 후보 묶음이 기본 묶음과 빔을 다르게 만들고, 보이는 빔(2음 이상
        묶음)이 남는 마디만 대상이다.
      - 대상 마디 중 3번째마다 적용(간헐). 대상이 3개 미만인 곡은
        첫 대상 마디 1곳만 적용한다(대상 있는 곡은 최소 1곳).
      - 후보가 여러 개면 곡 번호 + 곡 내 선택 순번으로 돌려 고른다
        (예: 7/8은 짝수 곡부터 [2,3,2], 홀수 곡부터 [2,2,3]으로 시작해
        번갈아 고른다). --only 재빌드와 전체 빌드가 같은 곡에 같은
        패턴을 고르게 하기 위한 결정 규칙이다."""
    if cfg["no"] < 101:
        return {}
    meters = []
    for count, meter in cfg["sections"]:
        meters += [gen_scores.METER_LABEL[meter]] * count
    _head, root = _split_xml(xml)
    measures = root.find("part").findall("measure")
    eligible = []  # (mnum, label, [candidate tuples])
    for mi, m in enumerate(measures, 1):
        label = meters[mi - 1]
        if label not in _DEFAULT_GROUPING:
            continue
        recs = _measure_records(m)
        default_groups = _beam_groups_from_records(
            recs, _bounds_from_grouping(_DEFAULT_GROUPING[label]))
        cands = []
        for cand in _MIXED_CANDIDATES[label]:
            g = _beam_groups_from_records(recs, _bounds_from_grouping(cand))
            if g != default_groups and any(len(x) >= 2 for x in g):
                cands.append(tuple(cand))
        if cands:
            eligible.append((mi, label, cands))
    selected = [e for idx, e in enumerate(eligible) if idx % 3 == 2]
    if eligible and not selected:
        selected = [eligible[0]]
    out = {}
    for sel_idx, (mi, label, cands) in enumerate(selected):
        chosen = cands[(cfg["no"] + sel_idx) % len(cands)]
        out[mi] = list(chosen)
    return out


_BEAM_CTX = {}


def _grouping_for_measure(cfg, mnum):
    return (cfg.get("_mixed_grouping") or {}).get(mnum)


_MAKE_MEASURE_ORIG = gen_scores.PieceBuilder.make_measure


def _make_measure_patched(self, *args, **kwargs):
    mnum = args[2] if len(args) > 2 else kwargs.get("mnum")
    prev = _BEAM_CTX.get("cur")
    _BEAM_CTX["cur"] = (self.cfg, mnum)
    try:
        return _MAKE_MEASURE_ORIG(self, *args, **kwargs)
    finally:
        if prev is None:
            _BEAM_CTX.pop("cur", None)
        else:
            _BEAM_CTX["cur"] = prev


gen_scores.PieceBuilder.make_measure = _make_measure_patched

_APPLY_BEAMS_ORIG = gen_scores.apply_beams
_BEAT_BOUNDS_ORIG = gen_scores.beat_bounds


def _apply_beams_patched(items, meter):
    cur = _BEAM_CTX.get("cur")
    mixed = None
    if cur is not None:
        cfg, mnum = cur
        mixed = _grouping_for_measure(cfg, mnum)
    if mixed is None:
        return _APPLY_BEAMS_ORIG(items, meter)
    gen_scores.beat_bounds = (lambda _m, _b=_bounds_from_grouping(mixed): _b)
    try:
        return _APPLY_BEAMS_ORIG(items, meter)
    finally:
        gen_scores.beat_bounds = _BEAT_BOUNDS_ORIG


gen_scores.apply_beams = _apply_beams_patched


def _check_beams_vs_grouping(xml, cfg):
    """최종 XML의 실제 <beam> 묶음이 마디별 묶음 배열과 일치하는지 검사한다.
    {checked_measures, mismatched, detail} 반환. 점8분+16분 짝의 경계
    넘김은 apply_beams와 같은 예외로 인정한다."""
    _head, root = _split_xml(xml)
    measures = root.find("part").findall("measure")
    meters = []
    for count, meter in cfg["sections"]:
        meters += [gen_scores.METER_LABEL[meter]] * count
    mixed = cfg.get("_mixed_grouping") or {}
    checked = 0
    bad = []
    for mi, m in enumerate(measures, 1):
        label = meters[mi - 1]
        if label not in _DEFAULT_GROUPING:
            continue
        grouping = mixed.get(mi, _DEFAULT_GROUPING[label])
        bounds = _bounds_from_grouping(grouping)
        recs = _measure_records(m)
        expected = _beam_groups_from_records(recs, bounds)
        # 실제 빔: <beam number="1"> begin/continue/end 묶음 (본음만)
        actual = []
        cur = None
        for i, n in enumerate(m.findall("note")):
            if n.find("grace") is not None or n.find("rest") is not None:
                continue
            beams = {b.get("number"): b.text for b in n.findall("beam")}
            b1 = beams.get("1")
            if b1 == "begin":
                cur = [i]
                actual.append(cur)
            elif b1 in ("continue", "end"):
                if cur is None:
                    cur = [i]
                    actual.append(cur)
                else:
                    cur.append(i)
            # 빔 없는 음은 묶음에 안 들어간다
        # 인덱스 기준을 맞춘다: expected는 recs 인덱스(쉼표·장식음 포함),
        # actual은 마디 안 음표 인덱스(쉼표·장식음 포함, note 순서)이다.
        # _measure_records도 note 순서 그대로이므로 같은 기준이다.
        expected_t = [tuple(g) for g in expected if len(g) >= 2]
        actual_t = [tuple(g) for g in actual if len(g) >= 2]
        checked += 1
        if expected_t != actual_t:
            bad.append({"measure": mi, "grouping": grouping,
                        "expected": [list(g) for g in expected_t],
                        "actual": [list(g) for g in actual_t]})
    return {"checked_measures": checked, "mismatched": len(bad),
            "detail": bad[:10]}

# (b) 악보 상단 헤더: gen_scores.render() 방식(PIL로 캔버스에 직접 글자)을
#     따라, 렌더된 PNG 위쪽에 제목 줄을 한 줄 덧붙인다.
#     "9번 · 변박의 불꽃 · ♩=84" — 곡 번호·곡명·초기 템포.
#     번호 박스·크레딧 줄 아래가 아니라 맨 위에 새 줄을 넣어 1단 템포와
#     겹치지 않게 한다. PDF는 새 캔버스로 다시 만든다(A4 세로 1페이지 유지).
HEADER_EXTRA = 88
HEADER_FONT_SIZE = 40


def render_with_header(xml2, no, outdir, cfg, total):
    png_out, pdf_out, size, svg = gen_scores.render(
        xml2, no, outdir, filename=f"{no:03d}", total=total, want_svg=True)
    first_meter = cfg["sections"][0][1]
    dotted = first_meter in ((6, 8), (9, 8), (12, 8))
    bpm0 = cfg["tempos"][1]
    tempo_txt = ("♩." if dotted else "♩") + f"={bpm0}"
    line = f"{no}번 · {cfg['title']} · {tempo_txt}"
    img = Image.open(png_out).convert("RGB")
    canvas = Image.new("RGB", (img.width, img.height + HEADER_EXTRA), "white")
    canvas.paste(img, (0, HEADER_EXTRA))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(gen_scores.FONT_KR, HEADER_FONT_SIZE)
    bb = draw.textbbox((0, 0), line, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.text(((canvas.width - tw) / 2 - bb[0],
               (HEADER_EXTRA - th) / 2 - bb[1]),
              line, fill="#111111", font=font)
    canvas = apply_watermark(canvas)  # 3단계: PNG·PDF 모두에 희미한 워터마크
    canvas.save(png_out, optimize=True)
    doc = fitz.open()
    page_w, page_h = 595, 842  # A4 세로 (캔버스는 항상 세로형)
    page = doc.new_page(width=page_w, height=page_h)
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=92, subsampling=0, optimize=True)
    scale = min((page_w - 24) / canvas.width, (page_h - 24) / canvas.height)
    w, h = canvas.width * scale, canvas.height * scale
    page.insert_image(fitz.Rect((page_w - w) / 2, (page_h - h) / 2,
                                (page_w + w) / 2, (page_h + h) / 2),
                      stream=buf.getvalue())
    doc.save(pdf_out, deflate=True, garbage=4, clean=True)
    doc.close()
    return png_out, pdf_out, canvas.size, svg


# ---------------------------------------------------------------- 200곡 스펙
# 번호 체계: 기초 1~50 · 중급 51~150 · 고급 151~200.
# 베이스(로컬 v3 30곡, seed 401~430) 재배정:
#   기초 1~10 유지, 중급 11~20 → 51~60번, 고급 21~30 → 151~160번.
#   seed는 곡과 함께 이동(번호만 바뀜).
# 신규 170곡(seed 501~670): 기초 11~50(40곡), 중급 61~150(90곡),
#   고급 161~200(40곡). 제목 중복 0건(기존 30곡 제목과 전부 대조).
# grouping: 5/8·7/8 비대칭 박자의 빔 묶음 실측값(tools/make_timeline.py와
# 공유). 5/8은 3+2, 7/8은 3+2+2가 지배적이다.
# (과제 지문의 기본값 7/8=2+2+3과 다르다 — 실제 악보 빔이 3+2+2이므로
# 곡별 실측값을 쓴다. 기본값은 make_timeline.py의 GROUPING_DEFAULT 참조.)
# lines 규칙(check_line_plan): 7단, 줄당 최대 8마디, 12/8이 든 줄은 5마디
# 이하, 4/4가 든 줄은 4/4 마디 6개 이하. 신규곡 lines는 이 규칙에 맞춰
# 설계했다: 12/8 곡은 lines=[5]*7(35마디)만 쓰고, 4/4가 긴 구간을 덮는
# 줄은 6마디로 하며, 7마디 줄은 4/4 전용 줄이 되지 않게(5/8·7/8·9/8·
# 6/8·3/4 구간에) 배치했다. 마디 수는 전부 35~49마디 범위.
# 난이도 곡선(곡당 박자 구간 수=len(sections) 블록 평균):
#   1~10:1.3 / 11~20:1.5 / 21~30:1.6 / 31~40:1.7 / 41~50:1.8 /
#   51~60:1.8 / 61~70:2.0 / 71~80:2.2 / 81~90:2.4 / 91~100:2.6 /
#   101~110:2.8 / 111~120:3.0 / 121~130:3.0 / 131~140:3.2 /
#   141~150:3.2 / 151~160:3.2 / 161~170:3.4 / 171~180:3.6 /
#   181~190:3.8 / 191~200:4.0 — 블록 평균이 뒤로 갈수록 떨어지지 않는다.
#   131~150번에 단일 박자 곡 없음. 중급 후반 111~150번은 복합박·비대칭
#   변박·조바꿈 종합곡으로 채웠다.
# 조표(초기 key, 200곡 합계): E♭ 84 · A♭ 58 · B♭ 20 · D♭ 20 · F 8 ·
#   G♭ 8 · G 1(197번) · D 1(198번). G/D조는 gen_scores.KEY_FIFTHS에
#   없어(올림표 조 미지원) 빌드 전 패치가 필요하다 — 아래 KEY_FIFTHS
#   패치 주석 참조. 실행 전 검증은 "실행 대기" 항목이다.
# 기초 계단식: 1번 4분·2분음표 순차진행만 → 2번 8분음표 첫 등장 →
#   3번 6/8 복합박자 → 4번 변박(2/4→4/4) → 5번 점음표·4분쉼표 →
#   6번 8분음표+1음 장식음 → 7번 6/8+쉼표 → 8번 16분음표 →
#   9번 5/8 첫 등장 → 10번 4/4+6/8 혼합·넓은 도약으로 중급과 연결 →
#   11~20번 8분음표·점음표·쉼표 복습 → 21~30번 6/8·9/8·장식음 →
#   31~40번 16분음표·5/8·도약 → 41~50번 변박·조바꿈 첫걸음(중급 연결).
#   기초 곡은 pools(그 곡에서 배운 리듬만)로 리듬을 제한하고
#   max_interval로 도약을 제한하며, no_grace/no_acc/plain으로
#   장식음·임시표·꾸밈표를 단계적으로 푼다.
# lines_adj(기존곡): 152번·154번은 원래 lines가 check_line_plan 경고를 냈다
# (4/4 한 줄 7마디). 규칙을 지키도록 줄 나눔만 조정했고, 그 외 스펙은 그대로다.
#   152번 원래 [7,7,7,7,7,7,6] -> [8,8,6,6,8,6,6] (박자 바뀜 15마디만 줄 중간)
#   154번 원래 [7,7,7,7,7,7,6] -> [7,7,8,8,6,6,6] (조바꿈 29마디만 줄 중간;
#        29마디를 줄 첫머리에 두면 29-48마디(20마디)를 3줄에 나눌 수 없어
#        4/4 6마디 규칙과 양립 불가하므로, 줄 중간 조바꿈을 택했다)
PIECES = [
    # ---- 기초 1~10 ----
    dict(no=1, bowing=True, level="기초", key="Eb", seed=401,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 60}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "h q q", "q q h", "dh q", "w"]},
         max_interval=2, midi_range=(60, 74),
         phrase_near=True,
         no_grace=True, no_acc=True, plain=True,
         title="첫 호흡, 긴 음", tags=["4/4", "E♭"],
         mordent_upper_measures=[10], mordent_lower_measures=[20]),
    dict(no=2, bowing=True, level="기초", key="Ab", seed=402,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 66}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "h q", "q h", "e e q q", "q e e q", "dh"]},
         max_interval=2, midi_range=(60, 74),
         phrase_near=True,
         no_grace=True, no_acc=True, plain=True,
         title="세 박자의 걸음", tags=["3/4", "A♭"]),
    dict(no=3, bowing=True, level="기초", key="Eb", seed=403,
         sections=[(40, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 69}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e",
                         "dq e e e", "e e e dq"]},
         max_interval=3, midi_range=(60, 75),
         phrase_near=True,
         no_grace=True, no_acc=True, plain=True,
         title="흔들리는 여섯 박", tags=["6/8", "E♭"]),
    dict(no=4, bowing=True, level="기초", key="Bb", seed=404,
         sections=[(18, (2, 4)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 80}, dynamics={1: "mp"},
         pools={(2, 4): ["q q", "e e q", "q e e", "h"],
                (4, 4): ["q q q q", "e e q q q", "q q e e q", "h q q", "q q h"]},
         max_interval=3, midi_range=(58, 75),
         phrase_near=True,
         no_grace=True, no_acc=True, plain=True,
         title="두 박에서 네 박으로", tags=["2/4", "4/4", "B♭", "변박"]),
    dict(no=5, bowing=True, level="기초", key="Eb", seed=413,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "q de s q q", "de s e e q q",
                         "q rq q q", "h q q", "q q h", "e e q q q"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="점음표의 첫걸음", tags=["4/4", "E♭", "점음표"]),
    dict(no=6, bowing=True, level="기초", key="Ab", seed=414,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h",
                         "e e e e q", "q rq q"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[32],
         title="가벼운 여덟음표", tags=["3/4", "A♭", "장식음"]),
    dict(no=7, bowing=True, level="기초", key="Eb", seed=415,
         sections=[(40, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 69}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e",
                         "dq e e e", "e e e dq", "dq re e e", "re e e dq"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True,
         title="쉼표와 함께 걷기", tags=["6/8", "E♭"]),
    dict(no=8, bowing=True, level="기초", key="Bb", seed=416,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "e e q q q", "s s s s e e q q",
                         "q q s s s s q", "e e e e e e e e", "q e e e e q"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="열여섯음표의 파도", tags=["4/4", "B♭", "16분음표"]),
    dict(no=9, bowing=True, level="기초", key="Ab", seed=417,
         sections=[(18, (5, 8)), (24, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 19: 92}, dynamics={1: "mf"},
         pools={(5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"],
                (3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2]},
         title="다섯 박자의 모험", tags=["5/8", "3/4", "A♭", "변박"]),
    dict(no=10, bowing=True, level="기초", key="Eb", seed=418,
         sections=[(18, (4, 4)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 19: 69}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e q e e q", "q de s q q",
                         "s s s s e e q q", "q rq q q"],
                (6, 8): ["dq dq", "q e q e", "de s e dq", "dq re e e"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         mordent_measures=[36],
         title="두 세계를 잇다", tags=["4/4", "6/8", "E♭", "변박"]),
    # ---- 기초 11~20 (신규, seed 501~510: 8분음표·점음표·쉼표 복습) ----
    dict(no=11, bowing=True, level="기초", key="Eb", seed=501,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h", "e e q q q"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="새벽 바람의 노래", tags=["4/4", "E♭"]),
    dict(no=12, bowing=True, level="기초", key="Ab", seed=502,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h", "e e e e q"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="작은 별의 걸음", tags=["3/4", "A♭"]),
    dict(no=13, bowing=True, level="기초", key="Eb", seed=503,
         sections=[(18, (4, 4)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 69}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="강가의 오후", tags=["4/4", "6/8", "E♭", "변박"]),
    dict(no=14, bowing=True, level="기초", key="Bb", seed=504,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "q de s q q", "de s e e q q", "q rq q q", "h q q", "q q h"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="햇살의 오후", tags=["4/4", "B♭", "점음표"]),
    dict(no=15, bowing=True, level="기초", key="Eb", seed=505,
         sections=[(21, (3, 4)), (21, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 22: 84}, dynamics={1: "mf"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h"],
                (4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h"]},
         max_interval=4, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True,
         title="꽃잎이 지는 길", tags=["3/4", "4/4", "E♭", "변박"]),
    dict(no=16, bowing=True, level="기초", key="Ab", seed=506,
         sections=[(40, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 69}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e",
                         "dq e e e", "e e e dq", "dq re e e", "re e e dq"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True,
         title="시냇물의 노래", tags=["6/8", "A♭"]),
    dict(no=17, bowing=True, level="기초", key="Eb", seed=507,
         sections=[(18, (2, 4)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 80}, dynamics={1: "mp"},
         pools={(2, 4): ["q q", "e e q", "q e e", "h"],
                (4, 4): ["q q q q", "e e q q q", "q q e e q", "h q q", "q q h"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         no_grace=True, no_acc=True,
         title="두 박자의 춤", tags=["2/4", "4/4", "E♭", "변박"]),
    dict(no=18, bowing=True, level="기초", key="Db", seed=508,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "h q", "q h", "e e q q", "q e e q", "dh", "q rq q"]},
         max_interval=3, midi_range=(58, 76),
         phrase_near=True,
         grace_p=0.2,
         title="달빛 아래서", tags=["3/4", "D♭", "장식음"]),
    dict(no=19, bowing=True, level="기초", key="Eb", seed=509,
         sections=[(21, (4, 4)), (21, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 22: 88}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "q de s q q", "q rq q q", "e e q q q", "h q q"],
                (3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="저녁 노을의 노래", tags=["4/4", "3/4", "E♭", "변박"]),
    dict(no=20, bowing=True, level="기초", key="Ab", seed=510,
         sections=[(18, (6, 8)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 19: 80}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"],
                (4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h", "q de s q q"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="바람 따라 걷는 길", tags=["6/8", "4/4", "A♭", "변박"]),
    # ---- 기초 21~30 (신규, seed 511~520: 6/8·9/8·장식음) ----
    dict(no=21, bowing=True, level="기초", key="Eb", seed=511,
         sections=[(18, (6, 8)), (24, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 19: 76}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"],
                (9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e", "q e dq dq"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="구름 위의 산책", tags=["6/8", "9/8", "E♭", "변박"]),
    dict(no=22, bowing=True, level="기초", key="Ab", seed=512,
         sections=[(40, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 69}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e",
                         "dq e e e", "e e e dq", "dq re e e", "re e e dq"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="숲속의 아침", tags=["6/8", "A♭"]),
    dict(no=23, bowing=True, level="기초", key="Bb", seed=513,
         sections=[(18, (5, 8)), (24, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 19: 92}, dynamics={1: "mf"},
         pools={(5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"],
                (3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2]},
         title="다섯 박자의 노래", tags=["5/8", "3/4", "B♭", "변박"]),
    dict(no=24, bowing=True, level="기초", key="Eb", seed=514,
         sections=[(21, (4, 4)), (21, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 22: 69}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "q de s q q", "h q q"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "de s e dq"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="물결 따라", tags=["4/4", "6/8", "E♭", "변박"]),
    dict(no=25, bowing=True, level="기초", key="Db", seed=515,
         sections=[(35, (12, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63}, dynamics={1: "mp"},
         pools={(12, 8): ["dq dq dq dq", "q e q e dq dq", "dq q e dq dq"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         no_grace=True,
         title="열두 박자의 강", tags=["12/8", "D♭"]),
    dict(no=26, bowing=True, level="기초", key="Eb", seed=516,
         sections=[(18, (9, 8)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 19: 88}, dynamics={1: "mf"},
         pools={(9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e"],
                (4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="아홉 박자의 춤", tags=["9/8", "4/4", "E♭", "변박"]),
    dict(no=27, bowing=True, level="기초", key="Ab", seed=517,
         sections=[(21, (3, 4)), (21, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 22: 84}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h", "e e e e q"],
                (5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2]},
         title="별이 뜨는 밤", tags=["3/4", "5/8", "A♭", "변박"]),
    dict(no=28, bowing=True, level="기초", key="Bb", seed=518,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "e e q q q", "s s s s e e q q",
                         "q q s s s s q", "e e e e e e e e", "q e e e e q"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2,
         title="빗방울의 춤", tags=["4/4", "B♭", "16분음표"]),
    dict(no=29, bowing=True, level="기초", key="Eb", seed=519,
         sections=[(18, (6, 8)), (24, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 19: 76}, dynamics={1: "mf"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"],
                (9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e", "q e dq dq"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2,
         title="산골짜기의 노래", tags=["6/8", "9/8", "E♭", "변박"]),
    dict(no=30, bowing=True, level="기초", key="Eb", seed=520,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h",
                         "e e e e q", "q rq q"]},
         max_interval=4, midi_range=(58, 77),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[32],
         title="고요한 호수", tags=["3/4", "E♭", "장식음"]),
    # ---- 기초 31~40 (신규, seed 521~530: 16분음표·5/8·도약) ----
    dict(no=31, bowing=True, level="기초", key="Eb", seed=521,
         sections=[(18, (7, 8)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 19: 69}, dynamics={1: "mf"},
         pools={(7, 8): ["dq q q", "dq e e q", "q e e e q", "dq e e e e", "dq q e e"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2, grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 산책", tags=["7/8", "6/8", "E♭", "변박"]),
    dict(no=32, bowing=True, level="기초", key="Ab", seed=522,
         sections=[(21, (4, 4)), (21, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 22: 84}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "q de s q q", "h q q"],
                (5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.35, grouping={"5/8": [3, 2]},
         title="들판의 바람", tags=["4/4", "5/8", "A♭", "변박"]),
    dict(no=33, bowing=True, level="기초", key="Eb", seed=523,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e q q q", "s s s s e e q q",
                         "q q s s s s q", "e e e e e e e e", "q e e e e q"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2,
         title="새들의 합창", tags=["4/4", "E♭", "16분음표"]),
    dict(no=34, bowing=True, level="기초", key="Bb", seed=524,
         sections=[(15, (6, 8)), (20, (12, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 69, 16: 63}, dynamics={1: "mp"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"],
                (12, 8): ["dq dq dq dq", "q e q e dq dq", "dq q e dq dq"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2,
         title="강물이 흐르는 곳", tags=["6/8", "12/8", "B♭", "변박"]),
    dict(no=35, bowing=True, level="기초", key="Eb", seed=525,
         sections=[(21, (9, 8)), (21, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 22: 69}, dynamics={1: "mf"},
         pools={(9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e", "q e dq dq"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2,
         title="높은 산의 노래", tags=["9/8", "6/8", "E♭", "변박"]),
    dict(no=36, bowing=True, level="기초", key="Ab", seed=526,
         sections=[(18, (5, 8)), (24, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 19: 88}, dynamics={1: "mf"},
         pools={(5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"],
                (7, 8): ["dq q q", "dq e e q", "q e e e q", "dq e e e e", "dq q e e"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="두 개의 리듬", tags=["5/8", "7/8", "A♭", "변박"]),
    dict(no=37, bowing=True, level="기초", key="Db", seed=527,
         sections=[(40, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 69}, dynamics={1: "mp"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e",
                         "dq e e e", "e e e dq", "dq re e e", "re e e dq"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[30],
         title="안개의 아침", tags=["6/8", "D♭", "장식음"]),
    dict(no=38, bowing=True, level="기초", key="Eb", seed=528,
         sections=[(18, (3, 4)), (24, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 19: 76}, dynamics={1: "mf"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h", "e e e e q"],
                (9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2,
         title="꽃이 피는 계절", tags=["3/4", "9/8", "E♭", "변박"]),
    dict(no=39, bowing=True, level="기초", key="Ab", seed=529,
         sections=[(21, (4, 4)), (21, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 22: 88}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "q de s q q", "s s s s e e q q"],
                (7, 8): ["dq q q", "dq e e q", "q e e e q", "dq e e e e", "dq q e e"]},
         max_interval=5, midi_range=(57, 79),
         phrase_near=True,
         grace_p=0.2, grouping={"7/8": [3, 2, 2]},
         title="바람의 일곱 박자", tags=["4/4", "7/8", "A♭", "변박"]),
    dict(no=40, bowing=True, level="기초", key="Eb", seed=530,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e q q q", "s s s s e e q q",
                         "q q s s s s q", "e e e e e e e e", "q de s q q"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[36],
         title="기초의 문턱", tags=["4/4", "E♭", "16분음표"]),
    # ---- 기초 41~50 (신규, seed 531~540: 변박·조바꿈 첫걸음, 중급 연결) ----
    dict(no=41, bowing=True, level="기초", key="Eb", seed=531,
         sections=[(18, (4, 4)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 19: 69}, dynamics={1: "mf"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "q de s q q", "h q q"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "de s e dq"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2,
         title="중급으로 가는 길", tags=["4/4", "6/8", "E♭", "변박"]),
    dict(no=42, bowing=True, level="기초", key="Ab", seed=532,
         sections=[(21, (3, 4)), (21, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 22: 84}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "e e q q", "q e e q", "h q", "q h", "e e e e q"],
                (5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2]},
         title="새로운 박자의 문", tags=["3/4", "5/8", "A♭", "변박"]),
    dict(no=43, bowing=True, level="기초", key="Eb", seed=533,
         sections=[(18, (6, 8)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 19: 80}, dynamics={1: "mf"}, key_changes={19: "Ab"},
         pools={(6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"],
                (4, 4): ["q q q q", "e e e e q q", "q q e e q", "h q q", "q q h"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2,
         title="조바꿈의 첫걸음", tags=["6/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=44, bowing=True, level="기초", key="Bb", seed=534,
         sections=[(42, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76}, dynamics={1: "mp"},
         pools={(3, 4): ["q q q", "h q", "q h", "e e q q", "q e e q", "dh", "q rq q"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[32],
         title="가을 들판", tags=["3/4", "B♭", "장식음"]),
    dict(no=45, bowing=True, level="기초", key="Eb", seed=535,
         sections=[(18, (7, 8)), (24, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 19: 76}, dynamics={1: "mf"},
         pools={(7, 8): ["dq q q", "dq e e q", "q e e e q", "dq e e e e", "dq q e e"],
                (9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e", "q e dq dq"]},
         max_interval=6, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, grouping={"7/8": [3, 2, 2]},
         title="일곱 박자와 아홉 박자", tags=["7/8", "9/8", "E♭", "변박"]),
    dict(no=46, bowing=True, level="기초", key="Ab", seed=536,
         sections=[(21, (5, 8)), (21, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 22: 88}, dynamics={1: "mf"},
         pools={(5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"],
                (7, 8): ["dq q q", "dq e e q", "q e e e q", "dq e e e e", "dq q e e"]},
         max_interval=6, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="비대칭의 놀이", tags=["5/8", "7/8", "A♭", "변박"]),
    dict(no=47, bowing=True, level="기초", key="Eb", seed=537,
         sections=[(18, (9, 8)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 19: 69}, dynamics={1: "mf"}, key_changes={19: "Bb"},
         pools={(9, 8): ["dq dq dq", "dq q e dq", "q e q e dq", "dq dq q e"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"]},
         max_interval=6, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2,
         title="아홉 박자의 여행", tags=["9/8", "6/8", "E♭", "B♭", "변박", "조바꿈"]),
    dict(no=48, bowing=True, level="기초", key="F", seed=538,
         sections=[(15, (12, 8)), (20, (6, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 16: 69}, dynamics={1: "mp"},
         pools={(12, 8): ["dq dq dq dq", "q e q e dq dq", "dq q e dq dq"],
                (6, 8): ["dq dq", "q e q e", "q e dq", "dq q e", "dq e e e", "e e e dq"]},
         max_interval=5, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2,
         title="열두 박자의 아침", tags=["12/8", "6/8", "F", "변박"]),
    dict(no=49, bowing=True, level="기초", key="Ab", seed=539,
         sections=[(42, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84}, dynamics={1: "mp"},
         pools={(4, 4): ["q q q q", "e e q q q", "s s s s e e q q",
                         "q q s s s s q", "e e e e e e e e", "q de s q q"]},
         max_interval=6, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, mordent_measures=[36],
         title="겨울의 노래", tags=["4/4", "A♭", "16분음표"]),
    dict(no=50, bowing=True, level="기초", key="Eb", seed=540,
         sections=[(18, (4, 4)), (24, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 19: 84}, dynamics={1: "mf"}, key_changes={19: "Ab"},
         pools={(4, 4): ["q q q q", "e e e e q q", "q q e e q", "q de s q q", "h q q"],
                (5, 8): ["dq q", "dq e e", "q e q", "q e e e", "rdq q"]},
         max_interval=6, midi_range=(57, 80),
         phrase_near=True,
         grace_p=0.2, grouping={"5/8": [3, 2]},
         title="기초의 마지막 장", tags=["4/4", "5/8", "E♭", "A♭", "변박", "조바꿈"]),
    # ---- 중급 61~70 (신규, seed 541~550) ----
    dict(no=61, bowing=True, level="중급", key="Eb", seed=541,
         sections=[(21, (5, 8)), (21, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 22: 92}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[15, 38], grouping={"5/8": [3, 2]},
         title="새벽의 다섯 박자", tags=["5/8", "3/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=62, bowing=True, level="중급", key="Ab", seed=542,
         sections=[(21, (7, 8)), (21, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 22: 69}, dynamics={1: "mp"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2]},
         title="안개 낀 일곱 박자", tags=["7/8", "6/8", "A♭", "변박"]),
    dict(no=63, bowing=True, level="중급", key="Bb", seed=543,
         sections=[(24, (9, 8)), (18, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Eb"},
         subito=[18, 38],
         title="높은 하늘의 아홉 박자", tags=["9/8", "4/4", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=64, bowing=True, level="중급", key="Eb", seed=544,
         sections=[(20, (12, 8)), (15, (6, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 21: 69}, dynamics={1: "mp"}, key_changes={21: "Ab"},
         subito=[16, 30],
         title="열두 박자의 흐름", tags=["12/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=65, bowing=True, level="중급", key="Db", seed=545,
         sections=[(18, (6, 8)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 88}, dynamics={1: "mp"}, key_changes={19: "Ab"},
         title="여섯 박자의 춤", tags=["6/8", "4/4", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=66, bowing=True, level="중급", key="Ab", seed=546,
         sections=[(24, (5, 8)), (24, (7, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 25: 88}, dynamics={1: "mf"},
         subito=[16, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯과 일곱의 춤", tags=["5/8", "7/8", "A♭", "변박"]),
    dict(no=67, bowing=True, level="중급", key="Eb", seed=547,
         sections=[(24, (4, 4)), (18, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 25: 84}, dynamics={1: "mf"}, key_changes={25: "Db"},
         grouping={"5/8": [3, 2]},
         title="네 박자에서 다섯 박자로", tags=["4/4", "5/8", "E♭", "D♭", "변박", "조바꿈"]),
    dict(no=68, bowing=True, level="중급", key="F", seed=548,
         sections=[(18, (7, 8)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 19: 69}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 오후", tags=["7/8", "6/8", "F", "변박"]),
    dict(no=69, bowing=True, level="중급", key="Ab", seed=549,
         sections=[(24, (9, 8)), (18, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Db"},
         subito=[18, 36],
         title="아홉 박자의 오후", tags=["9/8", "4/4", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=70, bowing=True, level="중급", key="Eb", seed=550,
         sections=[(20, (6, 8)), (20, (3, 4))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 72, 21: 92}, dynamics={1: "mp"},
         title="저녁의 여섯 박자", tags=["6/8", "3/4", "E♭", "변박"]),
    # ---- 중급 71~80 (신규, seed 551~560) ----
    dict(no=71, bowing=True, level="중급", key="Eb", seed=551,
         sections=[(21, (5, 8)), (21, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 22: 92}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[15, 38], grouping={"5/8": [3, 2]},
         title="다섯 박자의 아침", tags=["5/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=72, bowing=True, level="중급", key="Ab", seed=552,
         sections=[(21, (7, 8)), (21, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 22: 92}, dynamics={1: "mp"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 아침", tags=["7/8", "3/4", "A♭", "변박"]),
    dict(no=73, bowing=True, level="중급", key="Bb", seed=553,
         sections=[(20, (12, 8)), (15, (6, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 21: 69}, dynamics={1: "mp"}, key_changes={21: "Eb"},
         subito=[16, 30],
         title="열두 박자의 새벽길", tags=["12/8", "6/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=74, bowing=True, level="중급", key="Eb", seed=554,
         sections=[(14, (4, 4)), (14, (6, 8)), (14, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 69, 29: 92}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         title="세 가지 박자의 정원", tags=["4/4", "6/8", "3/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=75, bowing=True, level="중급", key="Db", seed=555,
         sections=[(24, (9, 8)), (24, (7, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Ab"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2]},
         title="아홉과 일곱의 만남", tags=["9/8", "7/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=76, bowing=True, level="중급", key="Ab", seed=556,
         sections=[(18, (6, 8)), (24, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 84}, dynamics={1: "mp"},
         grouping={"5/8": [3, 2]},
         title="여섯 박자와 다섯 박자", tags=["6/8", "5/8", "A♭", "변박"]),
    dict(no=77, bowing=True, level="중급", key="Eb", seed=557,
         sections=[(24, (4, 4)), (18, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 25: 76}, dynamics={1: "mf"}, key_changes={25: "Bb"},
         title="네 박자의 바람", tags=["4/4", "9/8", "E♭", "B♭", "변박", "조바꿈"]),
    dict(no=78, bowing=True, level="중급", key="Gb", seed=558,
         sections=[(14, (7, 8)), (14, (5, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 84, 29: 69}, dynamics={1: "f"}, key_changes={15: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="세 가지 변박의 춤", tags=["7/8", "5/8", "6/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=79, bowing=True, level="중급", key="Ab", seed=559,
         sections=[(20, (3, 4)), (20, (6, 8))], lines=[6, 6, 6, 6, 6, 5, 5],
         tempos={1: 92, 21: 69}, dynamics={1: "mp"},
         title="세 박자의 저녁", tags=["3/4", "6/8", "A♭", "변박"]),
    dict(no=80, bowing=True, level="중급", key="Eb", seed=560,
         sections=[(21, (5, 8)), (21, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 22: 92}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         grouping={"5/8": [3, 2]},
         title="다섯 박자의 저녁", tags=["5/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    # ---- 중급 81~90 (신규, seed 561~570) ----
    dict(no=81, bowing=True, level="중급", key="Eb", seed=561,
         sections=[(21, (7, 8)), (21, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 22: 92}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 바람", tags=["7/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=82, bowing=True, level="중급", key="Ab", seed=562,
         sections=[(14, (5, 8)), (14, (3, 4)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 92, 29: 69}, dynamics={1: "mp"}, key_changes={29: "Eb"},
         subito=[16, 36], grouping={"5/8": [3, 2]},
         title="다섯 박자의 정원", tags=["5/8", "3/4", "6/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=83, bowing=True, level="중급", key="Bb", seed=563,
         sections=[(20, (12, 8)), (15, (9, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 21: 76}, dynamics={1: "mp"},
         title="열두 박자의 정원", tags=["12/8", "9/8", "B♭", "변박"]),
    dict(no=84, bowing=True, level="중급", key="Eb", seed=564,
         sections=[(14, (9, 8)), (14, (4, 4)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 88, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Db"},
         grouping={"5/8": [3, 2]},
         title="아홉 박자의 정원", tags=["9/8", "4/4", "5/8", "E♭", "D♭", "변박", "조바꿈"]),
    dict(no=85, bowing=True, level="중급", key="Db", seed=565,
         sections=[(18, (6, 8)), (24, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 88}, dynamics={1: "mp"}, key_changes={19: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="여섯 박자의 바람", tags=["6/8", "7/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=86, bowing=True, level="중급", key="Ab", seed=566,
         sections=[(14, (3, 4)), (14, (7, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 88, 29: 92}, dynamics={1: "mf"}, key_changes={29: "Bb"},
         subito=[14, 38], grouping={"7/8": [3, 2, 2]},
         title="세 박자의 바람", tags=["3/4", "7/8", "4/4", "A♭", "B♭", "변박", "조바꿈"]),
    dict(no=87, bowing=True, level="중급", key="Eb", seed=567,
         sections=[(21, (5, 8)), (21, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 22: 69}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2]},
         title="다섯 박자의 바람", tags=["5/8", "6/8", "E♭", "변박"]),
    dict(no=88, bowing=True, level="중급", key="F", seed=568,
         sections=[(14, (7, 8)), (14, (6, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 69, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Bb"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="변박의 정원", tags=["7/8", "6/8", "5/8", "F", "B♭", "변박", "조바꿈"]),
    dict(no=89, bowing=True, level="중급", key="Ab", seed=569,
         sections=[(24, (9, 8)), (18, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 92}, dynamics={1: "mf"}, key_changes={25: "Eb"},
         title="아홉 박자의 바람", tags=["9/8", "3/4", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=90, bowing=True, level="중급", key="Eb", seed=570,
         sections=[(20, (4, 4)), (15, (12, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 92, 21: 63}, dynamics={1: "mp"},
         title="네 박자에서 열두 박자로", tags=["4/4", "12/8", "E♭", "변박"]),
    # ---- 중급 91~100 (신규, seed 571~580) ----
    dict(no=91, bowing=True, level="중급", key="Eb", seed=571,
         sections=[(14, (5, 8)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 88, 29: 69}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯·일곱·여섯의 춤", tags=["5/8", "7/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=92, bowing=True, level="중급", key="Ab", seed=572,
         sections=[(24, (9, 8)), (18, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Db"},
         title="아홉 박자의 강", tags=["9/8", "4/4", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=93, bowing=True, level="중급", key="Bb", seed=573,
         sections=[(14, (4, 4)), (14, (5, 8)), (14, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 84, 29: 92}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         grouping={"5/8": [3, 2]},
         title="네 박자의 정원", tags=["4/4", "5/8", "3/4", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=94, bowing=True, level="중급", key="Eb", seed=574,
         sections=[(14, (6, 8)), (14, (9, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 76, 29: 88}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"7/8": [3, 2, 2]},
         title="여섯·아홉·일곱의 강", tags=["6/8", "9/8", "7/8", "E♭", "변박"]),
    dict(no=95, bowing=True, level="중급", key="Db", seed=575,
         sections=[(18, (7, 8)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 19: 69}, dynamics={1: "mp"}, key_changes={19: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 강", tags=["7/8", "6/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=96, bowing=True, level="중급", key="Ab", seed=576,
         sections=[(14, (3, 4)), (14, (4, 4)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 92, 29: 84}, dynamics={1: "mf"}, key_changes={29: "Eb"},
         grouping={"5/8": [3, 2]},
         title="세 박자의 강", tags=["3/4", "4/4", "5/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=97, bowing=True, level="중급", key="Eb", seed=577,
         sections=[(20, (12, 8)), (15, (6, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 21: 69}, dynamics={1: "mp"},
         subito=[16, 30],
         title="열두 박자의 바다", tags=["12/8", "6/8", "E♭", "변박"]),
    dict(no=98, bowing=True, level="중급", key="Gb", seed=578,
         sections=[(14, (7, 8)), (14, (5, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 84, 29: 76}, dynamics={1: "f"}, key_changes={15: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="변박의 바다", tags=["7/8", "5/8", "9/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=99, bowing=True, level="중급", key="Ab", seed=579,
         sections=[(14, (5, 8)), (14, (6, 8)), (14, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 69, 29: 92}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2]},
         title="다섯 박자의 바다", tags=["5/8", "6/8", "3/4", "A♭", "변박"]),
    dict(no=100, bowing=True, level="중급", key="Eb", seed=580,
         sections=[(21, (4, 4)), (21, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 22: 88}, dynamics={1: "mf"}, key_changes={22: "Bb"},
         grouping={"7/8": [3, 2, 2]},
         title="네 박자의 바다", tags=["4/4", "7/8", "E♭", "B♭", "변박", "조바꿈"]),
    # ---- 중급 101~110 (신규, seed 581~590: 복합박·비대칭·조바꿈 종합) ----
    dict(no=101, bowing=True, level="중급", key="Eb", seed=581,
         sections=[(14, (5, 8)), (14, (3, 4)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 92, 29: 88}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 산", tags=["5/8", "3/4", "7/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=102, bowing=True, level="중급", key="Ab", seed=582,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 92, 29: 69}, dynamics={1: "mf"}, key_changes={29: "Eb"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 산", tags=["7/8", "4/4", "6/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=103, bowing=True, level="중급", key="Bb", seed=583,
         sections=[(24, (9, 8)), (18, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 69}, dynamics={1: "mf"}, key_changes={25: "Eb"},
         title="아홉 박자의 산", tags=["9/8", "6/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=104, bowing=True, level="중급", key="Eb", seed=584,
         sections=[(14, (6, 8)), (14, (5, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 84, 29: 76}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"5/8": [3, 2]},
         title="여섯 박자의 산", tags=["6/8", "5/8", "9/8", "E♭", "변박"]),
    dict(no=105, bowing=True, level="중급", key="Db", seed=585,
         sections=[(14, (9, 8)), (14, (7, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 88, 29: 92}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="아홉·일곱의 산", tags=["9/8", "7/8", "4/4", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=106, bowing=True, level="중급", key="Ab", seed=586,
         sections=[(14, (4, 4)), (14, (6, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 69, 29: 84}, dynamics={1: "mf"}, key_changes={29: "Db"},
         grouping={"5/8": [3, 2]},
         title="네 박자의 산", tags=["4/4", "6/8", "5/8", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=107, bowing=True, level="중급", key="Eb", seed=587,
         sections=[(20, (12, 8)), (15, (9, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 21: 76}, dynamics={1: "mp"},
         subito=[16, 30],
         title="열두 박자의 산", tags=["12/8", "9/8", "E♭", "변박"]),
    dict(no=108, bowing=True, level="중급", key="Gb", seed=588,
         sections=[(14, (7, 8)), (14, (9, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 76, 29: 84}, dynamics={1: "f"}, key_changes={15: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="변박의 산", tags=["7/8", "9/8", "5/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=109, bowing=True, level="중급", key="Ab", seed=589,
         sections=[(14, (3, 4)), (14, (5, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 84, 29: 88}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="세 박자의 산", tags=["3/4", "5/8", "7/8", "A♭", "변박"]),
    dict(no=110, bowing=True, level="중급", key="Eb", seed=590,
         sections=[(14, (5, 8)), (14, (7, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 88, 29: 92}, dynamics={1: "mf"}, key_changes={29: "Bb"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯·일곱의 산", tags=["5/8", "7/8", "4/4", "E♭", "B♭", "변박", "조바꿈"]),
    # ---- 중급 111~120 (신규, seed 591~600: 복합박·비대칭·조바꿈 종합곡) ----
    dict(no=111, bowing=True, level="중급", key="Eb", seed=591,
         sections=[(14, (5, 8)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 88, 29: 69}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯·일곱·여섯의 숲", tags=["5/8", "7/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=112, bowing=True, level="중급", key="Ab", seed=592,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 92, 29: 76}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 숲", tags=["7/8", "4/4", "9/8", "A♭", "변박"]),
    dict(no=113, bowing=True, level="중급", key="Bb", seed=593,
         sections=[(14, (9, 8)), (14, (5, 8)), (14, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 84, 29: 92}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         grouping={"5/8": [3, 2]},
         title="아홉 박자의 숲", tags=["9/8", "5/8", "3/4", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=114, bowing=True, level="중급", key="Eb", seed=594,
         sections=[(14, (6, 8)), (14, (9, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 76, 29: 84}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"5/8": [3, 2]},
         title="여섯 박자의 숲", tags=["6/8", "9/8", "5/8", "E♭", "변박"]),
    dict(no=115, bowing=True, level="중급", key="Db", seed=595,
         sections=[(14, (4, 4)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 88, 29: 69}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="네 박자의 숲", tags=["4/4", "7/8", "6/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=116, bowing=True, level="중급", key="Ab", seed=596,
         sections=[(14, (3, 4)), (14, (6, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 69, 29: 76}, dynamics={1: "mp"},
         title="세 박자의 숲", tags=["3/4", "6/8", "9/8", "A♭", "변박"]),
    dict(no=117, bowing=True, level="중급", key="Eb", seed=597,
         sections=[(14, (5, 8)), (14, (4, 4)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 92, 29: 88}, dynamics={1: "mf"}, key_changes={29: "Db"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 숲", tags=["5/8", "4/4", "7/8", "E♭", "D♭", "변박", "조바꿈"]),
    dict(no=118, bowing=True, level="중급", key="Eb", seed=598,
         sections=[(14, (7, 8)), (14, (5, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 84, 29: 92}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱·다섯의 숲", tags=["7/8", "5/8", "4/4", "E♭", "변박"]),
    dict(no=119, bowing=True, level="중급", key="Ab", seed=599,
         sections=[(14, (9, 8)), (14, (6, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 69, 29: 88}, dynamics={1: "mf"}, key_changes={29: "Eb"},
         grouping={"7/8": [3, 2, 2]},
         title="아홉 박자의 들", tags=["9/8", "6/8", "7/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=120, bowing=True, level="중급", key="Eb", seed=600,
         sections=[(12, (12, 8)), (12, (6, 8)), (11, (9, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 13: 69, 25: 76}, dynamics={1: "mp"},
         subito=[14, 30],
         title="열두 박자의 숲", tags=["12/8", "6/8", "9/8", "E♭", "변박"]),
    # ---- 중급 121~130 (신규, seed 601~610: 복합박·비대칭·조바꿈 종합곡) ----
    dict(no=121, bowing=True, level="중급", key="Eb", seed=601,
         sections=[(14, (5, 8)), (14, (3, 4)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 92, 29: 88}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 길", tags=["5/8", "3/4", "7/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=122, bowing=True, level="중급", key="Ab", seed=602,
         sections=[(14, (7, 8)), (14, (6, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 69, 29: 84}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 길", tags=["7/8", "6/8", "5/8", "A♭", "변박"]),
    dict(no=123, bowing=True, level="중급", key="Bb", seed=603,
         sections=[(14, (9, 8)), (14, (4, 4)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 92, 29: 88}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         grouping={"7/8": [3, 2, 2]},
         title="아홉 박자의 길", tags=["9/8", "4/4", "7/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=124, bowing=True, level="중급", key="Eb", seed=604,
         sections=[(14, (6, 8)), (14, (5, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 84, 29: 76}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"5/8": [3, 2]},
         title="여섯 박자의 길", tags=["6/8", "5/8", "9/8", "E♭", "변박"]),
    dict(no=125, bowing=True, level="중급", key="Db", seed=605,
         sections=[(14, (4, 4)), (14, (9, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 76, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         grouping={"5/8": [3, 2]},
         title="네 박자의 길", tags=["4/4", "9/8", "5/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=126, bowing=True, level="중급", key="Ab", seed=606,
         sections=[(14, (3, 4)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 88, 29: 69}, dynamics={1: "mp"},
         grouping={"7/8": [3, 2, 2]},
         title="세 박자의 길", tags=["3/4", "7/8", "6/8", "A♭", "변박"]),
    dict(no=127, bowing=True, level="중급", key="Eb", seed=607,
         sections=[(14, (5, 8)), (14, (9, 8)), (14, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 76, 29: 92}, dynamics={1: "mf"}, key_changes={29: "Bb"},
         grouping={"5/8": [3, 2]},
         title="다섯·아홉의 길", tags=["5/8", "9/8", "3/4", "E♭", "B♭", "변박", "조바꿈"]),
    dict(no=128, bowing=True, level="중급", key="F", seed=608,
         sections=[(14, (7, 8)), (14, (3, 4)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 92, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Bb"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 여정", tags=["7/8", "3/4", "5/8", "F", "B♭", "변박", "조바꿈"]),
    dict(no=129, bowing=True, level="중급", key="Ab", seed=609,
         sections=[(14, (9, 8)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 88, 29: 69}, dynamics={1: "mf"}, key_changes={29: "Eb"},
         grouping={"7/8": [3, 2, 2]},
         title="아홉 박자의 여정", tags=["9/8", "7/8", "6/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=130, bowing=True, level="중급", key="Eb", seed=610,
         sections=[(12, (12, 8)), (12, (9, 8)), (11, (6, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 13: 76, 25: 69}, dynamics={1: "mp"},
         subito=[14, 30],
         title="열두 박자의 길", tags=["12/8", "9/8", "6/8", "E♭", "변박"]),
    # ---- 중급 131~140 (신규, seed 611~620: 단일 박자 곡 없음) ----
    dict(no=131, bowing=True, level="중급", key="Eb", seed=611,
         sections=[(14, (5, 8)), (14, (7, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 88, 29: 92}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 항해", tags=["5/8", "7/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=132, bowing=True, level="중급", key="Ab", seed=612,
         sections=[(14, (7, 8)), (14, (9, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 76, 29: 69}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 항해", tags=["7/8", "9/8", "6/8", "A♭", "변박"]),
    dict(no=133, bowing=True, level="중급", key="Eb", seed=613,
         sections=[(14, (9, 8)), (14, (5, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 84, 29: 88}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="아홉 박자의 항해", tags=["9/8", "5/8", "7/8", "E♭", "변박"]),
    dict(no=134, bowing=True, level="중급", key="Db", seed=614,
         sections=[(12, (6, 8)), (12, (5, 8)), (12, (7, 8)), (12, (3, 4))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 69, 13: 84, 25: 88, 37: 92}, dynamics={1: "mf"}, key_changes={13: "Ab"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 항해", tags=["6/8", "5/8", "7/8", "3/4", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=135, bowing=True, level="중급", key="Eb", seed=615,
         sections=[(14, (4, 4)), (14, (6, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 69, 29: 76}, dynamics={1: "mf"}, key_changes={29: "Bb"},
         title="네 박자의 항해", tags=["4/4", "6/8", "9/8", "E♭", "B♭", "변박", "조바꿈"]),
    dict(no=136, bowing=True, level="중급", key="Ab", seed=616,
         sections=[(14, (3, 4)), (14, (5, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 84, 29: 76}, dynamics={1: "mp"},
         grouping={"5/8": [3, 2]},
         title="세 박자의 항해", tags=["3/4", "5/8", "9/8", "A♭", "변박"]),
    dict(no=137, bowing=True, level="중급", key="Eb", seed=617,
         sections=[(14, (6, 8)), (14, (7, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 88, 29: 84}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="여섯 박자의 항해", tags=["6/8", "7/8", "5/8", "E♭", "변박"]),
    dict(no=138, bowing=True, level="중급", key="Gb", seed=618,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 92, 29: 84}, dynamics={1: "f"}, key_changes={15: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 등대", tags=["7/8", "4/4", "5/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=139, bowing=True, level="중급", key="Ab", seed=619,
         sections=[(14, (5, 8)), (14, (6, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 69, 29: 88}, dynamics={1: "mf"}, key_changes={29: "Eb"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 등대", tags=["5/8", "6/8", "7/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=140, bowing=True, level="중급", key="Eb", seed=620,
         sections=[(12, (9, 8)), (12, (7, 8)), (12, (5, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 13: 88, 25: 84, 37: 69}, dynamics={1: "mf"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="네 가지 변박의 등대", tags=["9/8", "7/8", "5/8", "6/8", "E♭", "변박"]),
    # ---- 중급 141~150 (신규, seed 621~630: 단일 박자 곡 없음) ----
    dict(no=141, bowing=True, level="중급", key="Eb", seed=621,
         sections=[(14, (5, 8)), (14, (7, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 88, 29: 76}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 별", tags=["5/8", "7/8", "9/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=142, bowing=True, level="중급", key="Ab", seed=622,
         sections=[(11, (7, 8)), (10, (4, 4)), (11, (6, 8)), (10, (5, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 92, 22: 69, 33: 84}, dynamics={1: "mf"}, key_changes={22: "Eb"},
         subito=[18, 38], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="네 가지 박자의 별", tags=["7/8", "4/4", "6/8", "5/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=143, bowing=True, level="중급", key="Bb", seed=623,
         sections=[(14, (9, 8)), (14, (4, 4)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 92, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         grouping={"5/8": [3, 2]},
         title="아홉 박자의 별", tags=["9/8", "4/4", "5/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=144, bowing=True, level="중급", key="Eb", seed=624,
         sections=[(14, (6, 8)), (14, (9, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 69, 15: 76, 29: 88}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"7/8": [3, 2, 2]},
         title="여섯 박자의 별", tags=["6/8", "9/8", "7/8", "E♭", "변박"]),
    dict(no=145, bowing=True, level="중급", key="Db", seed=625,
         sections=[(11, (5, 8)), (10, (7, 8)), (11, (4, 4)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 12: 88, 22: 92, 33: 69}, dynamics={1: "mf"}, key_changes={12: "Ab"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 달", tags=["5/8", "7/8", "4/4", "6/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=146, bowing=True, level="중급", key="Ab", seed=626,
         sections=[(14, (3, 4)), (14, (6, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 69, 29: 84}, dynamics={1: "mp"},
         grouping={"5/8": [3, 2]},
         title="세 박자의 별", tags=["3/4", "6/8", "5/8", "A♭", "변박"]),
    dict(no=147, bowing=True, level="중급", key="Eb", seed=627,
         sections=[(14, (7, 8)), (14, (5, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 84, 29: 76}, dynamics={1: "mf"}, key_changes={29: "Db"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 별", tags=["7/8", "5/8", "9/8", "E♭", "D♭", "변박", "조바꿈"]),
    dict(no=148, bowing=True, level="중급", key="Db", seed=628,
         sections=[(14, (4, 4)), (14, (7, 8)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 88, 29: 76}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="네 박자의 별", tags=["4/4", "7/8", "9/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=149, bowing=True, level="중급", key="Ab", seed=629,
         sections=[(14, (5, 8)), (14, (9, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 15: 76, 29: 69}, dynamics={1: "mf"},
         subito=[16, 38], grouping={"5/8": [3, 2]},
         title="다섯 박자의 달", tags=["5/8", "9/8", "6/8", "A♭", "변박"]),
    dict(no=150, bowing=True, level="중급", key="Eb", seed=630,
         sections=[(12, (12, 8)), (12, (7, 8)), (11, (5, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63, 13: 88, 25: 84}, dynamics={1: "mp"},
         subito=[14, 30], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="열두 박자의 별", tags=["12/8", "7/8", "5/8", "E♭", "변박"]),
    # ---- 중급 51~60 (v3 11~14번 재배정, 스펙·seed 그대로) ----
    dict(no=51, bowing=True, level="중급", key="Eb", seed=405,
         sections=[(21, (5, 8)), (28, (3, 4))], lines=[7, 7, 7, 7, 7, 7, 7],
         tempos={1: 84, 22: 92}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[15, 45], grouping={"5/8": [3, 2]},
         title="다섯 박의 파도", tags=["5/8", "3/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=52, bowing=True, level="중급", key="Ab", seed=406,
         sections=[(21, (7, 8)), (28, (6, 8))], lines=[7, 7, 7, 7, 7, 7, 7],
         tempos={1: 88, 22: 69}, dynamics={1: "mp"},
         subito=[15, 40], grouping={"7/8": [3, 2, 2]},
         title="일곱 박의 미로", tags=["7/8", "6/8", "A♭", "변박"]),
    dict(no=53, bowing=True, level="중급", key="Db", seed=407,
         sections=[(24, (9, 8)), (24, (4, 4))], lines=[8, 8, 8, 6, 6, 6, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Ab"},
         subito=[20, 40],
         title="아홉 박의 질주", tags=["9/8", "4/4", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=54, bowing=True, level="중급", key="Bb", seed=408,
         sections=[(35, (12, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63}, dynamics={1: "mp"}, key_changes={21: "Eb"},
         subito=[18, 30],
         title="열두 박의 물결", tags=["12/8", "B♭", "E♭", "조바꿈"]),
    dict(no=55, bowing=True, level="중급", key="Eb", seed=419,
         sections=[(18, (6, 8)), (24, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 72, 19: 88}, dynamics={1: "mp"}, key_changes={19: "Ab"},
         title="여섯 박에서 네 박으로", tags=["6/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=56, bowing=True, level="중급", key="Ab", seed=420,
         sections=[(18, (5, 8)), (24, (3, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 19: 92}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2]},
         title="다섯 박의 춤", tags=["5/8", "3/4", "A♭", "변박"]),
    dict(no=57, bowing=True, level="중급", key="Db", seed=421,
         sections=[(24, (9, 8)), (18, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 25: 88}, dynamics={1: "mf"}, key_changes={25: "Ab"},
         title="아홉 박의 비행", tags=["9/8", "4/4", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=58, bowing=True, level="중급", key="Bb", seed=422,
         sections=[(35, (12, 8))], lines=[5, 5, 5, 5, 5, 5, 5],
         tempos={1: 63}, dynamics={1: "mp"}, key_changes={21: "Eb"},
         title="열두 박의 심연", tags=["12/8", "B♭", "E♭", "조바꿈"]),
    dict(no=59, bowing=True, level="중급", key="F", seed=423,
         sections=[(18, (7, 8)), (24, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 19: 69}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2]},
         title="일곱 박의 문턱", tags=["7/8", "6/8", "F", "변박"]),
    dict(no=60, bowing=True, level="중급", key="Ab", seed=424,
         sections=[(24, (4, 4)), (18, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 25: 84}, dynamics={1: "mf"}, key_changes={25: "Db"},
         grouping={"5/8": [3, 2]},
         title="조바꿈의 다리", tags=["4/4", "5/8", "A♭", "D♭", "변박", "조바꿈"]),
    # ---- 고급 151~160 (v3 21~24번 재배정, 스펙·seed 그대로) ----
    dict(no=151, bowing=True, level="고급", key="Eb", seed=409,
         sections=[(14, (5, 8)), (14, (3, 4)), (14, (5, 8)), (6, (4, 4))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 15: 96, 29: 84, 43: 100}, dynamics={1: "mf"},
         key_changes={29: "Ab"}, subito=[15, 45], grouping={"5/8": [3, 2]},
         title="변박의 불꽃", tags=["5/8", "3/4", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=152, bowing=True, level="고급", key="Ab", seed=410,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (7, 8)), (6, (4, 4))],
         lines=[8, 8, 6, 6, 8, 6, 6], lines_original=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 88, 15: 92, 29: 88, 43: 100}, dynamics={1: "f"},
         key_changes={29: "Db"}, subito=[12, 38], grouping={"7/8": [3, 2, 2]},
         title="엇박의 도전", tags=["7/8", "4/4", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=153, bowing=True, level="고급", key="Db", seed=411,
         sections=[(14, (5, 8)), (14, (7, 8)), (20, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 15: 88, 29: 72}, dynamics={1: "mf"},
         key_changes={29: "Ab"}, subito=[18, 40],
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="조바꿈의 파도", tags=["5/8", "7/8", "6/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=154, bowing=True, level="고급", key="Gb", seed=412,
         sections=[(14, (7, 8)), (14, (5, 8)), (20, (4, 4))],
         lines=[7, 7, 8, 8, 6, 6, 6], lines_original=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 80, 15: 84, 29: 92}, dynamics={1: "f"},
         key_changes={29: "Db"}, subito=[14, 36],
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="종합 챌린지", tags=["7/8", "5/8", "4/4", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=155, bowing=True, level="고급", key="Eb", seed=425,
         sections=[(14, (5, 8)), (14, (7, 8)), (20, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 15: 88, 29: 72}, dynamics={1: "mf"},
         key_changes={29: "Ab"}, subito=[18, 40],
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="변박의 미로", tags=["5/8", "7/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=156, bowing=True, level="고급", key="Ab", seed=426,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (7, 8)), (6, (4, 4))],
         lines=[8, 8, 6, 6, 8, 6, 6],
         tempos={1: 88, 15: 92, 29: 88, 43: 100}, dynamics={1: "f"},
         key_changes={29: "Bb"}, subito=[12, 38], grouping={"7/8": [3, 2, 2]},
         title="엇박의 회오리", tags=["7/8", "4/4", "A♭", "B♭", "변박", "조바꿈"]),
    dict(no=157, bowing=True, level="고급", key="F", seed=427,
         sections=[(14, (9, 8)), (14, (5, 8)), (20, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 15: 84, 29: 72}, dynamics={1: "mf"},
         key_changes={29: "Bb"}, subito=[18, 40],
         grouping={"5/8": [3, 2]},
         title="아홉 박의 불꽃", tags=["9/8", "5/8", "6/8", "F", "B♭", "변박", "조바꿈"]),
    dict(no=158, bowing=True, level="고급", key="Gb", seed=428,
         sections=[(20, (12, 8)), (24, (7, 8))],
         lines=[5, 5, 5, 5, 8, 8, 8],
         tempos={1: 63, 21: 88}, dynamics={1: "mp"},
         key_changes={21: "Db"}, subito=[14, 36],
         grouping={"7/8": [3, 2, 2]},
         title="심연의 파도", tags=["12/8", "7/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=159, bowing=True, level="고급", key="Db", seed=429,
         sections=[(14, (5, 8)), (14, (3, 4)), (20, (7, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 15: 96, 29: 88}, dynamics={1: "mf"},
         key_changes={15: "Ab"}, subito=[18, 40],
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="세 박자의 변주", tags=["5/8", "3/4", "7/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=160, bowing=True, level="고급", key="Gb", seed=430,
         sections=[(14, (7, 8)), (14, (5, 8)), (18, (4, 4))],
         lines=[7, 7, 7, 7, 6, 6, 6],
         tempos={1: 80, 15: 84, 29: 92}, dynamics={1: "f"},
         key_changes={29: "Db"}, subito=[14, 36],
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="최종 챌린지", tags=["7/8", "5/8", "4/4", "G♭", "D♭", "변박", "조바꿈"]),
    # ---- 고급 161~170 (신규, seed 631~640) ----
    dict(no=161, bowing=True, level="고급", key="Eb", seed=631,
         sections=[(14, (5, 8)), (14, (3, 4)), (20, (7, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 15: 96, 29: 88}, dynamics={1: "mf"}, key_changes={29: "Ab"},
         subito=[15, 45], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="타오르는 변박", tags=["5/8", "3/4", "7/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=162, bowing=True, level="고급", key="Ab", seed=632,
         sections=[(11, (7, 8)), (10, (4, 4)), (11, (7, 8)), (10, (4, 4))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 92, 22: 88, 33: 100}, dynamics={1: "f"}, key_changes={12: "Db"},
         subito=[12, 38], grouping={"7/8": [3, 2, 2]},
         title="엇박의 불꽃", tags=["7/8", "4/4", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=163, bowing=True, level="고급", key="Bb", seed=633,
         sections=[(14, (5, 8)), (14, (7, 8)), (20, (6, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 15: 88, 29: 72}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="조바꿈의 불꽃", tags=["5/8", "7/8", "6/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=164, bowing=True, level="고급", key="Eb", seed=634,
         sections=[(14, (7, 8)), (14, (5, 8)), (14, (4, 4))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 15: 84, 29: 92}, dynamics={1: "f"}, key_changes={29: "Ab"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="불꽃의 도전", tags=["7/8", "5/8", "4/4", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=165, bowing=True, level="고급", key="Db", seed=635,
         sections=[(12, (5, 8)), (12, (7, 8)), (12, (6, 8)), (12, (9, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 13: 88, 25: 72, 37: 76}, dynamics={1: "mf"}, key_changes={25: "Ab"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="조바꿈의 미로", tags=["5/8", "7/8", "6/8", "9/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=166, bowing=True, level="고급", key="Ab", seed=636,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 92, 29: 88}, dynamics={1: "f"}, key_changes={15: "Bb"},
         subito=[12, 38], grouping={"7/8": [3, 2, 2]},
         title="엇박의 미로", tags=["7/8", "4/4", "A♭", "B♭", "변박", "조바꿈"]),
    dict(no=167, bowing=True, level="고급", key="Eb", seed=637,
         sections=[(12, (9, 8)), (12, (5, 8)), (12, (6, 8)), (12, (7, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 13: 84, 25: 72, 37: 88}, dynamics={1: "mf"}, key_changes={37: "Ab"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 횃불", tags=["9/8", "5/8", "6/8", "7/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=168, bowing=True, level="고급", key="F", seed=638,
         sections=[(14, (9, 8)), (14, (5, 8)), (20, (6, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 15: 84, 29: 72}, dynamics={1: "mf"}, key_changes={15: "Bb"},
         subito=[18, 40], grouping={"5/8": [3, 2]},
         title="아홉 박자의 횃불", tags=["9/8", "5/8", "6/8", "F", "B♭", "변박", "조바꿈"]),
    dict(no=169, bowing=True, level="고급", key="Ab", seed=639,
         sections=[(14, (5, 8)), (14, (3, 4)), (20, (7, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 92, 15: 96, 29: 88}, dynamics={1: "mf"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="세 박자의 횃불", tags=["5/8", "3/4", "7/8", "A♭", "변박"]),
    dict(no=170, bowing=True, level="고급", key="Eb", seed=640,
         sections=[(11, (7, 8)), (10, (5, 8)), (11, (4, 4)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 80, 12: 84, 22: 92, 33: 72}, dynamics={1: "f"}, key_changes={22: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="마지막 횃불", tags=["7/8", "5/8", "4/4", "6/8", "E♭", "D♭", "변박", "조바꿈"]),
    # ---- 고급 171~180 (신규, seed 641~650) ----
    dict(no=171, bowing=True, level="고급", key="Eb", seed=641,
         sections=[(11, (5, 8)), (10, (7, 8)), (11, (4, 4)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 12: 88, 22: 92, 33: 69}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[15, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 파도", tags=["5/8", "7/8", "4/4", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=172, bowing=True, level="고급", key="Ab", seed=642,
         sections=[(14, (7, 8)), (14, (9, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 76, 29: 84}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 파도", tags=["7/8", "9/8", "5/8", "A♭", "변박"]),
    dict(no=173, bowing=True, level="고급", key="Bb", seed=643,
         sections=[(11, (9, 8)), (10, (4, 4)), (11, (5, 8)), (10, (7, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 12: 92, 22: 84, 33: 88}, dynamics={1: "mf"}, key_changes={12: "Eb"},
         subito=[16, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="아홉 박자의 파도", tags=["9/8", "4/4", "5/8", "7/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=174, bowing=True, level="고급", key="Eb", seed=644,
         sections=[(12, (6, 8)), (12, (9, 8)), (12, (7, 8)), (12, (5, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 69, 13: 76, 25: 88, 37: 84}, dynamics={1: "mf"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="여섯 박자의 파도", tags=["6/8", "9/8", "7/8", "5/8", "E♭", "변박"]),
    dict(no=175, bowing=True, level="고급", key="Db", seed=645,
         sections=[(14, (4, 4)), (14, (7, 8)), (14, (6, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 15: 88, 29: 69}, dynamics={1: "mf"}, key_changes={15: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="네 박자의 파도", tags=["4/4", "7/8", "6/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=176, bowing=True, level="고급", key="Ab", seed=646,
         sections=[(11, (3, 4)), (10, (5, 8)), (11, (7, 8)), (10, (9, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 12: 84, 22: 88, 33: 76}, dynamics={1: "mp"}, key_changes={33: "Eb"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="세 박자의 파도", tags=["3/4", "5/8", "7/8", "9/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=177, bowing=True, level="고급", key="Eb", seed=647,
         sections=[(14, (5, 8)), (14, (6, 8)), (20, (7, 8))], lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 15: 69, 29: 88}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 물결", tags=["5/8", "6/8", "7/8", "E♭", "변박"]),
    dict(no=178, bowing=True, level="고급", key="F", seed=648,
         sections=[(12, (7, 8)), (12, (5, 8)), (12, (9, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 88, 13: 84, 25: 76, 37: 69}, dynamics={1: "mf"}, key_changes={13: "Bb"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="변박의 파도", tags=["7/8", "5/8", "9/8", "6/8", "F", "B♭", "변박", "조바꿈"]),
    dict(no=179, bowing=True, level="고급", key="Ab", seed=649,
         sections=[(11, (7, 8)), (10, (6, 8)), (11, (5, 8)), (10, (4, 4))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 69, 22: 84, 33: 92}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 물결", tags=["7/8", "6/8", "5/8", "4/4", "A♭", "변박"]),
    dict(no=180, bowing=True, level="고급", key="Eb", seed=650,
         sections=[(14, (9, 8)), (14, (7, 8)), (14, (5, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 88, 29: 84}, dynamics={1: "mf"}, key_changes={15: "Db"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="아홉 박자의 물결", tags=["9/8", "7/8", "5/8", "E♭", "D♭", "변박", "조바꿈"]),
    # ---- 고급 181~190 (신규, seed 651~660) ----
    dict(no=181, bowing=True, level="고급", key="Eb", seed=651,
         sections=[(12, (5, 8)), (12, (3, 4)), (12, (7, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 13: 92, 25: 88, 37: 69}, dynamics={1: "mf"}, key_changes={13: "Ab"},
         subito=[15, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 회오리", tags=["5/8", "3/4", "7/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=182, bowing=True, level="고급", key="Ab", seed=652,
         sections=[(11, (7, 8)), (10, (9, 8)), (11, (4, 4)), (10, (5, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 76, 22: 92, 33: 84}, dynamics={1: "f"}, key_changes={22: "Db"},
         subito=[12, 38], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 회오리", tags=["7/8", "9/8", "4/4", "5/8", "A♭", "D♭", "변박", "조바꿈"]),
    dict(no=183, bowing=True, level="고급", key="Bb", seed=653,
         sections=[(14, (9, 8)), (14, (5, 8)), (14, (7, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 15: 84, 29: 88}, dynamics={1: "mf"}, key_changes={15: "Eb"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="아홉 박자의 회오리", tags=["9/8", "5/8", "7/8", "B♭", "E♭", "변박", "조바꿈"]),
    dict(no=184, bowing=True, level="고급", key="Eb", seed=654,
         sections=[(12, (6, 8)), (12, (7, 8)), (12, (9, 8)), (12, (5, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 69, 13: 88, 25: 76, 37: 84}, dynamics={1: "mf"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="여섯 박자의 회오리", tags=["6/8", "7/8", "9/8", "5/8", "E♭", "변박"]),
    dict(no=185, bowing=True, level="고급", key="Db", seed=655,
         sections=[(11, (4, 4)), (10, (7, 8)), (11, (6, 8)), (10, (9, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 12: 88, 22: 69, 33: 76}, dynamics={1: "mf"}, key_changes={12: "Ab"},
         grouping={"7/8": [3, 2, 2]},
         title="네 박자의 회오리", tags=["4/4", "7/8", "6/8", "9/8", "D♭", "A♭", "변박", "조바꿈"]),
    dict(no=186, bowing=True, level="고급", key="Ab", seed=656,
         sections=[(12, (5, 8)), (12, (6, 8)), (12, (7, 8)), (12, (3, 4))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 13: 69, 25: 88, 37: 92}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="다섯 박자의 회오리", tags=["5/8", "6/8", "7/8", "3/4", "A♭", "변박"]),
    dict(no=187, bowing=True, level="고급", key="Eb", seed=657,
         sections=[(14, (7, 8)), (14, (4, 4)), (14, (9, 8))], lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 15: 92, 29: 76}, dynamics={1: "f"}, key_changes={15: "Bb"},
         subito=[12, 38], grouping={"7/8": [3, 2, 2]},
         title="일곱 박자의 도전", tags=["7/8", "4/4", "9/8", "E♭", "B♭", "변박", "조바꿈"]),
    dict(no=188, bowing=True, level="고급", key="Eb", seed=658,
         sections=[(11, (9, 8)), (10, (5, 8)), (11, (7, 8)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 12: 84, 22: 88, 33: 69}, dynamics={1: "mf"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="아홉 박자의 도전", tags=["9/8", "5/8", "7/8", "6/8", "E♭", "변박"]),
    dict(no=189, bowing=True, level="고급", key="Ab", seed=659,
         sections=[(11, (7, 8)), (10, (4, 4)), (11, (5, 8)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 92, 22: 84, 33: 69}, dynamics={1: "mf"}, key_changes={22: "Eb"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱·다섯의 도전", tags=["7/8", "4/4", "5/8", "6/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=190, bowing=True, level="고급", key="Eb", seed=660,
         sections=[(12, (5, 8)), (12, (7, 8)), (12, (6, 8)), (12, (9, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 13: 88, 25: 69, 37: 76}, dynamics={1: "mf"}, key_changes={37: "Ab"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 도전", tags=["5/8", "7/8", "6/8", "9/8", "E♭", "A♭", "변박", "조바꿈"]),
    # ---- 고급 191~200 (신규, seed 661~670: 4구간 종합, 197번 G조·198번 D조) ----
    # 197번 G조·198번 D조 주의: gen_scores.KEY_FIFTHS에는 F·B♭·E♭·A♭·D♭·
    # G♭만 있다. G(+1)·D(+2)는 빌드 전 KEY_FIFTHS 패치가 필요하다(아래 패치
    # 주석 참조). app.js TONIC/KL에도 G/D가 없어 pieces.json에 tonic을
    # 함께 넣어 UI가 그대로 동작하게 한다(main() 참조).
    dict(no=191, bowing=True, level="고급", key="Eb", seed=661,
         sections=[(11, (5, 8)), (10, (7, 8)), (11, (4, 4)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 84, 12: 88, 22: 92, 33: 69}, dynamics={1: "mf"}, key_changes={22: "Ab"},
         subito=[15, 38], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 가지 박자의 정점", tags=["5/8", "7/8", "4/4", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
    dict(no=192, bowing=True, level="고급", key="Ab", seed=662,
         sections=[(12, (7, 8)), (12, (9, 8)), (12, (5, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 88, 13: 76, 25: 84, 37: 69}, dynamics={1: "mf"},
         grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="일곱 박자의 정점", tags=["7/8", "9/8", "5/8", "6/8", "A♭", "변박"]),
    dict(no=193, bowing=True, level="고급", key="Eb", seed=663,
         sections=[(11, (9, 8)), (10, (4, 4)), (11, (7, 8)), (10, (5, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 76, 12: 92, 22: 88, 33: 84}, dynamics={1: "mf"}, key_changes={12: "Db"},
         subito=[16, 38], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="아홉 박자의 정점", tags=["9/8", "4/4", "7/8", "5/8", "E♭", "D♭", "변박", "조바꿈"]),
    dict(no=194, bowing=True, level="고급", key="Ab", seed=664,
         sections=[(12, (6, 8)), (12, (5, 8)), (12, (7, 8)), (12, (9, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 69, 13: 84, 25: 88, 37: 76}, dynamics={1: "mp"}, key_changes={37: "Eb"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="여섯 박자의 정점", tags=["6/8", "5/8", "7/8", "9/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=195, bowing=True, level="고급", key="Eb", seed=665,
         sections=[(11, (4, 4)), (10, (6, 8)), (11, (5, 8)), (10, (7, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 12: 69, 22: 84, 33: 88}, dynamics={1: "mf"},
         grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="네 박자의 정점", tags=["4/4", "6/8", "5/8", "7/8", "E♭", "변박"]),
    dict(no=196, bowing=True, level="고급", key="Gb", seed=666,
         sections=[(12, (7, 8)), (12, (5, 8)), (12, (9, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 80, 13: 84, 25: 76, 37: 69}, dynamics={1: "f"}, key_changes={13: "Db"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="변박의 정점", tags=["7/8", "5/8", "9/8", "6/8", "G♭", "D♭", "변박", "조바꿈"]),
    dict(no=197, bowing=True, level="고급", key="G", seed=667,
         sections=[(11, (4, 4)), (10, (3, 4)), (11, (6, 8)), (10, (5, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 92, 12: 92, 22: 69, 33: 84}, dynamics={1: "mf"}, key_changes={22: "D"},
         subito=[14, 36], grouping={"5/8": [3, 2]},
         title="올림표의 첫걸음", tags=["4/4", "3/4", "6/8", "5/8", "G", "D", "변박", "조바꿈"]),
    dict(no=198, bowing=True, level="고급", key="D", seed=668,
         sections=[(11, (7, 8)), (10, (5, 8)), (11, (4, 4)), (10, (6, 8))],
         lines=[6, 6, 6, 6, 6, 6, 6],
         tempos={1: 88, 12: 84, 22: 92, 33: 69}, dynamics={1: "mf"}, key_changes={22: "G"},
         subito=[14, 36], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="올림표의 두 번째 걸음", tags=["7/8", "5/8", "4/4", "6/8", "D", "G", "변박", "조바꿈"]),
    dict(no=199, bowing=True, level="고급", key="Ab", seed=669,
         sections=[(12, (9, 8)), (12, (7, 8)), (12, (5, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 76, 13: 88, 25: 84, 37: 69}, dynamics={1: "mf"}, key_changes={25: "Eb"},
         subito=[18, 40], grouping={"7/8": [3, 2, 2], "5/8": [3, 2]},
         title="아홉·일곱의 정점", tags=["9/8", "7/8", "5/8", "6/8", "A♭", "E♭", "변박", "조바꿈"]),
    dict(no=200, bowing=True, level="고급", key="Eb", seed=670,
         sections=[(12, (5, 8)), (12, (7, 8)), (12, (9, 8)), (12, (6, 8))],
         lines=[7, 7, 7, 7, 7, 7, 6],
         tempos={1: 84, 13: 88, 25: 76, 37: 69}, dynamics={1: "f"}, key_changes={37: "Ab"},
         subito=[18, 40], grouping={"5/8": [3, 2], "7/8": [3, 2, 2]},
         title="200곡의 정점", tags=["5/8", "7/8", "9/8", "6/8", "E♭", "A♭", "변박", "조바꿈"]),
]


# ---------------------------------------------------------------- 후처리
def _split_xml(xml):
    head, rest = xml.split("?>", 1)
    body = rest.replace(DOCTYPE, "")
    return head, ET.fromstring(body)


def _join_xml(head, root):
    return head + "?>" + DOCTYPE + "\n" + ET.tostring(root, encoding="unicode")


def _is_grace_target(notes, i):
    """i번 음 바로 앞에 장식음 무리가 있는가."""
    return i > 0 and notes[i - 1].find("grace") is not None


def _has_mordent(note):
    """농현(~) 여부: <inverted-mordent/>가 있는가.
    이 코드베이스에서 inverted-mordent는 농현 표기 용도이다. 진짜
    모르덴트(윗/아랫)와는 postprocess의 _apply_true_mordents()가
    별개 플래그로 다룬다(아래 참조). trill 배치 단계에서는 농현만 본다."""
    nots = note.find("notations")
    if nots is None:
        return False
    for orn in nots.findall("ornaments"):
        if orn.find("inverted-mordent") is not None:
            return True
    return False


# ---------------------------------------------------------------- 모르덴트 의미 분리
# 배경: 라운지 gen_scores.py note_xml()은 mordent=True → <inverted-mordent/>
# 만 출력하고, <mordent/>는 어느 쪽 코드에도 없다. 그리고 이 코드베이스에서
# 그 inverted-mordent는 "농현(~)" 표기 용도로 쓰인다(PIECES의
# mordent_measures, gen_scores의 features '농현'). 따라서 아랫모르덴트
# (<mordent/>)를 새로 쓰려면, 같은 XML 요소를 두 의미로 쓰는 일을 막는
# 분리가 먼저 필요하다. 라운지 gen_scores.py 원본은 건드리지 않고,
# 프로 쪽 postprocess 수준으로 처리한다.
#
# 플래그(PIECES cfg, 셋 다 마디 번호 목록):
#   mordent_measures       — 농현(~). 기존 의미 그대로, 기초 전용.
#                            gen_scores가 빌드 시점에 inverted-mordent를
#                            부여한다. 이 파일은 건드리지 않는다.
#   nonghyeon_measures     — 농현(~)의 명시적 별칭. mordent_measures와
#                            같은 의미이며, 문서·UI에서 '농현'이라는 단어를
#                            모르덴트 의미로 쓰지 않기 위해 둔다. 둘 다
#                            주어지면 합집합으로 취급한다(기초 전용,
#                            gen_scores가 읽는 것은 mordent_measures뿐이라
#                            postprocess가 nonghyeon_measures분을 별도로
#                            부여하지는 않는다 — gen_scores에 없는 마디는
#                            검증에서 경고만 한다).
#   mordent_upper_measures — 진짜 윗모르덴트. postprocess가 해당 마디의
#                            가장 긴 본음에 <inverted-mordent/>를 부여한다.
#                            XML 요소는 농현과 같으므로, 어느 것이 농현이고
#                            어느 것이 윗모르덴트인지는 cfg와 rep 기록으로만
#                            구분된다(validation.json의 postprocess 참조).
#   mordent_lower_measures — 진짜 아랫모르덴트. postprocess가 해당 마디의
#                            가장 긴 본음에 <mordent/>를 부여한다.
# 부여 규칙(윗/아랫 공통):
#   - 장식음 본음(grace target)·트릴이 있는 음·이미 꾸밈음(농현 포함)이
#     있는 음에는 부여하지 않는다. 해당 마디에 둘 곳이 없으면 건너뛰고
#     rep["mordent_skipped"]에 기록한다.
#   - 윗모르덴트와 아랫모르덴트는 같은 마디에 두지 않는다(둘 다 지정되면
#     윗모르덴트만 부여하고 아랫은 skipped에 기록한다).
#   - trill 배치(고급 46마디 근처)보다 뒤에 실행해 trill과 겹치지 않게 한다.
# 200곡 스펙에는 아직 이 새 플래그를 쓴 곡이 없다(설계·코드만 완성).
# 다음 단계에서 1곡 시범으로 검증한 뒤 곡에 적용한다.
def _ornament_kinds(note):
    """한 음의 꾸밈음 종류 집합. 'nonghyeon'은 농현 의미의
    inverted-mordent, 'mordent_upper'는 postprocess가 부여한 진짜
    윗모르덴트(inverted-mordent와 같은 요소라 XML만으로는 구분 불가 —
    rep 기록으로 구분), 'mordent_lower'는 <mordent/>이다."""
    kinds = set()
    nots = note.find("notations")
    if nots is not None:
        for orn in nots.findall("ornaments"):
            if orn.find("trill-mark") is not None:
                kinds.add("trill")
            if orn.find("inverted-mordent") is not None:
                kinds.add("inverted-mordent")
            if orn.find("mordent") is not None:
                kinds.add("mordent_lower")
    return kinds


def _add_mordent_element(note, lower):
    nots = note.find("notations")
    if nots is None:
        nots = ET.SubElement(note, "notations")
    orn = nots.find("ornaments")
    if orn is None:
        orn = ET.SubElement(nots, "ornaments")
    ET.SubElement(orn, "mordent" if lower else "inverted-mordent")


def _apply_true_mordents(measures, cfg, rep):
    """진짜 모르덴트(윗/아랫) 부여. postprocess의 trill 단계 뒤에 부른다.
    rep에 mordent_upper/mordent_lower/mordent_skipped를 기록한다."""
    upper = list(cfg.get("mordent_upper_measures") or ())
    lower = list(cfg.get("mordent_lower_measures") or ())
    total = sum(c for c, _ in cfg["sections"])
    rep["mordent_upper"] = []
    rep["mordent_lower"] = []
    rep["mordent_skipped"] = []
    # nonghyeon_measures는 농현 별칭: gen_scores가 mordent_measures만
    # 읽으므로, 여기에만 있고 mordent_measures에 없는 마디는 경고만 한다.
    nong_only = sorted(set(cfg.get("nonghyeon_measures") or ())
                       - set(cfg.get("mordent_measures") or ()))
    rep["nonghyeon_measures_only_warning"] = [
        {"measure": m, "note": "gen_scores가 읽지 않아 농현이 붙지 않을 수 있음"}
        for m in nong_only if 1 <= m <= total]
    for tm, lower_flag in [(m, False) for m in upper] + [(m, True) for m in lower]:
        kind = "mordent_lower" if lower_flag else "mordent_upper"
        if not (1 <= tm <= total):
            rep["mordent_skipped"].append(
                {"measure": tm, "kind": kind, "reason": "마디 범위 밖"})
            continue
        if tm in upper and tm in lower and lower_flag:
            rep["mordent_skipped"].append(
                {"measure": tm, "kind": kind,
                 "reason": "같은 마디에 윗·아랫모르덴트 중복 — 윗모르덴트만 부여"})
            continue
        notes_tm = measures[tm - 1].findall("note")
        cands = []
        for i, note in enumerate(notes_tm):
            if note.find("grace") is not None or note.find("rest") is not None:
                continue
            if _is_grace_target(notes_tm, i):
                continue
            if _ornament_kinds(note):
                continue
            cands.append((int(note.find("duration").text), i, note))
        if not cands:
            rep["mordent_skipped"].append(
                {"measure": tm, "kind": kind,
                 "reason": "둘 곳이 없음(긴 본음이 없거나 이미 꾸밈음이 있음)"})
            continue
        cands.sort(key=lambda t: (-t[0], t[1]))
        _dur, _i, note = cands[0]
        _add_mordent_element(note, lower_flag)
        rep[kind].append({"measure": tm, "pitch": _pitch_str(note)})
    return rep


def _pitch_key(note):
    """음 높이 비교용 키 (step, octave, alter)."""
    p = note.find("pitch")
    if p is None:
        return None
    alt = p.find("alter")
    return (p.find("step").text, p.find("octave").text,
            alt.text if alt is not None else "0")


# ---------------------------------------------------------------- 4단계: 기둥(스템) 방향 판정
# 스펙 절대 규칙: 슬러·붙임줄·모르덴트·트릴·아티큘레이션은 반드시 기둥
# 반대편 = 음표 머리 쪽(기둥 위 → below, 기둥 아래 → above)에 둔다.
# 기둥 방향 판정 규칙(200곡 SVG 실측으로 검증, 비그레이스 본음 36,094개 전수 0오차):
#   - 음높이를 온음계 위치(diatonic = step계 + 7*octave)로 환산한다.
#     가운데 줄은 B4 = 34이다.
#   - 빔 묶음(또는 단음) 안에서 가장 낮은 음이 가운데 줄에서 먼 정도와
#     가장 높은 음이 먼 정도를 비교한다. 낮은 쪽이 더 멀면 기둥 위(up),
#     그렇지 않으면 기둥 아래(down)이다. 동점(가장 먼 음이 위·아래 같은
#     거리, B4 단음 포함)은 아래(down)이다. — "가장 먼 음 기준, 동점은 아래"
#   - 장식음(grace) 음표는 SVG에서 기둥이 항상 위쪽이라 판정에 쓰지 않는다.
#     장식음 슬러(number=2)는 본음의 기둥으로 판정한다.
#   - 빔 묶음은 <beam number="1"> begin/continue/end으로 묶으며, 마디를
#     넘지 않는다.
_STEP_DIA = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}
_MIDDLE_DIA = 34  # B4, 가운데 줄


def _diatonic(note):
    """음표의 온음계 위치. 쉼표·무음표는 None."""
    p = note.find("pitch")
    if p is None:
        return None
    return _STEP_DIA[p.find("step").text] + 7 * int(p.find("octave").text)


def _stem_direction(diatonics):
    """빔 묶음(또는 단음)의 기둥 방향. 'up' 또는 'down'."""
    lo, hi = min(diatonics), max(diatonics)
    return "up" if (_MIDDLE_DIA - lo) > (hi - _MIDDLE_DIA) else "down"


def _measure_stems(notes):
    """한 마디 본음들의 기둥 방향. {id(note): 'up'/'down'}.
    빔 묶음 단위로 _stem_direction()을 적용한다."""
    stems = {}
    cur_dias = None
    cur_ids = None

    def _flush():
        if cur_dias:
            d = _stem_direction(cur_dias)
            for nid in cur_ids:
                stems[nid] = d

    for n in notes:
        if n.find("grace") is not None or n.find("rest") is not None:
            continue
        beams = {b.get("number"): b.text for b in n.findall("beam")}
        b1 = beams.get("1")
        if b1 == "begin":
            _flush()
            cur_dias, cur_ids = [], []
        elif b1 in ("continue", "end"):
            if cur_dias is None:
                cur_dias, cur_ids = [], []
        else:
            _flush()
            cur_dias, cur_ids = [], []
        d = _diatonic(n)
        if d is not None:
            cur_dias.append(d)
            cur_ids.append(id(n))
    _flush()
    return stems


def _opposite_placement(stem):
    """기둥 반대편 placement. 기둥 위(up) → below, 기둥 아래(down) → above."""
    return "below" if stem == "up" else "above"


def _slur_span_placement(span_stems):
    """슬러 구간(본음 기둥 방향 목록)의 placement.
    다수 방향의 반대쪽을 택한다. 동수이면 아래 기둥(down) 쪽이 이겨
    above를 택한다(기둥 동점→아래 규칙과 같은 방향)."""
    ups = sum(1 for s in span_stems if s == "up")
    downs = sum(1 for s in span_stems if s == "down")
    if ups == 0 and downs == 0:
        return None
    return "below" if ups > downs else "above"


def _has_slur(note, typ, num="1"):
    nots = note.find("notations")
    if nots is None:
        return False
    return any(s.get("type") == typ and s.get("number") == num
               for s in nots.findall("slur"))


def _remove_slur(note, typ, num="1"):
    nots = note.find("notations")
    if nots is None:
        return
    for s in list(nots.findall("slur")):
        if s.get("type") == typ and s.get("number") == num:
            nots.remove(s)


def _add_tie(note, typ):
    """<tie>는 <duration> 뒤·<type> 앞에, <tied>는 notations 맨 앞에 둔다
    (gen_scores.note_xml과 같은 순서)."""
    tie_el = ET.Element("tie", {"type": typ})
    type_el = note.find("type")
    if type_el is not None:
        note.insert(list(note).index(type_el), tie_el)
    else:
        dur_el = note.find("duration")
        note.insert(list(note).index(dur_el) + 1 if dur_el is not None else 0,
                    tie_el)
    nots = note.find("notations")
    if nots is None:
        nots = ET.SubElement(note, "notations")
    tied_el = ET.Element("tied", {"type": typ})
    nots.insert(0, tied_el)


def postprocess(xml, cfg):
    """build_101.py 후처리 일반화. (xml2, report) 반환."""
    head, root = _split_xml(xml)
    part = root.find("part")
    measures = part.findall("measure")
    total = sum(c for c, _ in cfg["sections"])
    assert len(measures) == total, f"measure {len(measures)} != {total}"
    rep = {}

    # --- trill: 전부 제거 후 고급곡만 46마디 1곳에 부여 (101번과 동일) ---
    trill_before = 0
    for m in measures:
        for note in m.findall("note"):
            nots = note.find("notations")
            if nots is None:
                continue
            for orn in nots.findall("ornaments"):
                for t in list(orn.findall("trill-mark")):
                    trill_before += 1
                    orn.remove(t)
    rep["trill_before"] = trill_before
    rep["trill_after"] = 0
    rep["trill_measure"] = None
    rep["trill_pitch"] = None
    rep["trill_mordent_removed"] = False
    if cfg["level"] == "고급":
        # 46마디에 긴 음이 없으면 45·47·44·48… 순으로 가장 가까운 마디를 찾는다.
        # (9번 46마디는 8분음표만, 11번 46마디는 점8분음표가 최장이라 46마디에 둘 수 없다)
        order = [TRILL_MEASURE]
        for d in (1, 2, 3, 4, 5):
            order += [TRILL_MEASURE - d, TRILL_MEASURE + d]
        order = [m for m in order if 1 <= m <= total]
        placed = False
        for tm in order:
            notes_tm = measures[tm - 1].findall("note")
            cands = []
            for i, note in enumerate(notes_tm):
                if note.find("grace") is not None or note.find("rest") is not None:
                    continue
                if int(note.find("duration").text) < 12:
                    continue
                cands.append((i, note))
            for i, note in cands:
                if not _has_mordent(note) and not _is_grace_target(notes_tm, i):
                    _add_trill(note)
                    rep["trill_pitch"] = _pitch_str(note)
                    rep["trill_measure"] = tm
                    placed = True
                    break
            if placed:
                break
            # 농현만 겹치는 첫 긴 음에서 농현을 떼고 trill 부여.
            # 단, 장식음 무리의 본음(grace target)에는 trill을 두지 않는다
            # (규칙 3: 장식음 무리와 꾸밈음 겹침 금지). 그런 마디는 건너뛰고
            # 다음 후보 마디에서 찾는다.
            ok_cands = [(i, note) for i, note in cands
                        if not _is_grace_target(notes_tm, i)]
            if ok_cands:
                i, note = ok_cands[0]
                nots = note.find("notations")
                if nots is not None:
                    for orn in nots.findall("ornaments"):
                        for md in list(orn.findall("inverted-mordent")):
                            orn.remove(md)
                            rep["trill_mordent_removed"] = True
                _add_trill(note)
                rep["trill_pitch"] = _pitch_str(note)
                rep["trill_measure"] = tm
                placed = True
                break
        assert placed, f"#{cfg['no']}: 46마디 근처에 trill을 둘 긴 음이 없음"
        rep["trill_after"] = 1

    # --- 모르덴트 의미 분리: 진짜 모르덴트(윗/아랫) 부여 ---
    # 이 시점의 inverted-mordent는 전부 농현 의미이다(trill 단계에서
    # 농현을 떼낸 음이 있을 수 있어, 여기서 다시 센다). 윗모르덴트는
    # 같은 요소라 XML만으로는 농현과 구분되지 않으므로, 개수를 rep에
    # 따로 기록한다.
    rep["nonghyeon_inverted_mordent_count"] = sum(
        1 for m in measures for note in m.findall("note")
        if _has_mordent(note))
    _apply_true_mordents(measures, cfg, rep)

    # --- subito p / dynamics 겹침 정리: 모든 마디를 스캔 ---
    # subito p(words)가 있는 마디에 dynamics 방향이 함께 있으면 dynamics를 제거한다.
    removed_p = []
    for mi, m in enumerate(measures, 1):
        has_subito = False
        for d in m.findall("direction"):
            dt = d.find("direction-type")
            if dt is not None:
                w = dt.find("words")
                if w is not None and (w.text or "").strip() == "subito p":
                    has_subito = True
        if not has_subito:
            continue
        for d in list(m.findall("direction")):
            dt = d.find("direction-type")
            if dt is not None and dt.find("dynamics") is not None:
                dyn_names = [c.tag for c in dt.find("dynamics")]
                m.remove(d)
                removed_p.append({"measure": mi, "dynamics": dyn_names})
    rep["subito_p_removed"] = removed_p
    # subito p가 실제로 들어간 마디 (생성기가 고급곡에만 subito를 넣는다)
    rep["subito_p_measures"] = []
    for mi, m in enumerate(measures, 1):
        for d in m.findall("direction"):
            dt = d.find("direction-type")
            if dt is not None:
                w = dt.find("words")
                if w is not None and (w.text or "").strip() == "subito p":
                    rep["subito_p_measures"].append(mi)
    rep["c~~~_count"] = 0  # 전성은 넣지 않는다

    # --- 슬러 시작점 교정 (build_101 로직, 곡 일반화) ---
    moved, removed = [], []
    for mi, m in enumerate(measures, 1):
        notes = m.findall("note")
        group_first = {}
        cur = None
        for i, n in enumerate(notes):
            if n.find("grace") is not None:
                continue
            beams = {b.get("number"): b.text for b in n.findall("beam")}
            b1 = beams.get("1")
            if b1 == "begin":
                cur = i
                group_first[i] = i
            elif b1 in ("continue", "end"):
                group_first[i] = cur if cur is not None else i
            else:
                group_first[i] = i
        open_start = None
        for i, n in enumerate(notes):
            nots = n.find("notations")
            if nots is None:
                continue
            for s in list(nots.findall("slur")):
                if s.get("number") != "1":
                    continue
                if s.get("type") == "start":
                    open_start = i
                elif s.get("type") == "stop" and open_start is not None:
                    f = group_first.get(open_start)
                    if f is not None and f != open_start:
                        first_note = notes[f]
                        first_nots = first_note.find("notations")
                        has_start = False
                        if first_nots is not None:
                            has_start = any(
                                x.get("type") == "start" and x.get("number") == "1"
                                for x in first_nots.findall("slur"))
                        if (first_note.find("rest") is not None
                                or first_note.find("grace") is not None or has_start):
                            nots.remove(s)
                            start_nots = notes[open_start].find("notations")
                            for x in list(start_nots.findall("slur")):
                                if x.get("type") == "start" and x.get("number") == "1":
                                    start_nots.remove(x)
                            removed.append({"measure": mi, "start_idx": open_start,
                                            "stop_idx": i})
                        else:
                            if first_nots is None:
                                first_nots = ET.SubElement(first_note, "notations")
                            ET.SubElement(first_nots, "slur",
                                          {"type": "start", "placement": "above",
                                           "number": "1"})
                            start_nots = notes[open_start].find("notations")
                            for x in list(start_nots.findall("slur")):
                                if x.get("type") == "start" and x.get("number") == "1":
                                    start_nots.remove(x)
                            moved.append({"measure": mi, "from_idx": open_start,
                                          "to_idx": f, "stop_idx": i})
                    open_start = None
    rep["slur_moved"] = moved
    rep["slur_removed"] = removed

    # --- 붙임줄 고리 끊김 수리 (17번) ---
    # gen_scores가 만드는 마디넘김 tie가 3음 이상 이어질 때(예: 6마디→7마디→
    # 8마디), 중간 음에 tie "stop"이 빠지고 "start"만 남는 경우가 있다.
    # 그러면 앞 tie가 열린 채로 남아 Verovio가 "[Warning] ties left open"을
    # 내고 그 tie를 그리지 않는다. 열린 tie가 있는 음과 같은 높이의 다음
    # 음이 tie "start"만 갖고 있으면 그 음에 "stop"을 보충해 고리를 닫는다.
    # (이미 stop이 있는 음, 높이가 다른 음은 건드리지 않는다.)
    tie_repaired = []
    pending = None  # 열린 tie의 pitch_key
    for mi, m in enumerate(measures, 1):
        seq = [n for n in m.findall("note")
               if n.find("grace") is None and n.find("rest") is None]
        for n in seq:
            pk = _pitch_key(n)
            ties = [t.get("type") for t in n.findall("tie")]
            if "stop" in ties:
                pending = None
            elif pending is not None and pk == pending and "start" in ties:
                _add_tie(n, "stop")
                tie_repaired.append({"measure": mi, "pitch": _pitch_str(n)})
                pending = pk  # 이 음의 start가 다음 음으로 이어진다
                continue
            if "start" in ties:
                pending = pk
            elif pending is not None and pk != pending:
                pending = None  # 다른 높이 음이 오면 열린 고리는 끊긴 것
    rep["tie_repaired"] = tie_repaired

    # --- 같은 높이 음 슬러 -> 붙임줄 전환 + 붙임줄 감사 (v3, 과제 1b) ---
    # 슬러로 이어진 인접한 두 음이 같은 높이면, 두 번째 음이 새로 타격되는
    # 슬러가 아니라 붙임줄이어야 한다. 슬러 구간 안에 동일음쌍이 있으면
    # 그 쌍을 tie로 바꾸고, 슬러 구간은 쌍 앞뒤로 가른다
    # ([s,e] -> [s,k] + [k+1,e], 한쪽이 비면 그쪽 슬러는 사라진다).
    # 타임라인(make_timeline.py)이 tie를 합쳐 한 음으로 지속시키므로
    # 가이드 오디오도 새로 울리지 않는다.
    # 감사(전환 전 기준): 슬러 없이 같은 높이 음이 연속되는 곳은 의도된
    # 재타격(반복음)으로 두고 보고만 한다.
    def _slur_spans(seq):
        spans, open_idx = [], None
        for j, n in enumerate(seq):
            if _has_slur(n, "start"):
                open_idx = j
            if _has_slur(n, "stop") and open_idx is not None:
                spans.append((open_idx, j))
                open_idx = None
        return spans

    def _add_slur(note, typ):
        nots = note.find("notations")
        if nots is None:
            nots = ET.SubElement(note, "notations")
        ET.SubElement(nots, "slur",
                      {"type": typ, "placement": "above", "number": "1"})

    same_pitch_pairs = []
    for mi, m in enumerate(measures, 1):
        seq = [n for n in m.findall("note")
               if n.find("grace") is None and n.find("rest") is None]
        spans = _slur_spans(seq)
        for j in range(1, len(seq)):
            if _pitch_key(seq[j]) is not None and \
                    _pitch_key(seq[j]) == _pitch_key(seq[j - 1]):
                in_slur = any(s <= j - 1 and j <= e for s, e in spans)
                same_pitch_pairs.append({
                    "measure": mi, "idx": j, "pitch": _pitch_str(seq[j]),
                    "slurred": in_slur})
    converted, skipped = [], []
    for mi, m in enumerate(measures, 1):
        notes = [n for n in m.findall("note")
                 if n.find("grace") is None and n.find("rest") is None]
        # 전환하면 슬러 구간이 갈라지므로 바뀔 때마다 처음부터 다시 스캔한다.
        for _round in range(10):
            done = False
            for (s, e) in _slur_spans(notes):
                for k in range(s, e):
                    a, b = notes[k], notes[k + 1]
                    if _pitch_key(a) is None or _pitch_key(a) != _pitch_key(b):
                        continue
                    if b.find("accidental") is not None:
                        skipped.append({"measure": mi, "note_idx": k,
                                        "pitch": _pitch_str(a),
                                        "reason": "두 번째 음에 임시표가 다시 붙음"})
                        continue
                    a_ties = [t.get("type") for t in a.findall("tie")]
                    b_ties = [t.get("type") for t in b.findall("tie")]
                    # a가 이미 tie 시작(stop+start 체인의 앞 고리는 start 추가 가능),
                    # b가 이미 tie 정지이면 건드리지 않는다.
                    if "start" in a_ties or "stop" in b_ties:
                        skipped.append({"measure": mi, "note_idx": k,
                                        "pitch": _pitch_str(a),
                                        "reason": "이미 tie 시작/정지가 있음"})
                        continue
                    # 슬러 구간이 정확히 이 쌍이면 슬러를 빼고 tie로 바꾼다.
                    # 구간이 더 길면 슬러는 그대로 두고 tie만 추가한다
                    # (슬러 시작을 옮기면 빔 중간 시작 위반(규칙 1)이 생길 수 있다).
                    if s == k and e == k + 1:
                        _remove_slur(a, "start")
                        _remove_slur(b, "stop")
                    _add_tie(a, "start")
                    _add_tie(b, "stop")
                    converted.append({"measure": mi, "note_idx": k,
                                      "pitch": _pitch_str(a),
                                      "slur_span": [s, e]})
                    done = True
                    break
                if done:
                    break
            if not done:
                break
    rep["slur_to_tie_converted"] = converted
    rep["slur_to_tie_skipped"] = skipped
    # 전환 후 tie 집계 (마디를 넘는 tie 포함).
    tie_starts = tie_stops = cross_ties = within_ties = 0
    pending = None  # (start measure, pitch_key)
    for mi, m in enumerate(measures, 1):
        seq = [n for n in m.findall("note")
               if n.find("grace") is None and n.find("rest") is None]
        for n in seq:
            pk = _pitch_key(n)
            ties = [t.get("type") for t in n.findall("tie")]
            if "start" in ties:
                tie_starts += 1
            if "stop" in ties:
                tie_stops += 1
            if "stop" in ties and pending is not None and pk == pending[1]:
                if pending[0] < mi:
                    cross_ties += 1
                else:
                    within_ties += 1
                pending = None
            elif "stop" in ties:
                pending = None
            if "start" in ties:
                pending = (mi, pk)
    rep["tie_audit"] = {
        "tie_starts": tie_starts, "tie_stops": tie_stops,
        "cross_measure_ties": cross_ties, "within_measure_ties": within_ties,
        "same_pitch_adjacent_pairs": len(same_pitch_pairs),
        "same_pitch_slurred_pairs": sum(1 for p in same_pitch_pairs if p["slurred"]),
        "same_pitch_pairs_detail": same_pitch_pairs,
    }

    # --- 4단계: 슬러 placement 기둥 반대편 교정 ---
    # gen_scores.note_xml()은 모든 슬러를 placement="above"로 고정하고,
    # postprocess의 슬러 옮김·슬러→타이 전환도 "above"로 다시 달았다.
    # Verovio 6.4.1은 이 placement를 그대로 따르므로(최소 렌더 실험 확인),
    # 슬러 구간마다 본음 기둥 방향을 계산해 placement를 교정한다.
    #   - 구간 내 기둥이 균일하면 그 반대쪽, 혼합이면 다수 방향의 반대쪽
    #     (동수이면 above — 기둥 동점→아래 규칙과 같은 방향).
    #   - 장식음 슬러(number=2)는 장식음을 빼고 본음 기둥으로 판정한다.
    #   - 마디를 넘는 슬러는 이 생성기에 없으므로(마디 단위 생성) 마디
    #     안에서 시작·정지가 짝을 이루지 않으면 건드리지 않고 기록한다.
    slur_rep = {"total_spans": 0, "changed": 0, "unchanged": 0,
                "by_number": {"1": {"total": 0, "changed": 0},
                              "2": {"total": 0, "changed": 0}},
                "unclosed_skipped": []}
    for mi, m in enumerate(measures, 1):
        notes_m = m.findall("note")
        stems_m = _measure_stems(notes_m)
        for num in ("1", "2"):
            open_idx = None
            for i, n in enumerate(notes_m):
                nots = n.find("notations")
                if nots is None:
                    continue
                for s in list(nots.findall("slur")):
                    if s.get("number") != num:
                        continue
                    if s.get("type") == "start":
                        open_idx = i
                    elif s.get("type") == "stop" and open_idx is not None:
                        span_stems = [stems_m[id(notes_m[k])]
                                      for k in range(open_idx, i + 1)
                                      if id(notes_m[k]) in stems_m]
                        place = _slur_span_placement(span_stems)
                        slur_rep["total_spans"] += 1
                        slur_rep["by_number"][num]["total"] += 1
                        if place is None:
                            slur_rep["unclosed_skipped"].append(
                                {"measure": mi, "number": num,
                                 "start_idx": open_idx, "stop_idx": i,
                                 "reason": "구간에 본음이 없어 기둥 판정 불가"})
                        else:
                            span_changed = False
                            for k in (open_idx, i):
                                sk = notes_m[k].find("notations")
                                for x in sk.findall("slur"):
                                    if (x.get("type") ==
                                            ("start" if k == open_idx else "stop")
                                            and x.get("number") == num):
                                        if x.get("placement") != place:
                                            x.set("placement", place)
                                            span_changed = True
                            if span_changed:
                                slur_rep["changed"] += 1
                                slur_rep["by_number"][num]["changed"] += 1
                            else:
                                slur_rep["unchanged"] += 1
                        open_idx = None
            if open_idx is not None:
                slur_rep["unclosed_skipped"].append(
                    {"measure": mi, "number": num, "start_idx": open_idx,
                     "reason": "마디 안에서 정지가 없어 교정하지 않음"})
    rep["slur_placement"] = slur_rep

    # --- 4단계: 모르덴트·트릴 placement 기둥 반대편 교정 ---
    # SVG 실측 결과(200곡): 아티큘레이션은 Verovio가 이미 기둥 반대편에
    # 자동 배치해 3,948/3,948이 맞으므로 건드리지 않는다. 붙임줄도 양쪽
    # 끝 기둥이 같은 쌍은 858/858이 맞고, 끝 기둥이 다른 쌍은 한쪽에는
    # 맞으므로(Verovio 자동 배치) 건드리지 않는다.
    # 반면 모르덴트·트릴은 Verovio가 기본값(위쪽)에 두어 약 절반이
    # 기둥과 같은 쪽이었다. 최소 렌더 실험 결과:
    #   - <ornaments placement="below"> 래퍼 속성은 Verovio가 무시한다.
    #   - 꾸밈음 원소 자체(<inverted-mordent/>, <mordent/>,
    #     <trill-mark/>)에 placement를 다는 것은 먹힌다.
    # 그래서 원소 단위로 해당 음 기둥 반대편 placement를 단다.
    orn_rep = {"total": 0, "changed": 0, "unchanged": 0}
    for mi, m in enumerate(measures, 1):
        notes_m = m.findall("note")
        stems_m = _measure_stems(notes_m)
        for n in notes_m:
            if id(n) not in stems_m:
                continue
            place = _opposite_placement(stems_m[id(n)])
            nots = n.find("notations")
            if nots is None:
                continue
            for orn in nots.findall("ornaments"):
                for el in list(orn):
                    if el.tag in ("inverted-mordent", "mordent", "trill-mark"):
                        orn_rep["total"] += 1
                        if el.get("placement") != place:
                            el.set("placement", place)
                            orn_rep["changed"] += 1
                        else:
                            orn_rep["unchanged"] += 1
    rep["ornament_placement"] = orn_rep

    # --- 4단계(추가 지시 2): 0길이 헤어핀 연장 ---
    # 같은 마디에 crescendo+stop이 함께 있으면 Verovio가 빈 요소로
    # 렌더해 헤어핀이 보이지 않는다(3단계에서 16개 확인). 원인은
    # gen_scores가 subito 마디에서 wedge_end를 min(mnum+2, line_end)로
    # 잡아, subito 마디가 단 끝이면 wedge_end == mnum이 되기 때문이다.
    # (라운지 gen_scores.py 원본은 건드리지 않고 여기서 후처리한다.)
    # stop <direction>을 다음 마디 맨 앞(첫 음 앞)으로 옮겨 1마디 길이
    # 헤어핀으로 만든다. 다음 마디가 없거나 다음 마디에 이미 wedge가
    # 있으면 그 헤어핀은 빼는 쪽으로 정리한다(crescendo+stop 둘 다 제거).
    hp_rep = {"extended": [], "removed": []}
    wedge_open_measure = None
    for mi, m in enumerate(measures, 1):
        cresc_dir = stop_dir = None
        for d in list(m.findall("direction")):
            dt = d.find("direction-type")
            if dt is None:
                continue
            w = dt.find("wedge")
            if w is None:
                continue
            if w.get("type") == "crescendo":
                cresc_dir = d
            elif w.get("type") == "stop":
                stop_dir = d
        if cresc_dir is not None:
            wedge_open_measure = mi
        if stop_dir is not None:
            if wedge_open_measure == mi:
                # 0길이 헤어핀: 이 마디에서 열고 닫았다.
                m.remove(stop_dir)
                nxt = measures[mi] if mi < len(measures) else None
                nxt_has_wedge = False
                if nxt is not None:
                    for d in nxt.findall("direction"):
                        dt = d.find("direction-type")
                        if dt is not None and dt.find("wedge") is not None:
                            nxt_has_wedge = True
                if nxt is not None and not nxt_has_wedge:
                    first_note = nxt.find("note")
                    nxt.insert(list(nxt).index(first_note), stop_dir)
                    hp_rep["extended"].append(
                        {"measure": mi, "moved_stop_to": mi + 1})
                else:
                    m.remove(cresc_dir)
                    hp_rep["removed"].append(
                        {"measure": mi,
                         "reason": ("다음 마디 없음" if nxt is None
                                    else "다음 마디에 이미 wedge 있음")})
            wedge_open_measure = None
    rep["hairpin_zero_length"] = hp_rep

    # --- 4단계(추가 지시 2): 혼합 묶음 적용 기록 ---
    rep["mixed_grouping"] = {
        str(m): list(g)
        for m, g in sorted((cfg.get("_mixed_grouping") or {}).items())}
    return _join_xml(head, root), rep


def _add_trill(note):
    nots = note.find("notations")
    if nots is None:
        nots = ET.SubElement(note, "notations")
    orn = nots.find("ornaments")
    if orn is None:
        orn = ET.SubElement(nots, "ornaments")
    ET.SubElement(orn, "trill-mark")


def _pitch_str(note):
    p = note.find("pitch")
    if p is None:
        return None
    step = p.find("step").text
    octv = p.find("octave").text
    alt = p.find("alter")
    acc = {"-1": "♭", "1": "♯"}.get(alt.text if alt is not None else "0", "")
    return f"{step}{acc}{octv}"


# ---------------------------------------------------------------- 검증
def _beam_group_first(notes):
    group_first = {}
    cur = None
    for i, n in enumerate(notes):
        if n.find("grace") is not None:
            continue
        beams = {b.get("number"): b.text for b in n.findall("beam")}
        b1 = beams.get("1")
        if b1 == "begin":
            cur = i
            group_first[i] = i
        elif b1 in ("continue", "end"):
            group_first[i] = cur if cur is not None else i
        else:
            group_first[i] = i
    return group_first


def validate_final(xml, svg, pdf_path, png_path):
    """5개 규칙 검증. SVG 기하 겹침은 검사 불가함을 별도 명시한다."""
    head, root = _split_xml(xml)
    measures = root.find("part").findall("measure")
    v = {}

    # 규칙 1: 빔 중간 시작 본슬러(number=1) 수
    mid_slur = 0
    mid_detail = []
    for mi, m in enumerate(measures, 1):
        notes = m.findall("note")
        gf = _beam_group_first(notes)
        for i, n in enumerate(notes):
            nots = n.find("notations")
            if nots is None:
                continue
            for s in nots.findall("slur"):
                if s.get("number") == "1" and s.get("type") == "start":
                    if gf.get(i, i) != i:
                        mid_slur += 1
                        mid_detail.append({"measure": mi, "note_idx": i,
                                           "beam_group_first_idx": gf.get(i)})
    v["rule1_beam_mid_slur_start"] = {"count": mid_slur, "detail": mid_detail}

    # 규칙 2: 쉼표 가로지르는 슬러 수 (number 1·2 모두)
    rest_cross = 0
    rest_detail = []
    for mi, m in enumerate(measures, 1):
        notes = m.findall("note")
        for num in ("1", "2"):
            open_idx = None
            for i, n in enumerate(notes):
                nots = n.find("notations")
                if nots is None:
                    continue
                for s in nots.findall("slur"):
                    if s.get("number") != num:
                        continue
                    if s.get("type") == "start":
                        open_idx = i
                    elif s.get("type") == "stop" and open_idx is not None:
                        if any(notes[k].find("rest") is not None
                               for k in range(open_idx + 1, i)):
                            rest_cross += 1
                            rest_detail.append({"measure": mi, "number": num,
                                                "start_idx": open_idx, "stop_idx": i})
                        open_idx = None
    v["rule2_slur_crossing_rest"] = {"count": rest_cross, "detail": rest_detail}

    # 규칙 3: 시김새 겹침 (MusicXML 검사)
    # 의미 분리: 'mordent' 키는 예전처럼 inverted-mordent(농현 의미)만을
    # 세는 것이 아니라, 진짜 아랫모르덴트(<mordent/>)까지 합친다.
    # detail에는 요소 종류(kind)를 함께 적는다. 윗모르덴트는 농현과
    # 같은 요소(<inverted-mordent/>)라 XML만으로는 구분되지 않으므로,
    # postprocess rep의 mordent_upper/nonghyeon_inverted_mordent_count와
    # 함께 봐야 한다.
    both = 0
    both_detail = []
    grace_orn = 0
    grace_detail = []
    lower_mordent = 0
    for mi, m in enumerate(measures, 1):
        notes = m.findall("note")
        for i, n in enumerate(notes):
            nots = n.find("notations")
            if nots is None:
                continue
            has_trill = has_mord = has_lower = False
            for orn in nots.findall("ornaments"):
                if orn.find("trill-mark") is not None:
                    has_trill = True
                if orn.find("inverted-mordent") is not None:
                    has_mord = True
                if orn.find("mordent") is not None:
                    has_lower = True
                    lower_mordent += 1
            if has_trill and (has_mord or has_lower):
                both += 1
                both_detail.append({"measure": mi, "note_idx": i,
                                    "pitch": _pitch_str(n),
                                    "kind": ("mordent_lower" if has_lower
                                             else "inverted-mordent")})
            is_grace = n.find("grace") is not None
            is_target = _is_grace_target(notes, i)
            if (is_grace or is_target) and (has_trill or has_mord or has_lower):
                grace_orn += 1
                grace_detail.append({"measure": mi, "note_idx": i,
                                     "kind": "grace" if is_grace else "grace_target",
                                     "pitch": _pitch_str(n),
                                     "trill": has_trill, "mordent": has_mord,
                                     "mordent_lower": has_lower})
    v["rule3_ornament_overlap"] = {
        "trill_plus_mordent_same_note": {"count": both, "detail": both_detail},
        "ornament_on_grace_group": {"count": grace_orn, "detail": grace_detail},
        "mordent_lower_count": lower_mordent,
        "note": "MusicXML 검사만 수행. SVG 기하 겹침(기호끼리 화면에서 겹치는지)은 "
                "이 검증에서 검사 불가. 윗모르덴트는 농현과 같은 "
                "<inverted-mordent/> 요소라 XML만으로는 구분되지 않는다.",
    }

    # 4단계: 슬러·꾸밈음 기둥 반대편 배치 (MusicXML placement 검사)
    # _measure_stems()와 같은 규칙으로 계산해 placement가 맞는지 센다.
    slur_bad = []
    slur_tot = 0
    orn_bad = []
    orn_tot = 0
    for mi, m in enumerate(measures, 1):
        notes_m = m.findall("note")
        stems_m = _measure_stems(notes_m)
        for num in ("1", "2"):
            open_idx = None
            for i, n in enumerate(notes_m):
                nots = n.find("notations")
                if nots is None:
                    continue
                for s in nots.findall("slur"):
                    if s.get("number") != num:
                        continue
                    if s.get("type") == "start":
                        open_idx = i
                    elif s.get("type") == "stop" and open_idx is not None:
                        span_stems = [stems_m[id(notes_m[k])]
                                      for k in range(open_idx, i + 1)
                                      if id(notes_m[k]) in stems_m]
                        place = _slur_span_placement(span_stems)
                        slur_tot += 1
                        if place is not None:
                            for k in (open_idx, i):
                                sk = notes_m[k].find("notations")
                                for x in sk.findall("slur"):
                                    if (x.get("type") ==
                                            ("start" if k == open_idx else "stop")
                                            and x.get("number") == num
                                            and x.get("placement") != place):
                                        slur_bad.append(
                                            {"measure": mi, "number": num,
                                             "start_idx": open_idx,
                                             "stop_idx": i})
                        open_idx = None
        for n in notes_m:
            if id(n) not in stems_m:
                continue
            place = _opposite_placement(stems_m[id(n)])
            nots = n.find("notations")
            if nots is None:
                continue
            for orn in nots.findall("ornaments"):
                for el in list(orn):
                    if el.tag in ("inverted-mordent", "mordent", "trill-mark"):
                        orn_tot += 1
                        if el.get("placement") != place:
                            orn_bad.append({"measure": mi, "kind": el.tag,
                                            "pitch": _pitch_str(n)})
    v["slur_stem_opposite"] = {"total_spans": slur_tot,
                               "mismatched": len(slur_bad),
                               "detail": slur_bad[:20]}
    v["ornament_stem_opposite"] = {"total": orn_tot,
                                   "mismatched": len(orn_bad),
                                   "detail": orn_bad[:20]}

    # 4단계: 빈 헤어핀(SVG <g class="hairpin">에 내용이 없는 것) 수
    ns = "{http://www.w3.org/2000/svg}"
    sroot = ET.fromstring(svg)
    hairpins = [g for g in sroot.iter(f"{ns}g")
                if g.attrib.get("class") == "hairpin"]
    v["hairpin_empty"] = {"total": len(hairpins),
                          "empty": sum(1 for g in hairpins if len(list(g)) == 0)}

    # 규칙 4: 박자/조바꿈 시 줄 끝 예고표 — SVG meterSig 수 vs 실제 박자표 수
    ns = "{http://www.w3.org/2000/svg}"
    sroot = ET.fromstring(svg)
    meter_sigs = [e for e in sroot.iter() if e.attrib.get("class") == "meterSig"]
    # 실제 박자표 수 = sections 수 (박자가 바뀌는 구간마다 1개)
    v["rule4_meterSig"] = {"svg_count": len(meter_sigs), "expected": None,
                           "excess": None}

    # 규칙 5: 번호 박스+크레딧+하단 문구 — render()가 넣으므로 PDF 1페이지·PNG 존재로 확인
    pdf_pages = None
    if pdf_path and os.path.exists(pdf_path):
        with fitz.open(pdf_path) as doc:
            pdf_pages = doc.page_count
    v["rule5_box_credit_footer"] = {
        "pdf_pages": pdf_pages,
        "png_exists": bool(png_path and os.path.exists(png_path)),
        "png_bytes": os.path.getsize(png_path) if png_path and os.path.exists(png_path) else 0,
        "note": "번호 박스·우상단 크레딧·하단 문구는 gen_scores.render()가 "
                "PNG/PDF에 직접 그린다. 이 규칙은 PDF 1페이지와 PNG 존재로 확인한다.",
    }
    return v


def pitch_range(xml):
    """본음(장식음 제외) 음역. midi 최소/최대와 음이름."""
    _, root = _split_xml(xml)
    lo = hi = None
    lo_p = hi_p = None
    for m in root.find("part").findall("measure"):
        for n in m.findall("note"):
            if n.find("grace") is not None or n.find("rest") is not None:
                continue
            p = n.find("pitch")
            midi = gen_scores.midi_of(p.find("step").text,
                                      int(p.find("octave").text),
                                      int(p.find("alter").text) if p.find("alter") is not None else 0)
            if lo is None or midi < lo:
                lo, lo_p = midi, _pitch_str(n)
            if hi is None or midi > hi:
                hi, hi_p = midi, _pitch_str(n)
    return {"min_midi": lo, "min_pitch": lo_p, "max_midi": hi, "max_pitch": hi_p}


def meter_key_lists(cfg):
    meters = []
    for _c, mt in cfg["sections"]:
        label = gen_scores.METER_LABEL[mt]
        if label not in meters:
            meters.append(label)
    keys = [cfg["key"]]
    for _mnum, k in sorted((cfg.get("key_changes") or {}).items()):
        if k not in keys:
            keys.append(k)
    return meters, keys


def main():
    # 단건 재빌드: --only N (예: --only 123). 해당 곡만 다시 만들고,
    # pieces.json / validation.json은 기존 파일을 읽어 해당 곡 항목만
    # 교체한다(기존 파일이 없으면 전체를 새로 쓴다). 실행은 하지 않는다.
    ap = argparse.ArgumentParser(description="해금 초견 프로 200곡 빌드")
    ap.add_argument("--only", type=int, default=None,
                    help="단건 재빌드: 곡 번호 1개만 다시 만든다 (예: --only 123)")
    only = ap.parse_args().only
    if only is not None and not any(c["no"] == only for c in PIECES):
        raise SystemExit(f"--only {only}: PIECES에 없는 곡 번호")
    targets = [c for c in PIECES if c["no"] == only] if only is not None else PIECES
    pieces_out = []
    validation_out = {"generated_by": "tools/build_scores.py",
                      "verovio": "6.4.1 + Leland (gen_scores.render)",
                      "font_kr": gen_scores.FONT_KR,
                      "rules_note": "규칙 3의 SVG 기하 겹침은 검사 불가. "
                                    "규칙 4의 excess>0이면 줄 끝 예고표(cautionary)가 "
                                    "있다는 뜻이다.",
                      "pieces": []}
    for cfg in targets:
        no = cfg["no"]
        total = sum(c for c, _ in cfg["sections"])
        lines_orig = cfg.get("lines_original", list(cfg["lines"]))
        cfg_orig = dict(cfg, lines=lines_orig)
        warn_orig = gen_scores.check_line_plan(cfg_orig)
        warn_final = gen_scores.check_line_plan(cfg)
        print(f"#{no} {cfg['title']}: check_line_plan 원래={warn_orig} 최종={warn_final}",
              flush=True)

        xml, builder, _mxs = gen_scores.build_piece(
            cfg, breaks_at=gen_scores.line_breaks(cfg))
        print(f"#{no} features: {sorted(builder.features)}", flush=True)
        gen_scores.validate_xml(xml, cfg)
        # 4단계(추가 지시 2): 혼합 묶음 2패스. 1패스는 기본 묶음으로 만든
        # 위 xml이고, 여기서 적용 마디를 골라 2패스로 다시 만든다.
        # (seed가 같아 리듬·음높이는 1패스와 동일하고 빔만 바뀐다.
        #  1~100곡은 _select_mixed_groupings()가 {}를 돌려줘 2패스가
        #  1패스와 같다.)
        mixed = _select_mixed_groupings(xml, cfg)
        cfg["_mixed_grouping"] = mixed
        if mixed:
            xml, builder, _mxs = gen_scores.build_piece(
                cfg, breaks_at=gen_scores.line_breaks(cfg))
            gen_scores.validate_xml(xml, cfg)
            print(f"#{no} 혼합 묶음 적용 마디: "
                  f"{ {m: g for m, g in sorted(mixed.items())} }", flush=True)
        xml2, rep = postprocess(xml, cfg)
        gen_scores.validate_xml(xml2, cfg)
        print(f"#{no} 후처리: trill {rep['trill_before']}->{rep['trill_after']} "
              f"({rep['trill_measure']}마디 {rep['trill_pitch']}), 슬러 옮김 {len(rep['slur_moved'])} "
              f"제거 {len(rep['slur_removed'])}, subito p 제거 {rep['subito_p_removed']}, "
              f"슬러→타이 {len(rep['slur_to_tie_converted'])}건 "
              f"(마디넘김 타이 {rep['tie_audit']['cross_measure_ties']}건)",
              flush=True)

        mx_path = os.path.join(OUTDIR, f"{no:03d}.musicxml")
        with open(mx_path, "w", encoding="utf-8") as f:
            f.write(xml2)

        png_out, pdf_out, size, svg = render_with_header(
            xml2, no, OUTDIR, cfg, total)
        with open(os.path.join(SVGDIR, f"{no:03d}.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"#{no} render: {png_out} {pdf_out} {size}", flush=True)

        meters, keys = meter_key_lists(cfg)
        val = validate_final(xml2, svg, pdf_out, png_out)
        val["rule4_meterSig"]["expected"] = len(cfg["sections"])
        val["rule4_meterSig"]["excess"] = (val["rule4_meterSig"]["svg_count"]
                                           - len(cfg["sections"]))
        # 4단계(추가 지시 2): 최종 XML 빔이 마디별 묶음 배열과 일치하는지
        grouping_check = _check_beams_vs_grouping(xml2, cfg)
        val["grouping_check"] = grouping_check
        rng = pitch_range(xml2)
        ns = "{http://www.w3.org/2000/svg}"
        sroot = ET.fromstring(svg)
        systems = [g for g in sroot.iter(f"{ns}g") if g.attrib.get("class") == "system"]

        # tonic/tonicLabel/keyLabel: app.js는 pieces.json의 tonic이 있으면
        # 그것을 쓴다. G/D조는 app.js TONIC/KL에 없어 이 필드가 없으면
        # 으뜸음이 A4(440Hz)로 잘못 나온다. 다른 조도 명시해 둔다.
        _tonic_hz, _tonic_label = TONIC_HZ[cfg["key"]]
        pieces_out.append({
            "no": no, "title": cfg["title"], "level": cfg["level"],
            "key": cfg["key"], "keyLabel": KEY_LABEL[cfg["key"]],
            "tonic": _tonic_hz, "tonicLabel": _tonic_label,
            "key_changes": {str(k): v for k, v in
                            (cfg.get("key_changes") or {}).items()},
            "meters": meters, "bars": total,
            "tempos": {str(k): v for k, v in cfg["tempos"].items()},
            "tags": cfg["tags"], "lines": list(cfg["lines"]),
            "lines_original": lines_orig, "seed": cfg["seed"],
            "sections": [[c, gen_scores.METER_LABEL[mt]] for c, mt in cfg["sections"]],
            "subito": cfg.get("subito", []),
            "grouping": cfg.get("grouping", {}),
            "grouping_by_measure": {
                str(m): list(g)
                for m, g in sorted((cfg.get("_mixed_grouping") or {}).items())},
            "files": {"png": f"{no:03d}.png", "pdf": f"{no:03d}.pdf",
                      "musicxml": f"{no:03d}.musicxml"},
        })
        validation_out["pieces"].append({
            "no": no, "title": cfg["title"], "level": cfg["level"],
            "bars": total, "meters": meters, "keys": keys,
            "range": rng,
            "lines": list(cfg["lines"]), "lines_original": lines_orig,
            "check_line_plan_original_warnings": warn_orig,
            "check_line_plan_final_warnings": warn_final,
            "systems_in_svg": len(systems),
            "system_measure_counts": gen_scores.system_measure_counts(xml2),
            "postprocess": rep,
            "validation": val,
            "features": sorted(builder.features),
            "files": {"png": f"{no:03d}.png", "pdf": f"{no:03d}.pdf",
                      "musicxml": f"{no:03d}.musicxml"},
        })

    if only is not None:
        # 단건 재빌드: 기존 pieces.json / validation.json을 읽어 해당 곡
        # 항목만 교체하고 곡 번호 순으로 정렬해 다시 쓴다. 기존 파일이
        # 없으면 이번에 만든 1곡만으로 새로 쓴다(전체 빌드가 아니다).
        pieces_path = os.path.join(OUTDIR, "pieces.json")
        validation_path = os.path.join(OUTDIR, "validation.json")
        if os.path.exists(pieces_path):
            with open(pieces_path, encoding="utf-8") as f:
                old = json.load(f)
            merged = [p for p in old.get("pieces", []) if p["no"] != only]
            merged.extend(pieces_out)
            merged.sort(key=lambda p: p["no"])
        else:
            merged = pieces_out
        with open(pieces_path, "w", encoding="utf-8") as f:
            json.dump({"version": ASSET_VERSION, "pieces": merged},
                      f, ensure_ascii=False, indent=1)
        if os.path.exists(validation_path):
            with open(validation_path, encoding="utf-8") as f:
                old_v = json.load(f)
            merged_v = [p for p in old_v.get("pieces", []) if p["no"] != only]
            merged_v.extend(validation_out["pieces"])
            merged_v.sort(key=lambda p: p["no"])
            validation_out["pieces"] = merged_v
        with open(validation_path, "w", encoding="utf-8") as f:
            json.dump(validation_out, f, ensure_ascii=False, indent=1)
        print(f"pieces.json / validation.json 저장 완료 (--only {only} 병합)")
        return
    with open(os.path.join(OUTDIR, "pieces.json"), "w", encoding="utf-8") as f:
        # 3단계: version 필드 추가. app.js가 읽어 PNG/PDF/MusicXML/timeline URL에
        # ?v=버전을 붙인다 (캐시 버스팅). 구버전 app.js도 {pieces} 형태를 읽는다.
        # 200곡 격상: ASSET_VERSION=5이므로 pieces.json version도 5가 된다.
        json.dump({"version": ASSET_VERSION, "pieces": pieces_out},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUTDIR, "validation.json"), "w", encoding="utf-8") as f:
        json.dump(validation_out, f, ensure_ascii=False, indent=1)
    print("pieces.json / validation.json 저장 완료")


if __name__ == "__main__":
    main()
