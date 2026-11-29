#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""바뀐 MusicXML만 다시 렌더한다(PNG·PDF·SVG). tools/build_scores.py의
render_with_header(= Verovio 6.4.1 + Leland, 워터마크·헤더·A4 1페이지)를
그대로 쓰되, 사보 생성기 gen_scores.build_piece는 부르지 않는다.

  python3 tools/rerender_pieces.py 101 102 ...
  python3 tools/rerender_pieces.py --changed       # mixed-meter-report.json 기준
"""
import argparse
import importlib.util
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOUNGE_TOOLS = os.path.join(os.path.dirname(BASE), "haegeum-lounge", "tools")
sys.path.insert(0, LOUNGE_TOOLS)

spec = importlib.util.spec_from_file_location(
    "build_scores", os.path.join(BASE, "tools", "build_scores.py"))
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)
import gen_scores  # noqa: E402

# 이 VM에는 build_scores가 쓰는 Noto Sans CJK .ttc가 없고 .otf만 있다.
for cand in ("/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
    if os.path.exists(cand):
        gen_scores.FONT_KR = cand
        break

SCORES = os.path.join(BASE, "scores")
SVGDIR = os.path.join(BASE, "tools", "svg")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("nos", nargs="*", type=int)
    ap.add_argument("--changed", action="store_true")
    args = ap.parse_args()
    nos = list(args.nos)
    if args.changed:
        rep = json.load(open(os.path.join(SCORES, "mixed-meter-report.json"),
                             encoding="utf-8"))
        nos = [p["no"] for p in rep["pieces"] if p.get("changed_measures")]
    cfg_by_no = {c["no"]: c for c in bs.PIECES}
    for no in nos:
        cfg = cfg_by_no[no]
        total = sum(c for c, _ in cfg["sections"])
        xml = open(os.path.join(SCORES, "%03d.musicxml" % no),
                   encoding="utf-8").read()
        png, pdf, size, svg = bs.render_with_header(xml, no, SCORES, cfg, total)
        with open(os.path.join(SVGDIR, "%03d.svg" % no), "w",
                  encoding="utf-8") as f:
            f.write(svg)
        print("#%03d render %s %s" % (no, size, png), flush=True)


if __name__ == "__main__":
    main()
