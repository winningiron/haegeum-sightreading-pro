#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4단계(추가 지시 2) 그룹핑 검증: 혼합 박 묶음의 빔·슬러·타임라인·클릭 일치.
  1. pieces.json grouping_by_measure가 1~100곡에는 없고 101~200곡에만 있는지.
  2. 최종 XML의 실제 빔이 마디별 묶음 배열과 일치하는지
     (validation.json grouping_check 집계 — build_scores가 이미 계산).
  3. 타임라인 measure_starts의 grouping이 pieces.json과 같은지.
  4. 타임라인 clicks가 혼합 마디에서 묶음 경계(8분음표 단위)와 같은지.
  5. 혼합 마디의 슬러 시작점이 빔 묶음 첫 음인지 (validation rule1 집계).
app.js buildClickSchedule과 타임라인 clicks의 일치는 node 테스트
(/tmp/test_metro_real.js — app.js에서 함수를 발췌해 실제 타임라인과 대조)로
따로 확인한다.
사용: venv python tools/verify_grouping.py
"""
import os, sys, json
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "tools"))
import build_scores as bs

DEFAULT = {"5/8": [3, 2], "7/8": [3, 2, 2], "12/8": [3, 3, 3, 3]}


def main():
    pj = json.load(open(os.path.join(BASE, "scores", "pieces.json"),
                        encoding="utf-8"))
    pieces = {p["no"]: p for p in pj["pieces"]}
    val = json.load(open(os.path.join(BASE, "scores", "validation.json"),
                         encoding="utf-8"))
    vp = {p["no"]: p for p in val["pieces"]}
    print("pieces.json version:", pj.get("version"),
          "곡 수:", len(pj["pieces"]))

    # 1. 1~100곡 혼합 묶음 없음 / 101~200곡 적용 현황
    early = {no: p.get("grouping_by_measure") or {}
             for no, p in pieces.items() if no <= 100}
    late = {no: p.get("grouping_by_measure") or {}
            for no, p in pieces.items() if no >= 101}
    print("1~100곡 혼합 묶음 있는 곡:",
          sum(1 for v in early.values() if v))
    print("101~200곡 혼합 묶음 있는 곡:",
          sum(1 for v in late.values() if v),
          "없는 곡:", [no for no, v in sorted(late.items()) if not v])
    from collections import Counter
    pat = Counter()
    tot_mixed = 0
    for no, m in late.items():
        for mi, g in m.items():
            label = None
            for c, mt in pieces[no]["sections"]:
                pass
            pat[(tuple(g))] += 1
            tot_mixed += 1
    print("혼합 묶음 적용 마디 총:", tot_mixed)
    print("패턴별 마디 수:", dict(pat))
    # 미터별 패턴 (sections로 라벨을 구한다)
    pat2 = Counter()
    for no, m in late.items():
        meters = []
        for c, mt in pieces[no]["sections"]:
            meters += [mt] * c
        for mi, g in m.items():
            pat2[(meters[int(mi) - 1], tuple(g))] += 1
    print("미터·패턴별 마디 수:", dict(pat2))

    # 2. 빔 일치 (validation grouping_check)
    bad_beam = [(no, p["validation"]["grouping_check"])
                for no, p in vp.items()
                if p["validation"].get("grouping_check", {}).get("mismatched")]
    checked = sum(p["validation"].get("grouping_check", {}).get("checked_measures", 0)
                  for p in vp.values())
    print("빔·묶음 검사 마디:", checked, "불일치 곡:", len(bad_beam),
          bad_beam[:3])

    # 3·4. 타임라인 grouping + clicks
    tl_bad_group = []
    tl_bad_click = []
    for no in range(1, 201):
        t = json.load(open(os.path.join(BASE, "scores",
                                        f"{no:03d}.timeline.json"),
                           encoding="utf-8"))
        want = {int(k): v for k, v in
                (pieces[no].get("grouping_by_measure") or {}).items()}
        ms_by_m = {e["m"]: e for e in t["measure_starts"]}
        for mi, g in want.items():
            e = ms_by_m.get(mi)
            if not e or e.get("grouping") != g:
                tl_bad_group.append((no, mi, g, e.get("grouping") if e else None))
        # 클릭 검사: 혼합 마디의 클릭이 묶음 경계와 같은지.
        # 부동소수 누적 순서 차이로 0.001초 반올림 경계가 갈릴 수 있어
        # 허용오차 0.002초로 비교한다(1~2ms는 들리지 않는 수준).
        for mi, g in want.items():
            e = ms_by_m[mi]
            eighth = (60.0 / e["bpm"]) / (3 if e["unit"] == "dotted-quarter" else 2)
            exp = []
            pos = 0.0
            for gi, sz in enumerate(g):
                exp.append((round(e["start"] + pos, 3), 2 if gi == 0 else 1))
                pos += sz * eighth
            got = [(c["t"], c["level"]) for c in t["clicks"] if c["m"] == mi]
            bad_click = (len(got) != len(exp)
                         or any(abs(a[0] - b[0]) > 0.002 or a[1] != b[1]
                                for a, b in zip(got, exp)))
            if bad_click:
                tl_bad_click.append((no, mi, g, exp, got))
    print("타임라인 grouping 불일치:", len(tl_bad_group), tl_bad_group[:5])
    print("타임라인 클릭 불일치(혼합 마디):", len(tl_bad_click),
          tl_bad_click[:5])

    # 5. 슬러 시작점 (rule1 전곡 합계)
    r1 = sum(p["validation"]["rule1_beam_mid_slur_start"]["count"]
             for p in vp.values())
    r2 = sum(p["validation"]["rule2_slur_crossing_rest"]["count"]
             for p in vp.values())
    print("rule1 빔 중간 시작 슬러:", r1, " rule2 쉼표 가로지름 슬러:", r2)


if __name__ == "__main__":
    main()
