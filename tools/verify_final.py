#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4단계 최종 검증 러너: 3단계 verify200 항목 + 슬러 기둥 반대편 +
헤어핀 + 그룹핑을 한 번에 돌린다. (슬러·그룹핑 상세는 전용 스크립트 참조)
사용: venv python tools/verify_final.py
"""
import json, os, sys
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORES = os.path.join(BASE, "scores")
SVGDIR = os.path.join(BASE, "tools", "svg")
BOXDIR = os.path.join(BASE, "measure-boxes")


def count(ext, d=SCORES):
    return sum(1 for n in range(1, 201)
               if os.path.exists(os.path.join(d, "%03d%s" % (n, ext))))


def main():
    print("== 파일 누락 ==")
    for ext, d, label in [(".png", SCORES, "PNG"), (".pdf", SCORES, "PDF"),
                          (".timeline.json", SCORES, "timeline"),
                          (".musicxml", SCORES, "musicxml"),
                          (".svg", SVGDIR, "SVG"),
                          (".json", BOXDIR, "measure-boxes")]:
        c = count(ext, d)
        print(f"{label}: {c}/200  누락 {200-c}")
    th = sum(1 for n in range(1, 201)
             if os.path.exists(os.path.join(SCORES, "thumbs", "%03d.png" % n)))
    print(f"thumbs: {th}/200  누락 {200-th}")
    print("piano samples:",
          sorted(os.listdir(os.path.join(BASE, "assets", "piano")))
          if os.path.isdir(os.path.join(BASE, "assets", "piano")) else "없음")

    pj = json.load(open(os.path.join(SCORES, "pieces.json"), encoding="utf-8"))
    print("pieces.json version:", pj.get("version"),
          "곡 수:", len(pj["pieces"]))
    val = json.load(open(os.path.join(SCORES, "validation.json"),
                         encoding="utf-8"))
    vp = {p["no"]: p for p in val["pieces"]}

    print("== 7단 조판 ==")
    bad7 = [no for no, p in vp.items()
            if p.get("systems_in_svg") != 7
            or len(p.get("system_measure_counts", [])) != 7]
    print("7단 불일치:", len(bad7), bad7[:20])
    badlines = [no for no, p in vp.items()
                if p.get("lines") != p.get("system_measure_counts")]
    print("lines vs SVG 단 마디수 불일치:", len(badlines), badlines[:20])
    pdf1 = [no for no, p in vp.items()
            if p["validation"].get("rule5_box_credit_footer", {}).get("pdf_pages") != 1]
    print("PDF 1페이지 아님:", len(pdf1), pdf1[:10])

    print("== 슬러·꾸밈음·헤어핀·그룹핑 (validation.json) ==")
    def tot(key, sub="mismatched"):
        return sum(p["validation"].get(key, {}).get(sub, 0)
                   for p in vp.values())
    print("rule1 빔 중간 시작 슬러:",
          sum(p["validation"]["rule1_beam_mid_slur_start"]["count"]
              for p in vp.values()))
    print("rule2 쉼표 가로지름 슬러:",
          sum(p["validation"]["rule2_slur_crossing_rest"]["count"]
              for p in vp.values()))
    print("슬러 기둥 반대편 불일치(XML):", tot("slur_stem_opposite"))
    print("꾸밈음 기둥 반대편 불일치(XML):", tot("ornament_stem_opposite"))
    print("빈 헤어핀(SVG):",
          sum(p["validation"].get("hairpin_empty", {}).get("empty", 0)
              for p in vp.values()),
          "헤어핀 총:",
          sum(p["validation"].get("hairpin_empty", {}).get("total", 0)
              for p in vp.values()))
    print("빔·묶음 불일치:",
          sum(p["validation"].get("grouping_check", {}).get("mismatched", 0)
              for p in vp.values()))
    print("슬러 placement 교정 구간 총:",
          sum(p["postprocess"].get("slur_placement", {}).get("changed", 0)
              for p in vp.values()),
          "전체 구간:",
          sum(p["postprocess"].get("slur_placement", {}).get("total_spans", 0)
              for p in vp.values()))
    print("꾸밈음 placement 교정 총:",
          sum(p["postprocess"].get("ornament_placement", {}).get("changed", 0)
              for p in vp.values()))
    hp_ext = sum(len(p["postprocess"].get("hairpin_zero_length", {}).get("extended", []))
                 for p in vp.values())
    hp_rem = sum(len(p["postprocess"].get("hairpin_zero_length", {}).get("removed", []))
                 for p in vp.values())
    print("헤어핀 0길이 연장:", hp_ext, "제거:", hp_rem)
    print("혼합 묶음 적용 마디 총:",
          sum(len(p["postprocess"].get("mixed_grouping", {}))
              for p in vp.values()))

    print("== 제목·음역·겹임시표·타이·장식음 ==")
    titles = [p["title"] for p in pj["pieces"]]
    print("제목 중복:", len(titles) - len(set(titles)))
    out_range = [(p["no"], p["range"]) for p in vp.values()
                 if p["range"]["min_midi"] < 57 or p["range"]["max_midi"] > 84]
    print("음역 벗어남(A3~C6):", len(out_range), out_range[:10])
    dbl = 0
    for n in range(1, 201):
        t = ET.parse(os.path.join(SCORES, "%03d.musicxml" % n))
        for pitch in t.getroot().iter("pitch"):
            if pitch.findtext("alter") in ("2", "-2"):
                dbl += 1
    print("겹임시표(alter ±2):", dbl)
    tie_bad = [(no, p["postprocess"]["tie_audit"]) for no, p in vp.items()
               if p["postprocess"]["tie_audit"]["tie_starts"]
               != p["postprocess"]["tie_audit"]["tie_stops"]]
    print("붙임줄 합침 누락(starts≠stops):", len(tie_bad), tie_bad[:5])
    slurred = [(no, p["postprocess"]["tie_audit"]["same_pitch_slurred_pairs"])
               for no, p in vp.items()
               if p["postprocess"]["tie_audit"]["same_pitch_slurred_pairs"] > 0]
    print("같은 음 슬러 쌍(프레이징 슬러, 3단계와 동일):",
          len(slurred), slurred)
    grace0 = []
    grace_bad = []
    for p in pj["pieces"]:
        t = ET.parse(os.path.join(SCORES, "%03d.musicxml" % p["no"]))
        n_grace = sum(1 for g in t.getroot().iter("grace"))
        if n_grace == 0:
            grace0.append(p["no"])
            if "장식음" in p.get("features", []):
                grace_bad.append(p["no"])
    print("장식음(grace) 0건인 곡(기초 초반 설계상):", len(grace0), grace0)
    print("장식음 기능인데 grace 0건인 곡(누락):", len(grace_bad), grace_bad)
    ml = sum(len(p["postprocess"].get("mordent_lower", []))
             for p in vp.values())
    mu = sum(len(p["postprocess"].get("mordent_upper", []))
             for p in vp.values())
    msk = sum(len(p["postprocess"].get("mordent_skipped", []))
             for p in vp.values())
    print("모르덴트 윗:", mu, "아랫:", ml, "skipped:", msk)
    warn = [(no, p["check_line_plan_final_warnings"]) for no, p in vp.items()
            if p.get("check_line_plan_final_warnings")]
    print("check_line_plan 최종 경고 곡:", len(warn), warn[:5])


if __name__ == "__main__":
    main()
