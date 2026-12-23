#!/usr/bin/env python3
"""Plan the OTDR review. Only the host agent can dispatch subagents."""
import argparse
import json
from pathlib import Path
import re
import sys

# These ranges identify ownership only. No rule outcomes are inferred from an ID.
CHAPTERS = {
    1: ("P", 9), 2: ("D", 30), 3: ("B", 10), 4: ("C", 8), 5: ("F", 9),
    6: ("N", 6), 7: ("U", 6), 8: ("T", 5), 9: ("M", 9), 10: ("E", 19), 11: ("L", 18)
}
GROUPS = {"layout": (1, 4, 11), "elements": (5, 6, 9), "devices": (3, 7, 8), "events": (10,)}
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)")
NUMBER = re.compile(r"^(?:第\s*(\d+)\s*章|(\d+)(?!\d|[.．]\d)(?=[ .．:：、)）\t]|$))")
BASELINE = re.compile(r"基线|baseline|^第\s*十四\s*章", re.I)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def chapter_ranges(text):
    """Locate numbered chapters and candidate baseline sections without judging applicability."""
    lines = text.splitlines()
    headings = []
    fence = None
    for n, line in enumerate(lines, 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        h = HEADING.match(line)
        if h:
            title = h[2].strip("* \t")
            m = NUMBER.match(title)
            chapter = int(m[1] or m[2]) if m else None
            headings.append((n, len(h[1]), chapter, chapter == 14 or bool(BASELINE.search(title))))
    spans = {}
    baseline_lines = []
    # Non-numbered headings at the same level are boundaries too.
    for i, (start, level, chapter, baseline) in enumerate(headings):
        # A matching parent section already includes all its child headings.
        if baseline_lines and start <= baseline_lines[-1][1]:
            baseline = False
        if chapter not in CHAPTERS and not baseline:
            continue
        end = next((n-1 for n, depth, _, _ in headings[i+1:] if depth <= level), len(lines))
        if baseline:
            baseline_lines.append([start, end])
        if chapter in CHAPTERS:
            spans[chapter] = None if chapter in spans else [start, end]
    # Do not route a whole document or a nested second chapter as one rule group.
    for n, span in list(spans.items()):
        if span and any(span[0] < line <= span[1] and chapter is not None
                        for line, _, chapter, _ in headings):
            spans[n] = None
    return spans, baseline_lines


def plan(slots, kb=None):
    """Balance the four domains across available workers, including the coordinator."""
    lanes = list(GROUPS)
    if slots >= 4:
        agents, main = [[lane] for lane in lanes], []
    elif slots == 3:
        agents, main = [[lane] for lane in lanes[:3]], lanes[3:]
    elif slots == 2:
        agents, main = [[lanes[0]], [lanes[1]]], lanes[2:]
    elif slots == 1:
        agents, main = [[lanes[0], lanes[3]]], lanes[1:3]
    else:
        agents, main = [], lanes
    manifest = {}
    for group, chapters in {"shared": (2,), **GROUPS}.items():
        manifest[group] = {str(n): f"{CHAPTERS[n][0]}-01~{CHAPTERS[n][1]:02}" for n in chapters}
    result = dict(owners=manifest, once="shared", subagents=agents, coordinator=main)
    if kb is not None:
        spans, baseline_lines = chapter_ranges(kb)
        result["lines"] = {str(n): spans.get(n) for n in CHAPTERS}
        result["baselineLines"] = baseline_lines
    return result


def main():
    p = argparse.ArgumentParser(description="生成分工与知识库章节行号，交给宿主并行执行")
    p.add_argument("--slots", type=int, default=4, help="主任务之外可用的子代理数量，默认 4")
    p.add_argument("--kb", type=Path, help="可选的 UTF-8 Markdown 知识库，只输出行号，不输出正文")
    args = p.parse_args()
    if args.slots < 0:
        p.error("--slots 不能为负数")
    try:
        kb = args.kb.read_text(encoding="utf-8-sig") if args.kb else None
    except (OSError, UnicodeError):
        p.error("无法索引该知识库，请按已审核的章节或规则号定位")
    print(json.dumps(plan(args.slots, kb), separators=(",", ":")))


if __name__ == "__main__":
    sys.exit(main())
