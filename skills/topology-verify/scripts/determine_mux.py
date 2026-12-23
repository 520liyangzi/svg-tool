#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 BBP 和可选的 RRU 波长（整数 nm）选择合分波器支持的三对波长。

    python determine_mux.py 1271 1291
    python determine_mux.py 1311
    python determine_mux.py 1311 --json
"""
import argparse
import json
import sys


# mux.wavelength.type.one ~ four (service-configure.properties)
MUX_TYPE_ONE = ["1271-1291", "1311-1331", "1351-1371"]
MUX_TYPE_TWO = ["1471-1491", "1511-1531", "1551-1571"]
MUX_TYPE_THREE = ["1271-1331", "1291-1351", "1311-1371"]
MUX_TYPE_FOUR = ["1471-1531", "1491-1551", "1511-1571"]

# wdm.weave_length_map 的顺序决定单端匹配优先级，不按间隔重新排序。
WAVE_LENGTH_MAP = [
    ["1271", "1331"], ["1291", "1351"], ["1311", "1371"],
    ["1271", "1291"], ["1311", "1331"], ["1351", "1371"],
    ["1471", "1491"], ["1511", "1531"], ["1551", "1571"],
    ["1471", "1531"], ["1491", "1551"], ["1511", "1571"],
]
GROUPS = {
    20: (("TYPE_ONE", MUX_TYPE_ONE), ("TYPE_TWO", MUX_TYPE_TWO)),
    60: (("TYPE_THREE", MUX_TYPE_THREE), ("TYPE_FOUR", MUX_TYPE_FOUR)),
}


def match_peer_wavelength(wavelength):
    """取全局配对表中第一条包含该波长的记录，允许反向命中。"""
    for left, right in WAVE_LENGTH_MAP:
        if wavelength in (left, right):
            return right if wavelength == left else left
    return None


def has_wave_in_set(wdm_set, bbp_wave, rru_wave):
    return f"{bbp_wave}-{rru_wave}" in wdm_set or f"{rru_wave}-{bbp_wave}" in wdm_set


def unknown_mux(reason):
    return dict(hasMux=None, type=None, pairs=[], source=None, matchRruNm=None, reason=reason)


def mux_selection(bbp_wavelength, rru_wavelength=None):
    """保留输入波长和选组所用对端值，缺少 BBP 时不推断设备存在性。"""
    bbp = str(bbp_wavelength).strip() if bbp_wavelength is not None else ""
    rru = str(rru_wavelength).strip() if rru_wavelength is not None else ""
    if any(not (v.isascii() and v.isdecimal()) for v in (bbp, rru) if v):
        raise ValueError(f"波长必须为纯数字（单位 nm），BBP={bbp!r}, RRU={rru!r}")
    if not bbp:
        return unknown_mux("BBP 波长缺失")
    peer = rru or match_peer_wavelength(bbp)
    source = "pair" if rru else "WAVE_LENGTH_MAP"
    if peer:
        space = abs(int(bbp) - int(peer))
        for name, group in GROUPS.get(space, ()):
            if has_wave_in_set(group, bbp, peer):
                return dict(hasMux=True, type=name, pairs=group.copy(),
                            source=source, matchRruNm=peer)
    return dict(hasMux=False, type=None, pairs=[], source=source, matchRruNm=peer)


def determine_mux(bbp_wavelength, rru_wavelength=None):
    """返回命中的完整波长组，未匹配时返回 None。"""
    return mux_selection(bbp_wavelength, rru_wavelength).get("pairs") or None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bbp", help="BBP 波长，单位 nm")
    parser.add_argument("rru", nargs="?", help="RRU 波长，缺省按全局配对表取对端")
    parser.add_argument("--json", action="store_true", help="输出匹配状态、型号、三对波长及来源")
    args = parser.parse_args()
    try:
        selection = mux_selection(args.bbp, args.rru)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(selection, ensure_ascii=False, separators=(",", ":")))
    else:
        print(selection.get("pairs") or "无合分波器(未匹配到波长组)")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
