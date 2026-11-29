#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""혼합박(5/8·7/8·12/8) 3-8분음표 묶음 보강.

사용자 지적(2026-11-29): "7/8 2+3+2에서 가운데 3이 8분+4분처럼 뭉개지지 않고
8분음표 3개(♪ ♪ ♪)가 살아서 다양하게 쓰였으면 좋고, 5/8·7/8도 더 다양하게."

하는 일
1) 묶음(강세 그룹) 다양화 — 5/8·7/8·12/8 마디에서 음표 경계와 실제로 맞아떨어지는
   묶음(3+2 / 2+3, 3+2+2 / 2+3+2 / 2+2+3, 3+3+3+3 / 2+2+2+3+3 …)을 곡·마디마다
   돌려 가며 고르고, 그 경계대로 빔(beam)을 다시 묶는다. 16분음표·장식음이 있는
   마디는 빔을 건드리지 않는다(2차 빔이 깨진다).
2) 3-8분음표 묶음 보강 — 묶음 안이 음 하나(점4분음표)나 둘(8분+4분)뿐이면
   ♪♪♪ 또는 점8분+16분+8분, 8분+16분+16분+8분으로 나눠 세 음이 살아 있는 리듬으로
   만든다. 새 음높이는 조표의 음계 안 이웃음·경과음으로만 골라 임시표가 생기지
   않는다. 쉼표·붙임줄·16분음표·장식음이 낀 묶음은 손대지 않는다.
3) 슬러 시작점 교정 — 빔(묶음) 중간에서 시작하던 슬러(number=1)를 묶음 첫 음으로
   옮긴다(옮길 수 없으면 제거). 기존 postprocess와 같은 규칙.
4) 임시표 정리 — 손댄 마디의 <accidental>을 조표·마디 안 앞 음 기준으로 맞춘다.

출력: scores/NNN.musicxml 갱신, scores/mixed-meter-report.json,
      pieces.json의 grouping_by_measure 갱신(--write-pieces).

실행:
  python3 tools/enrich_mixed_meters.py --dry-run            # 집계만
  python3 tools/enrich_mixed_meters.py --only 101 102       # 몇 곡만
  python3 tools/enrich_mixed_meters.py --write --write-pieces
"""
import argparse
import copy
import hashlib
import json
import os
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORES = os.path.join(BASE, "scores")

STEPS = ["C", "D", "E", "F", "G", "A", "B"]
STEP_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"]
FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"]
LOW_MIDI, HIGH_MIDI = 57, 84          # A3 ~ C6 (악보 음역)
MIXED = {(5, 8), (7, 8), (12, 8)}
DEF_GROUPING = {(5, 8): [3, 2], (7, 8): [3, 2, 2], (12, 8): [3, 3, 3, 3]}
VARIANTS = {
    (5, 8): [[3, 2], [2, 3]],
    (7, 8): [[3, 2, 2], [2, 3, 2], [2, 2, 3]],
    (12, 8): [[3, 3, 3, 3], [2, 2, 2, 3, 3], [3, 2, 2, 2, 3], [3, 3, 2, 2, 2]],
}
HEADER = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
          '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 '
          'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n')


# ------------------------------------------------------------------ 음악 도우미
def key_alters(fifths):
    alt = {s: 0 for s in STEPS}
    if fifths > 0:
        for s in SHARP_ORDER[:fifths]:
            alt[s] = 1
    elif fifths < 0:
        for s in FLAT_ORDER[:-fifths]:
            alt[s] = -1
    return alt


def midi_of(pitch):
    step, alter, octv = pitch
    return 12 * (octv + 1) + STEP_SEMI[step] + (alter or 0)


def dia(pitch):
    return 7 * pitch[2] + STEPS.index(pitch[0])


def from_dia(d, alter):
    return (STEPS[d % 7], alter[STEPS[d % 7]], d // 7)


def note_pitch(n):
    p = n.find("pitch")
    if p is None:
        return None
    return (p.findtext("step"), int(p.findtext("alter") or 0),
            int(p.findtext("octave")))


def is_grace(n):
    return n.find("grace") is not None


def is_rest(n):
    return n.find("rest") is not None


def has_tie(n):
    if n.findall("tie"):
        return True
    nots = n.find("notations")
    return nots is not None and nots.findall("tied")


def hnum(*parts):
    s = "|".join(str(p) for p in parts)
    return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:8], 16)


# ------------------------------------------------------------------ 음표 조작
def clear_beams(n):
    for b in list(n.findall("beam")):
        n.remove(b)


def add_beams(n, pairs):
    clear_beams(n)
    if not pairs:
        return
    nots = n.find("notations")
    idx = list(n).index(nots) if nots is not None else len(n)
    for k, (num, txt) in enumerate(pairs):
        b = ET.Element("beam", {"number": str(num)})
        b.text = txt
        n.insert(idx + k, b)


def set_dur_type(n, dur, typ, dot=False):
    d = n.find("duration")
    d.text = str(dur)
    t = n.find("type")
    t.text = typ
    dot_el = n.find("dot")
    if dot and dot_el is None:
        n.insert(list(n).index(t) + 1, ET.Element("dot"))
    elif not dot and dot_el is not None:
        n.remove(dot_el)


def set_pitch_el(n, pitch):
    p = n.find("pitch")
    p.find("step").text = pitch[0]
    al = p.find("alter")
    if pitch[1]:
        if al is None:
            al = ET.Element("alter")
            p.insert(1, al)
        al.text = str(pitch[1])
    elif al is not None:
        p.remove(al)
    p.find("octave").text = str(pitch[2])


def make_note(pitch, dur, typ, dot=False):
    n = ET.Element("note")
    p = ET.SubElement(n, "pitch")
    ET.SubElement(p, "step").text = pitch[0]
    if pitch[1]:
        ET.SubElement(p, "alter").text = str(pitch[1])
    ET.SubElement(p, "octave").text = str(pitch[2])
    ET.SubElement(n, "duration").text = str(dur)
    ET.SubElement(n, "type").text = typ
    if dot:
        ET.SubElement(n, "dot")
    return n


# ------------------------------------------------------------------ 마디 해석
def measure_notes(m):
    """(note 엘리먼트, 시작 시각) 목록. <backup>/<forward>가 있으면 None."""
    if m.find("backup") is not None or m.find("forward") is not None:
        return None
    out, t = [], 0
    for n in m.findall("note"):
        out.append((n, t))
        if not is_grace(n):
            t += int(n.findtext("duration") or 0)
    return out


def bounds_of(grouping, e8):
    b = [0]
    for g in grouping:
        b.append(b[-1] + g * e8)
    return b


def aligns(notes, bounds, e8):
    """모든 음표가 묶음 경계와 정확히 맞는가(경계를 걸치는 음이 없어야 빔이 맞는다)."""
    for n, t in notes:
        if is_grace(n):
            continue
        dur = int(n.findtext("duration") or 0)
        if not any(bounds[k] <= t and t + dur <= bounds[k + 1]
                   for k in range(len(bounds) - 1)):
            return False
    return True


def group_slices(notes, bounds):
    groups = [[] for _ in range(len(bounds) - 1)]
    for n, t in notes:
        if is_grace(n):
            continue
        dur = int(n.findtext("duration") or 0)
        for k in range(len(bounds) - 1):
            if bounds[k] <= t and t + dur <= bounds[k + 1]:
                groups[k].append((n, t))
                break
    return groups


def rebuild_beams(notes, bounds):
    """16분음표·장식음이 없는 마디의 8분음표 빔을 묶음 경계대로 다시 묶는다."""
    for k in range(len(bounds) - 1):
        run = []
        for n, t in notes:
            if is_grace(n) or not (bounds[k] <= t < bounds[k + 1]):
                continue
            typ = n.findtext("type")
            dur = int(n.findtext("duration") or 0)
            if is_rest(n) or typ != "eighth" or dur != 6:
                if run:
                    _write_run(run)
                    run = []
                if not is_rest(n):
                    clear_beams(n)
                continue
            run.append(n)
        if run:
            _write_run(run)


def _write_run(run):
    if len(run) == 1:
        clear_beams(run[0])
        return
    for i, n in enumerate(run):
        txt = "begin" if i == 0 else ("end" if i == len(run) - 1 else "continue")
        add_beams(n, [(1, txt)])


def beatsafe(notes):
    for n, _ in notes:
        if is_grace(n) or n.findtext("type") == "16th":
            return False
    return True


def normalize_beams(m):
    """빔 1번이 끊기지 않게 다듬는다(끝이 없는 continue/begin, 짝 없는 end).
    묶음을 다시 그리면서 앞 그룹의 'continue'가 닫히지 않으면 Verovio가
    다음 묶음까지 빔을 이어 그린다."""
    notes = [n for n in m.findall("note") if not is_grace(n)]

    def b1(n):
        for b in n.findall("beam"):
            if b.get("number") == "1":
                return b.text
        return None

    def set_b1(n, txt):
        for b in list(n.findall("beam")):
            if b.get("number") == "1":
                if txt is None:
                    n.remove(b)
                else:
                    b.text = txt
                return
        if txt is not None:
            nots = n.find("notations")
            idx = list(n).index(nots) if nots is not None else len(n)
            b = ET.Element("beam", {"number": "1"})
            b.text = txt
            n.insert(idx, b)

    prev = None
    for i, n in enumerate(notes):
        cur = b1(n)
        if cur == "continue" and prev not in ("begin", "continue"):
            set_b1(n, "begin")
            cur = "begin"
        elif cur == "end" and prev not in ("begin", "continue"):
            set_b1(n, "begin")
            cur = "begin"
        if cur in ("begin", "continue"):
            nxt = b1(notes[i + 1]) if i + 1 < len(notes) else None
            if nxt not in ("continue", "end"):
                set_b1(n, "end" if cur == "continue" else None)
                cur = b1(n)
        prev = cur


# ------------------------------------------------------------------ 음높이 고르기
def neighbor_pitch(pitch, alter, direction):
    d = dia(pitch) + direction
    cand = from_dia(d, alter)
    return cand if LOW_MIDI <= midi_of(cand) <= HIGH_MIDI else None


def approach_pitch(p1, p2, alter):
    d1, d2 = dia(p1), dia(p2)
    if d2 != d1:
        cand = from_dia(d2 - (1 if d2 > d1 else -1), alter)
        if LOW_MIDI <= midi_of(cand) <= HIGH_MIDI:
            return cand
    return p1


def passing_pair(p1, p2, alter):
    d1, d2 = dia(p1), dia(p2)
    if abs(d2 - d1) < 3:
        return None
    step = 1 if d2 > d1 else -1
    a = from_dia(d1 + step, alter)
    b = from_dia(d2 - step, alter)
    if a == b or not all(LOW_MIDI <= midi_of(x) <= HIGH_MIDI for x in (a, b)):
        return None
    return a, b


def choose_pattern(level, no, mi, gi, span, single, meter=None):
    r = hnum(no, mi, gi) % 100
    if single and meter == (12, 8) and hnum(no, mi, gi) % 3 != 0:
        # 12/8은 점4분음표의 흐름이 곡의 성격이라 3분의 1만 나눈다
        return None
    if single and level != "기초" and r % 3 == 0:
        return "P2"
    if level == "기초":
        return "P1"
    if level == "중급":
        return "P2" if r < 16 else "P1"
    if span is not None and abs(span) >= 3 and r >= 90:
        return "P3"
    return "P2" if r < 24 else "P1"


# ------------------------------------------------------------------ 3-묶음 보 reinforcement
def _beam_spec(spec):
    n = len(spec)
    if n == 3:
        if spec[0][3] or spec[1][2] == "16th":
            return [[(1, "begin")],
                    [(1, "continue"), (2, "backward hook")],
                    [(1, "end")]]
        return [[(1, "begin")], [(1, "continue")], [(1, "end")]]
    if n == 4:
        return [[(1, "begin")],
                [(1, "continue"), (2, "begin")],
                [(1, "continue"), (2, "end")],
                [(1, "end")]]
    return [[] for _ in spec]


def enrich_group(m, ns, pattern, alter, e8):
    """3-8분음표 묶음(ns: 1~2개 음표)을 살아 있는 리듬으로 바꾼다."""
    if len(ns) not in (1, 2):
        return False
    if any(is_rest(n) or has_tie(n) for n in ns):
        return False
    if any(n.findtext("type") == "16th" for n in ns):
        return False
    p1, p2 = note_pitch(ns[0]), note_pitch(ns[-1])
    if p1 is None or p2 is None:
        return False

    if len(ns) == 1:
        nb = neighbor_pitch(p1, alter, 1) or neighbor_pitch(p1, alter, -1)
        if nb is None:
            return False
        if pattern == "P2":
            spec = [(p1, e8 + 3, "eighth", True), (nb, e8 // 2, "16th", False),
                    (p1, e8, "eighth", False)]
        else:
            spec = [(p1, e8, "eighth", False), (nb, e8, "eighth", False),
                    (p1, e8, "eighth", False)]
    else:
        pair = passing_pair(p1, p2, alter) if pattern == "P3" else None
        if pattern == "P3" and pair is None:
            pattern = "P1"
        if pattern == "P3":
            a, b = pair
            spec = [(p1, e8, "eighth", False), (a, e8 // 2, "16th", False),
                    (b, e8 // 2, "16th", False), (p2, e8, "eighth", False)]
        elif pattern == "P2":
            x = approach_pitch(p1, p2, alter)
            spec = [(p1, e8 + 3, "eighth", True), (x, e8 // 2, "16th", False),
                    (p2, e8, "eighth", False)]
        else:
            x = approach_pitch(p1, p2, alter)
            spec = [(p1, e8, "eighth", False), (x, e8, "eighth", False),
                    (p2, e8, "eighth", False)]

    if sum(s[1] for s in spec) != 3 * e8:
        return False

    first = ns[0]
    if len(ns) == 1:
        last = copy.deepcopy(ns[0])
        for el in list(last.findall("notations")):
            last.remove(el)
        clear_beams(last)
    else:
        last = ns[-1]
    set_dur_type(first, spec[0][1], spec[0][2], spec[0][3])
    set_pitch_el(first, spec[0][0])
    set_dur_type(last, spec[-1][1], spec[-1][2], spec[-1][3])
    set_pitch_el(last, spec[-1][0])

    mids = [make_note(p, d, t, dot) for (p, d, t, dot) in spec[1:-1]]
    new_seq = [first] + mids + [last]
    for n, bp in zip(new_seq, _beam_spec(spec)):
        add_beams(n, bp)

    # 첫 음 자리는 그대로 두고, 새로 만든 음표만 그 뒤에 끼워 넣는다.
    # (앞에 붙은 장식음이 새 음표 뒤로 밀리지 않게 — 장식음 슬러가 깨진다)
    if len(ns) == 1:
        insert_after_first = new_seq[1:]
    else:
        insert_after_first = new_seq[1:-1]
    pos = list(m).index(first)
    for i, n in enumerate(insert_after_first):
        m.insert(pos + 1 + i, n)
    return True


# ------------------------------------------------------------------ 슬러·임시표
def fix_slurs(measure):
    notes = measure.findall("note")
    group_first, cur = {}, None
    for i, n in enumerate(notes):
        if is_grace(n):
            continue
        b1 = {b.get("number"): b.text for b in n.findall("beam")}.get("1")
        if b1 == "begin" or b1 is None:
            cur = i if b1 == "begin" else None
            group_first[i] = i
        else:
            group_first[i] = cur if cur is not None else i
    moved = removed = 0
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
                    has_start = first_nots is not None and any(
                        x.get("type") == "start" and x.get("number") == "1"
                        for x in first_nots.findall("slur"))
                    if is_rest(first_note) or is_grace(first_note) or has_start:
                        nots.remove(s)
                        removed += 1
                    else:
                        if first_nots is None:
                            first_nots = ET.SubElement(first_note, "notations")
                        ET.SubElement(first_nots, "slur",
                                      {"type": "start",
                                       "placement": s.get("placement") or "above",
                                       "number": "1"})
                        moved += 1
                    start_nots = notes[open_start].find("notations")
                    for x in list(start_nots.findall("slur")):
                        if x.get("type") == "start" and x.get("number") == "1":
                            start_nots.remove(x)
                open_start = None
    return moved, removed


def fix_accidentals(measure, key_alt):
    state = dict(key_alt)
    for n in measure.findall("note"):
        if is_grace(n) or is_rest(n):
            continue
        p = n.find("pitch")
        step = p.findtext("step")
        alter = int(p.findtext("alter") or 0)
        acc = n.find("accidental")
        need = None
        if alter != state[step]:
            need = {1: "sharp", -1: "flat", 0: "natural"}.get(alter, "natural")
            state[step] = alter
        if need is None:
            if acc is not None:
                n.remove(acc)
        else:
            if acc is None:
                acc = ET.Element("accidental")
                t = n.find("type")
                n.insert(list(n).index(t) + 1, acc)
            acc.text = need


# ------------------------------------------------------------------ 곡 처리
def choose_grouping(no, mi, meter, notes, e8, base_g):
    total = sum(int(n.findtext("duration") or 0) for n, _ in notes
                if not is_grace(n))
    cands = []
    for g in VARIANTS[meter]:
        b = bounds_of(g, e8)
        if b[-1] != total:
            continue
        if not aligns(notes, b, e8):
            continue
        if g != base_g:
            # 기본 묶음과 실제 빔이 달라지는지(2음 이상 묶음이 남는지) 확인
            if not any(len(x) >= 2 for x in group_slices(notes, b)):
                continue
        cands.append(g)
    if not cands:
        return base_g, bounds_of(base_g, e8)
    if len(cands) == 1:
        return cands[0], bounds_of(cands[0], e8)
    # 곡·마디마다 돌려 가며 고른다(같은 곡이 늘 같은 묶음이 되지 않게).
    pick = cands[(no + mi) % len(cands)]
    return pick, bounds_of(pick, e8)


def process_piece(no, level, gm_old, write):
    path = os.path.join(SCORES, "%03d.musicxml" % no)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    body = text.split("\n", 1)[1] if text.startswith("<?xml") else text
    root = ET.fromstring(body)
    part = root.find("part")
    measures = part.findall("measure")

    meters, keys, divs = [], [], []
    beats = bt = None
    fifths = 0
    div = 12
    for m in measures:
        a = m.find("attributes")
        if a is not None:
            tm = a.find("time")
            if tm is not None:
                beats = int(tm.findtext("beats"))
                bt = int(tm.findtext("beat-type"))
            ke = a.find("key")
            if ke is not None:
                fifths = int(ke.findtext("fifths"))
            dv = a.findtext("divisions")
            if dv:
                div = int(dv)
        meters.append((beats, bt))
        keys.append(fifths)
        divs.append(div)

    e8 = div // 2
    report = {"no": no, "level": level, "changed_measures": [],
              "grouping": {}, "enriched": 0, "slur_moved": 0,
              "slur_removed": 0}
    if e8 != 6:
        report["skipped"] = "divisions=%d" % div
        return report, {}

    new_grouping = {}
    for mi, m in enumerate(measures, 1):
        meter = meters[mi - 1]
        if meter not in MIXED:
            continue
        notes = measure_notes(m)
        if notes is None:
            continue
        alter = key_alters(keys[mi - 1])
        old_g = (gm_old or {}).get(str(mi))
        base_g = old_g or DEF_GROUPING[meter]
        total = sum(int(n.findtext("duration") or 0) for n, _ in notes
                    if not is_grace(n))
        if bounds_of(base_g, e8)[-1] != total:
            continue                       # 픽업·변칙 마디는 그대로 둔다
        safe = beatsafe(notes)
        if safe:
            grouping, bounds = choose_grouping(no, mi, meter, notes, e8, base_g)
        else:
            # 16분음표·장식음이 있으면 빔을 다시 묶지 않으므로 묶음도 그대로 둔다
            grouping, bounds = base_g, bounds_of(base_g, e8)

        changed = False
        groups = group_slices(notes, bounds)
        for gi, members in enumerate(groups):
            if grouping[gi] != 3 or not members:
                continue
            if members[0][1] != bounds[gi]:
                continue
            ns = [n for n, _ in members]
            if len(ns) not in (1, 2):
                continue
            if any(is_rest(n) or is_grace(n) or has_tie(n) for n in ns):
                continue
            if any(n.findtext("type") == "16th" for n in ns):
                continue
            p1, p2 = note_pitch(ns[0]), note_pitch(ns[-1])
            if p1 is None or p2 is None:
                continue
            span = dia(p2) - dia(p1) if len(ns) == 2 else None
            pat = choose_pattern(level, no, mi, gi, span, len(ns) == 1, meter)
            if pat and enrich_group(m, ns, pat, alter, e8):
                report["enriched"] += 1
                changed = True

        if safe:
            cur_notes = measure_notes(m) or notes
            rebuild_beams(cur_notes, bounds)
            normalize_beams(m)
        elif changed:
            normalize_beams(m)
        if safe or changed:
            mv, rm = fix_slurs(m)
            report["slur_moved"] += mv
            report["slur_removed"] += rm

        if grouping != DEF_GROUPING[meter] or old_g:
            new_grouping[str(mi)] = list(grouping)
        if changed or grouping != base_g:
            fix_accidentals(m, alter)
            report["changed_measures"].append(mi)
            report["grouping"][str(mi)] = list(grouping)

    if not report["changed_measures"]:
        return report, new_grouping

    ET.indent(root, space="  ")
    out = HEADER + ET.tostring(root, encoding="unicode")
    if write:
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)
    return report, new_grouping


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, nargs="*", default=None)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write-pieces", action="store_true")
    args = ap.parse_args()
    write = bool(args.write) and not args.dry_run
    pj_path = os.path.join(SCORES, "pieces.json")
    pj = json.load(open(pj_path, encoding="utf-8"))
    meta = {p["no"]: p for p in pj["pieces"]}

    targets = (args.only if args.only else sorted(meta))
    reports, totals = [], {"enriched": 0, "measures": 0, "pieces": 0,
                           "slur_moved": 0, "slur_removed": 0,
                           "grouping_measures": 0}
    for no in targets:
        p = meta[no]
        gm = p.get("grouping_by_measure") or {}
        rep, new_g = process_piece(no, p["level"], gm, write)
        reports.append(rep)
        if rep.get("changed_measures"):
            totals["pieces"] += 1
            totals["measures"] += len(rep["changed_measures"])
            totals["enriched"] += rep["enriched"]
            totals["slur_moved"] += rep["slur_moved"]
            totals["slur_removed"] += rep["slur_removed"]
            totals["grouping_measures"] += len(rep["grouping"])
        if write and args.write_pieces and new_g:
            p["grouping_by_measure"] = {k: v for k, v in sorted(
                new_g.items(), key=lambda kv: int(kv[0]))}

    print(json.dumps(totals, ensure_ascii=False))
    if write:
        with open(os.path.join(SCORES, "mixed-meter-report.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"totals": totals, "pieces": reports},
                      f, ensure_ascii=False, indent=1)
        if args.write_pieces:
            with open(pj_path, "w", encoding="utf-8") as f:
                json.dump(pj, f, ensure_ascii=False, indent=1)
            print("pieces.json grouping_by_measure 갱신")
    else:
        for rep in reports:
            if rep.get("changed_measures") and len(reports) < 30:
                print(rep["no"], rep["level"], "마디", len(rep["changed_measures"]),
                      "보강", rep["enriched"], "묶음", len(rep["grouping"]))


if __name__ == "__main__":
    main()
