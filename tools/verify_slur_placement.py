#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4단계 검증: 슬러·모르덴트·트릴·붙임줄·아티큘레이션 기둥 반대편 배치 SVG 실측.
및 빈 헤어핀 수 집계.

방법:
  - MusicXML에서 슬러 구간(마디 단위, number 1·2)을 문서 순서대로 모으고,
    SVG의 <g class="slur">도 문서 순서대로 모아 1:1로 대응시킨다
    (곡별 개수가 일치하는지 먼저 단언한다).
  - SVG 음표는 문서 순서가 MusicXML 음표 순서와 같음을 전제로 한다
    (3단계 stem 규칙 검증에서 비그레이스 본음 36,094개 전수 0오차로 확인).
  - 기둥 방향은 SVG 스템 경로에서 직접 읽는다(위쪽으로 뻗으면 up).
    기둥이 없는 음(온음표)은 build_scores._measure_stems()의
    XML 규칙값으로 대신한다(갯수를 따로 보고한다).
  - 장식음(grace) 음표는 SVG 기둥이 항상 위쪽이라 판정에서 뺀다.
    장식음 슬러(number=2)는 본음 기둥으로 판정한다.
  - 판정: 구간 내 기둥이 균일하면 그 반대쪽, 혼합이면 다수 방향의
    반대쪽(동수이면 above)이어야 한다. 슬러 위/아래는 슬러 경로 중심 y와
    구간 첫 본음 머리 y를 비교한다(3단계와 같은 정의).
사용: venv python tools/verify_slur_placement.py [--only N]
출력: stdout 요약 + tools/verify_slur_placement.json (곡별 상세)
"""
import os, sys, json, re, argparse
import xml.etree.ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# 데이터 경로: 구버전 기준선 측정 시 VERIFY_BASE로 옛 빌드 폴더를 가리킨다.
# import(build_scores·extract_measure_boxes)는 항상 이 스크립트 폴더(신버전)에서 한다.
BASE = os.environ.get("VERIFY_BASE") or os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, "/home/hatch/workspace/haegeum-lounge-src/tools")
import extract_measure_boxes as emb
import build_scores as bs

NS = emb.NS
IDENT = emb.IDENT


def walk(el, t, notes, slurs, items):
    if el.tag == NS + "svg":
        vb = el.attrib.get("viewBox")
        if vb:
            nums = [float(v) for v in re.findall(emb._NUM, vb)]
            if len(nums) == 4:
                _, _, vbw, vbh = nums
                vw = emb.Extractor._len(el.attrib.get("width"), 653.0)
                vh = emb.Extractor._len(el.attrib.get("height"), 923.0)
                m = (vw / vbw if vbw else 1, 0, 0, vh / vbh if vbh else 1, 0, 0)
                t = emb.compose(t, m)
    t = emb.compose(t, emb.parse_transform(el.attrib.get("transform", "")))
    cls = el.attrib.get("class", "")
    if cls == "note":
        nh = None
        stem = None
        for g in el:
            if (g.get("class") or "") == "notehead":
                for u in g:
                    if u.tag == NS + "use":
                        tm = emb.parse_transform(u.attrib.get("transform", ""))
                        tt = emb.compose(t, tm)
                        nh = emb.apply_t(tt, 0, 0)
            if (g.get("class") or "") == "stem":
                for p in g:
                    if p.tag == NS + "path":
                        pts = emb.path_points(p.attrib.get("d", ""))
                        if len(pts) >= 2:
                            a = emb.apply_t(t, *pts[0])
                            b = emb.apply_t(t, *pts[-1])
                            stem = (a[1], b[1])
        if nh is not None:
            notes.append({"x": nh[0], "y": nh[1], "stem": stem})
    if cls == "slur":
        for p in el:
            if p.tag == NS + "path":
                pts = emb.path_points(p.attrib.get("d", ""))
                if pts:
                    ap = [emb.apply_t(t, *q) for q in pts]
                    xs = [q[0] for q in ap]
                    ys = [q[1] for q in ap]
                    slurs.append({"x0": min(xs), "x1": max(xs),
                                  "y": (min(ys) + max(ys)) / 2})
    if cls in ("mordent", "trill", "artic") or cls.startswith("tie"):
        pts = []
        for d in el.iter():
            if d.tag == NS + "path" and d.attrib.get("d"):
                pts += [emb.apply_t(t, *q) for q in emb.path_points(d.attrib["d"])]
            if d.tag == NS + "use":
                tm = emb.parse_transform(d.attrib.get("transform", ""))
                pts.append(emb.apply_t(emb.compose(t, tm), 0, 0))
            if d.tag == NS + "ellipse":
                pts.append(emb.apply_t(t, float(d.attrib.get("cx", 0)),
                                       float(d.attrib.get("cy", 0))))
        if pts:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            items.append({"cls": cls.split()[0],
                          "x0": min(xs), "x1": max(xs),
                          "y": (min(ys) + max(ys)) / 2,
                          "xc": (min(xs) + max(xs)) / 2,
                          "bulge": (pts[1][1] - pts[0][1]) if len(pts) >= 2 else 0.0,
                          "spanning": "spanning" in cls})
    for ch in el:
        walk(ch, t, notes, slurs, items)


def xml_spans_and_stems(no):
    """MusicXML에서 (슬러 구간 목록, 음표별 기둥) 반환.
    구간: (number, start_idx, stop_idx) — idx는 쉼표 제외 음표 문서 순서."""
    root = ET.parse(os.path.join(BASE, "scores", f"{no:03d}.musicxml")).getroot()
    notes = []
    is_grace = []
    spans = []
    for m in root.find("part").findall("measure"):
        mn = m.findall("note")
        stems_m = bs._measure_stems(mn)
        base = len(notes)
        for n in mn:
            if n.find("rest") is not None:
                continue
            notes.append(n)
            is_grace.append(n.find("grace") is not None)
        # 이 마디 슬러 구간 (마디 안 인덱스 기준). 장식음 슬러(number=2)가
        # 본슬러(number=1)보다 먼저 시작하는 마디가 있어, 번호별로 따로
        # 모으면 SVG 문서 순서와 어긋난다. 음표 순서대로 한 번만 스캔해
        # 시작 순서대로 모은다.
        def doc_idx(k):
            return base + sum(
                1 for q in mn[:k] if q.find("rest") is None)
        open_by_num = {}
        for i, n in enumerate(mn):
            nots = n.find("notations")
            if nots is None:
                continue
            for s in nots.findall("slur"):
                num = s.get("number")
                if s.get("type") == "start":
                    open_by_num[num] = i
                elif s.get("type") == "stop" and num in open_by_num:
                    spans.append((num, doc_idx(open_by_num.pop(num)),
                                  doc_idx(i)))
    # 음표별 기둥 (XML 규칙값; SVG 스템이 없을 때만 쓴다)
    xml_stem = [None] * len(notes)
    root2 = root
    idx = 0
    for m in root2.find("part").findall("measure"):
        mn = m.findall("note")
        stems_m = bs._measure_stems(mn)
        for n in mn:
            if n.find("rest") is not None:
                continue
            xml_stem[idx] = stems_m.get(id(n))
            idx += 1
    return spans, notes, is_grace, xml_stem


def svg_stem_dir(svg_note):
    stem = svg_note["stem"]
    if stem is None:
        return None
    y1, y2 = stem
    if y2 < svg_note["y"] - 1:
        return "up"
    if y2 > svg_note["y"] + 1:
        return "down"
    return None


def check_piece(no):
    spans, _xn, is_grace, xml_stem = xml_spans_and_stems(no)
    root = ET.parse(os.path.join(BASE, "tools", "svg", f"{no:03d}.svg")).getroot()
    notes, slurs, items = [], [], []
    walk(root, IDENT, notes, slurs, items)
    assert len(notes) == len(_xn), f"#{no} 음표 수 불일치 SVG {len(notes)} XML {len(_xn)}"
    assert len(slurs) == len(spans), \
        f"#{no} 슬러 수 불일치 SVG {len(slurs)} XML {len(spans)}"
    r = {"no": no, "slur_total": len(slurs),
         "uniform_total": 0, "uniform_bad": [],
         "mixed_total": 0, "mixed_bad": [],
         "stemless_notes_in_spans": 0, "unjudged": 0,
         "mordent": {"total": 0, "bad": []},
         "trill": {"total": 0, "bad": []},
         "artic": {"total": 0, "bad": []},
         "tie": {"total": 0, "bad_both": [], "ok_one": 0, "no_pair": 0},
         "hairpin_total": 0, "hairpin_empty": 0}
    # --- 슬러 ---
    for si, (num, s_idx, e_idx) in enumerate(spans):
        s = slurs[si]
        idxs = [k for k in range(s_idx, e_idx + 1) if not is_grace[k]]
        dirs = []
        for k in idxs:
            d = svg_stem_dir(notes[k])
            if d is None:
                r["stemless_notes_in_spans"] += 1
                d = xml_stem[k]
            if d is not None:
                dirs.append(d)
        if not dirs:
            r["unjudged"] += 1
            continue
        # 위/아래 판정: 슬러 중심 y와 구간 본음 머리들의 평균 y를 비교한다.
        # 첫 음 기준(3단계 정의)은 음높이 도약이 큰 구간에서 오판한다
        # (위쪽 슬러라도 높은 첫 음 머리보다 아래에 있을 수 있다).
        # 첫 음 기준 값도 따로 기록해 둔다.
        mean_y = sum(notes[k]["y"] for k in idxs) / len(idxs)
        slur_above = s["y"] < mean_y
        slur_above_first = s["y"] < notes[idxs[0]]["y"]
        ups = dirs.count("up")
        downs = dirs.count("down")
        uniform = (ups == 0 or downs == 0)
        place_ok = (bs._slur_span_placement(dirs) ==
                    ("above" if slur_above else "below"))
        if uniform:
            r["uniform_total"] += 1
            if not place_ok:
                r["uniform_bad"].append({"span": si, "number": num,
                                         "start": s_idx, "stop": e_idx,
                                         "stems": dirs,
                                         "slur_above": slur_above,
                                         "slur_above_first": slur_above_first})
        else:
            r["mixed_total"] += 1
            if not place_ok:
                r["mixed_bad"].append({"span": si, "number": num,
                                       "start": s_idx, "stop": e_idx,
                                       "stems": dirs,
                                       "slur_above": slur_above,
                                       "slur_above_first": slur_above_first})
    # --- 모르덴트·트릴·아티큘레이션: 가장 가까운 본음 기준 ---
    for it in items:
        cls = it["cls"]
        if cls not in ("mordent", "trill", "artic"):
            continue
        cand = []
        for i, n in enumerate(notes):
            if is_grace[i]:
                continue
            cand.append((abs(n["x"] - it["xc"]) + abs(n["y"] - it["y"]),
                         abs(n["x"] - it["xc"]), abs(n["y"] - it["y"]), i))
        cand.sort()
        _dist, dx, dy, i = cand[0]
        if dx > 200 or dy > 600:
            continue
        st = svg_stem_dir(notes[i]) or xml_stem[i]
        above = it["y"] < notes[i]["y"]
        ok = (st == "up" and not above) or (st == "down" and above)
        r[cls]["total"] += 1
        if not ok:
            r[cls]["bad"].append({"note_idx": i, "stem": st,
                                  "above": above})
    # --- 붙임줄: Verovio는 붙임줄을 쌍의 시작 음 기둥 반대편에 둔다
    # (끝 음 기둥이 시작 음과 다르면 한쪽에만 맞는 것처럼 보인다).
    # 단을 넘는 붙임줄(spanning)은 두 조각으로 그려지므로, 가장 가까운
    # 음이 속한 쌍의 시작 음 기둥으로 판정한다. bulge 부호로 판정.
    pair_start = {}
    for i, n in enumerate(_xn):
        if is_grace[i]:
            continue
        if any(t.get("type") == "start" for t in n.findall("tie")):
            for j in range(i + 1, len(_xn)):
                if is_grace[j]:
                    continue
                if any(t.get("type") == "stop"
                       for t in _xn[j].findall("tie")):
                    pair_start[i] = i
                    pair_start[j] = i
                    break
                break
    for it in [t for t in items if t["cls"] == "tie"]:
        cand = []
        for i, n in enumerate(notes):
            if is_grace[i]:
                continue
            cand.append((abs(n["x"] - it["xc"]) + abs(n["y"] - it["y"]), i))
        cand.sort()
        i = cand[0][1]
        r["tie"]["total"] += 1
        s = pair_start.get(i)
        if s is None:
            r["tie"]["no_pair"] += 1
            continue
        st = svg_stem_dir(notes[s]) or xml_stem[s]
        if st is None:
            r["tie"]["no_pair"] += 1
            continue
        above = it["bulge"] < 0
        ok = (st == "up" and not above) or (st == "down" and above)
        if ok:
            pass
        else:
            r["tie"]["bad_both"].append({"note": i, "pair_start": s,
                                         "stem": st, "above": above})
    # --- 헤어핀 ---
    ns = "{http://www.w3.org/2000/svg}"
    for g in root.iter(f"{ns}g"):
        if g.attrib.get("class") == "hairpin":
            r["hairpin_total"] += 1
            if len(list(g)) == 0:
                r["hairpin_empty"] += 1
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, default=None)
    args = ap.parse_args()
    targets = [args.only] if args.only else list(range(1, 201))
    tot = {"slur_total": 0, "uniform_total": 0, "uniform_bad": 0,
           "mixed_total": 0, "mixed_bad": 0, "unjudged": 0,
           "stemless": 0,
           "mordent_total": 0, "mordent_bad": 0,
           "trill_total": 0, "trill_bad": 0,
           "artic_total": 0, "artic_bad": 0,
           "tie_total": 0, "tie_bad_both": 0, "tie_ok_one": 0,
           "hairpin_total": 0, "hairpin_empty": 0}
    details = []
    for no in targets:
        r = check_piece(no)
        details.append(r)
        tot["slur_total"] += r["slur_total"]
        tot["uniform_total"] += r["uniform_total"]
        tot["uniform_bad"] += len(r["uniform_bad"])
        tot["mixed_total"] += r["mixed_total"]
        tot["mixed_bad"] += len(r["mixed_bad"])
        tot["unjudged"] += r["unjudged"]
        tot["stemless"] += r["stemless_notes_in_spans"]
        tot["mordent_total"] += r["mordent"]["total"]
        tot["mordent_bad"] += len(r["mordent"]["bad"])
        tot["trill_total"] += r["trill"]["total"]
        tot["trill_bad"] += len(r["trill"]["bad"])
        tot["artic_total"] += r["artic"]["total"]
        tot["artic_bad"] += len(r["artic"]["bad"])
        tot["tie_total"] += r["tie"]["total"]
        tot["tie_bad_both"] += len(r["tie"]["bad_both"])
        tot["tie_ok_one"] += r["tie"]["ok_one"]
        tot["hairpin_total"] += r["hairpin_total"]
        tot["hairpin_empty"] += r["hairpin_empty"]
    print(json.dumps(tot, ensure_ascii=False, indent=1))
    with open(os.path.join(BASE, "tools", "verify_slur_placement.json"),
              "w", encoding="utf-8") as f:
        json.dump({"totals": tot, "pieces": details}, f,
                  ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
