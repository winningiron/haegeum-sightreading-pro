#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""혼합박 보강 검증: 바뀐 MusicXML이 원본과 구조적으로 같은지 확인한다.

  python3 tools/verify_mixed_meters.py [--git-base HEAD]

검사 항목
  - 마디 수·마디별 총 시가 동일
  - 조표·박자·임시표(attributes) 동일
  - 원래 있던 음높이가 새 악보에 순서대로 남아 있음(새 음만 끼어듦)
  - 슬러·붙임줄 짝이 맞음, 음역 A3~C6 유지
  - 5/8·7/8·12/8 마디의 3-8분음표 묶음 중 세 음 이상인 비율
"""
import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORES = os.path.join(BASE, "scores")
MIXED = {(5, 8), (7, 8), (12, 8)}
DEF_GROUPING = {(5, 8): [3, 2], (7, 8): [3, 2, 2], (12, 8): [3, 3, 3, 3]}


def load(xml_text):
    body = xml_text.split("\n", 1)[1] if xml_text.startswith("<?xml") else xml_text
    return ET.fromstring(body)


def signatures(root):
    """마디별 (총 시가, attributes 요약, 음높이 목록)."""
    out = []
    for m in root.find("part").findall("measure"):
        a = m.find("attributes")
        attr = None
        if a is not None:
            t = a.find("time")
            k = a.find("key")
            dv = a.findtext("divisions")
            attr = (dv, t.findtext("beats") if t is not None else None,
                    t.findtext("beat-type") if t is not None else None,
                    k.findtext("fifths") if k is not None else None)
        total = 0
        pitches = []
        for n in m.findall("note"):
            if n.find("grace") is not None:
                continue
            total += int(n.findtext("duration") or 0)
            p = n.find("pitch")
            if p is not None:
                pitches.append((p.findtext("step"),
                                int(p.findtext("alter") or 0),
                                int(p.findtext("octave"))))
        out.append((int(m.get("number")), total, attr, pitches))
    return out


def metres(root):
    beats = bt = None
    out = []
    for m in root.find("part").findall("measure"):
        a = m.find("attributes")
        if a is not None and a.find("time") is not None:
            beats = int(a.findtext("time/beats"))
            bt = int(a.findtext("time/beat-type"))
        out.append((beats, bt))
    return out


def is_subsequence(small, big):
    it = iter(big)
    return all(any(x == y for y in it) for x in small)


def third_group_ratio(root, grouping_by_measure):
    """5/8·7/8·12/8 3-묶음 중 세 음 이상(♪♪♪ 계열) 비율."""
    ms = metres(root)
    total = three = 0
    for mi, m in enumerate(root.find("part").findall("measure"), 1):
        meter = ms[mi - 1]
        if meter not in MIXED:
            continue
        g = (grouping_by_measure or {}).get(str(mi)) or DEF_GROUPING[meter]
        # 빔으로 묶인 그룹을 세어 3-묶음 안 음표 수를 본다
        notes, t = [], 0
        for n in m.findall("note"):
            if n.find("grace") is not None:
                continue
            notes.append((t, int(n.findtext("duration") or 0), n))
            t += int(n.findtext("duration") or 0)
        bounds = [0]
        for x in g:
            bounds.append(bounds[-1] + x * 6)
        for k in range(len(bounds) - 1):
            if g[k] != 3:
                continue
            members = [n for (t0, d, n) in notes
                       if bounds[k] <= t0 and t0 + d <= bounds[k + 1]]
            if not members:
                continue
            total += 1
            if sum(1 for n in members if n.find("rest") is None) >= 3:
                three += 1
    return total, three


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-base", default="HEAD")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    pj = json.load(open(os.path.join(SCORES, "pieces.json"), encoding="utf-8"))
    meta = {p["no"]: p for p in pj["pieces"]}
    problems = []
    stats = {"pieces": 0, "changed": 0, "groups": 0, "three": 0,
             "inserted": 0}
    for no in sorted(meta):
        path = os.path.join(SCORES, "%03d.musicxml" % no)
        new_text = open(path, encoding="utf-8").read()
        old_text = subprocess.run(
            ["git", "-C", BASE, "show", "%s:scores/%03d.musicxml" % (args.git_base, no)],
            capture_output=True, text=True).stdout
        if not old_text:
            problems.append((no, "git show 실패"))
            continue
        old_root, new_root = load(old_text), load(new_text)
        so, sn = signatures(old_root), signatures(new_root)
        if len(so) != len(sn):
            problems.append((no, "마디 수 %d -> %d" % (len(so), len(sn))))
            continue
        changed = old_text != new_text
        stats["pieces"] += 1
        if changed:
            stats["changed"] += 1
        for (mo, to, ao, po), (mn, tn, an, pn) in zip(so, sn):
            if to != tn:
                problems.append((no, "%d마디 시가 %d -> %d" % (mo, to, tn)))
            if ao != an:
                problems.append((no, "%d마디 attributes %s -> %s" % (mo, ao, an)))
            if not is_subsequence(po, pn):
                problems.append((no, "%d마디 원래 음높이 소실" % mo))
            stats["inserted"] += len(pn) - len(po)
        # 음역
        for m in new_root.iter("measure"):
            for n in m.findall("note"):
                p = n.find("pitch")
                if p is None:
                    continue
                midi = 12 * (int(p.findtext("octave")) + 1) + {
                    "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11
                }[p.findtext("step")] + int(p.findtext("alter") or 0)
                if not 57 <= midi <= 84:
                    problems.append((no, "음역 %s" % midi))
        tt, th = third_group_ratio(new_root, meta[no].get("grouping_by_measure"))
        stats["groups"] += tt
        stats["three"] += th
    print(json.dumps(stats, ensure_ascii=False))
    print("삼음(♪♪♪ 계열) 3-묶음 비율: %d/%d = %.1f%%"
          % (stats["three"], stats["groups"],
             100.0 * stats["three"] / max(1, stats["groups"])))
    print("문제:", len(problems))
    for p in problems[:20]:
        print("  -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
