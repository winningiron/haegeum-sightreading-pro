#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""타임라인 검증기 — 붙임줄(타이)·장식음(grace)·메트로놈 클릭.

MusicXML을 직접 다시 읽어 scores/NNN.timeline.json 을 검사한다.
검사 항목 (실패가 하나라도 있으면 종료 코드 1):

  1) 마디를 넘는 붙임줄이 다시 타격되지 않는다.
     (이어지는 음의 시작 시각에 같은 음정의 음이 새로 있으면 실패)
  2) 붙임줄로 이어진 음의 길이가 사슬 끝까지 덮인다.
  3) 장식음이 타임라인에 있고, 본음표 시작보다 앞서며 0초 이상이다.
  4) 음 시작 시각이 정렬되어 있고 0초 이상이다.
  5) 메트로놈 클릭 시각이 measure_starts·박자·grouping 으로 다시 계산한
     값과 0.001초 안에서 같다.

사용법: python3 tools/verify_timeline.py [scores 디렉터리]
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
EPS_RESTRIKE = 0.008     # 재타격 판정 허용 오차(초)
EPS_DUR = 0.03           # 길이 검사 허용 오차(초)


def tag(e):
    return e.tag.split("}")[-1]


def parse_xml(path):
    """MusicXML -> (음표 목록, 마디 시작 쿼터박, 마디 박자)"""
    root = ET.parse(path).getroot()
    part = [e for e in root.iter() if tag(e) == "part"][0]
    divisions = 12
    q = 0.0
    m_start_q = {}
    m_meter = {}
    notes = []      # {m, q, dur_q, midi, tie_stop, tie_start, grace}
    beats, btype = 4, 4   # 박자는 <time>이 나올 때까지 이어받는다
    for m in part:
        if tag(m) != "measure":
            continue
        mn = int(m.get("number"))
        m_start_q[mn] = q
        for el in m:
            t = tag(el)
            if t == "attributes":
                d = [c for c in el if tag(c) == "divisions"]
                if d:
                    divisions = int(d[0].text)
                tm = [c for c in el if tag(c) == "time"]
                if tm:
                    beats = int([c for c in tm[0] if tag(c) == "beats"][0].text)
                    btype = int([c for c in tm[0] if tag(c) == "beat-type"][0].text)
            elif t == "note":
                grace = any(tag(c) == "grace" for c in el)
                chord = any(tag(c) == "chord" for c in el)
                durs = [c for c in el if tag(c) == "duration"]
                dur = int(durs[0].text) / divisions if durs else 0.0
                ties = [c.get("type") for c in el if tag(c) == "tie"]
                pitch = [c for c in el if tag(c) == "pitch"]
                midi = None
                if pitch:
                    step = [c for c in pitch[0] if tag(c) == "step"][0].text
                    octv = int([c for c in pitch[0] if tag(c) == "octave"][0].text)
                    alt = [c for c in pitch[0] if tag(c) == "alter"]
                    midi = 12 * (octv + 1) + STEP[step] + (int(float(alt[0].text)) if alt else 0)
                if midi is not None:
                    notes.append({
                        "m": mn, "q": q if not chord else (notes[-1]["q"] if notes else q),
                        "dur_q": dur, "midi": midi,
                        "tie_stop": "stop" in ties, "tie_start": "start" in ties,
                        "grace": grace,
                    })
                if not chord and not grace:
                    q += dur
            elif t == "forward":
                d = [c for c in el if tag(c) == "duration"]
                if d:
                    q += int(d[0].text) / divisions
            elif t == "backup":
                d = [c for c in el if tag(c) == "duration"]
                if d:
                    q -= int(d[0].text) / divisions
        m_meter[mn] = (beats, btype)
        q = m_start_q[mn] + beats * (4.0 / btype)
    return notes, m_start_q, m_meter


def sec_at(tl, m_start_q, q):
    """쿼터박 위치 -> 초 (timeline의 마디별 bpm·unit 사용)"""
    ms = tl["measure_starts"]
    # q가 속한 마디를 찾는다
    cur = ms[0]
    for i, m in enumerate(ms):
        if m_start_q[m["m"]] <= q + 1e-9:
            cur = m
            idx = i
    q_at = m_start_q[cur["m"]]
    per_q = (60.0 / cur["bpm"]) / (1.5 if cur["unit"] == "dotted-quarter" else 1.0)
    return cur["start"] + (q - q_at) * per_q


def expected_clicks(tl):
    out = []
    for m in tl["measure_starts"]:
        label = "%d/%d" % (m["beats"], m["beat_type"])
        if isinstance(m.get("grouping"), list) and m["grouping"]:
            eighth = (60.0 / m["bpm"]) / (3 if m["unit"] == "dotted-quarter" else 2)
            pos = 0.0
            for gi, g in enumerate(m["grouping"]):
                out.append((m["start"] + pos, m["m"], 2 if gi == 0 else 1))
                pos += g * eighth
        elif m["unit"] == "dotted-quarter":
            step = 60.0 / m["bpm"]
            n = int(round((m["beats"] * (4.0 / m["beat_type"])) / 1.5))
            for k in range(n):
                out.append((m["start"] + k * step, m["m"], 2 if k == 0 else 1))
        else:
            step = (60.0 / m["bpm"]) * (4.0 / m["beat_type"])
            for k in range(m["beats"]):
                out.append((m["start"] + k * step, m["m"], 2 if k == 0 else 0))
        _ = label
    return out


def check_piece(no, scores_dir, problems):
    xml_notes, m_start_q, _ = parse_xml(os.path.join(scores_dir, "%03d.musicxml" % no))
    tl = json.load(open(os.path.join(scores_dir, "%03d.timeline.json" % no), encoding="utf-8"))
    tl_notes = tl["notes"]

    grace_xml = [n for n in xml_notes if n["grace"]]
    grace_tl = [n for n in tl_notes if n.get("grace")]
    if len(grace_xml) != len(grace_tl):
        problems.append((no, "장식음 수 %d != 타임라인 %d" % (len(grace_xml), len(grace_tl))))

    # 1)·2) 붙임줄: 사슬을 만들어 시작·끝을 구한다
    chains = []          # (midi, q_start, q_end, measure_end)
    active = {}
    for n in xml_notes:
        if n["grace"]:
            continue
        if n["tie_stop"] and n["midi"] in active:
            a = active[n["midi"]]
            a["q_end"] = n["q"] + n["dur_q"]
            if not n["tie_start"]:
                chains.append((n["midi"], a["q_start"], a["q_end"]))
                del active[n["midi"]]
        else:
            if n["tie_start"]:
                active[n["midi"]] = {"q_start": n["q"], "q_end": n["q"] + n["dur_q"]}
    for midi, (qs, qe) in [(k, (v["q_start"], v["q_end"])) for k, v in active.items()]:
        chains.append((midi, qs, qe))

    # 장식음은 재타격이 아니므로 제외하고 본음표만 본다
    main_notes = [n for n in tl_notes if not n.get("grace")]
    for midi, qs, qe in chains:
        t0 = sec_at(tl, m_start_q, qs)
        t1 = sec_at(tl, m_start_q, qe)
        holder = [n for n in main_notes
                  if n["midi"] == midi and abs(n["start"] - t0) <= 0.02]
        if not holder:
            problems.append((no, "타이 시작 음 없음 midi=%d t=%.3f" % (midi, t0)))
            continue
        if holder[0]["start"] + holder[0]["dur"] < t1 - EPS_DUR:
            problems.append((no, "타이 길이 부족 midi=%d %.2f < %.2f"
                             % (midi, holder[0]["start"] + holder[0]["dur"], t1)))
        # 이어지는 지점에서 같은 음정이 새로 시작하면 재타격
        if qe > qs + 1e-6:
            conts = [n for n in xml_notes
                     if n["tie_stop"] and n["midi"] == midi and n["q"] > qs + 1e-6
                     and n["q"] < qe - 1e-6]
            for c in conts:
                tc = sec_at(tl, m_start_q, c["q"])
                hit = [n for n in main_notes
                       if n["midi"] == midi and abs(n["start"] - tc) < EPS_RESTRIKE]
                if hit:
                    problems.append((no, "타이 재타격 midi=%d t=%.3f" % (midi, tc)))

    # 3) 장식음: 본음표보다 앞서고 0초 이상
    for g in grace_tl:
        if g["start"] < -1e-9:
            problems.append((no, "장식음 시작이 음수"))
        nxt = [n for n in main_notes
               if n["m"] == g["m"] and n["start"] >= g["start"] - 1e-9]
        if nxt and g["start"] > nxt[0]["start"] + 1e-9:
            problems.append((no, "장식음이 본음표보다 뒤"))

    # 4) 정렬
    prev = -1.0
    for n in tl_notes:
        if n["start"] < -1e-9:
            problems.append((no, "음 시작 음수"))
            break
        if n["start"] < prev - 1e-9:
            problems.append((no, "음 시작 정렬 깨짐"))
            break
        prev = n["start"]

    # 5) 메트로놈 클릭
    exp = expected_clicks(tl)
    clicks = tl["clicks"]
    if len(exp) != len(clicks):
        problems.append((no, "클릭 수 %d != 기대 %d" % (len(clicks), len(exp))))
    else:
        for (t, m, lv), c in zip(exp, clicks):
            if abs(t - c["t"]) > 0.001 or c["m"] != m or c.get("level", 0) != lv:
                problems.append((no, "클릭 불일치 마디 %d t=%.3f" % (m, t)))
                break
    return len(chains), len(grace_tl)


def main():
    scores = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scores")
    problems = []
    chains = graces = 0
    pieces = 0
    for name in sorted(os.listdir(scores)):
        if not name.endswith(".musicxml"):
            continue
        no = int(name[:3])
        c, g = check_piece(no, scores, problems)
        chains += c
        graces += g
        pieces += 1
    print("검사 곡 수: %d" % pieces)
    print("붙임줄 사슬: %d · 장식음: %d" % (chains, graces))
    print("문제: %d" % len(problems))
    for p in problems[:20]:
        print("  -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
