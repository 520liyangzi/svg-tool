"""Choose only an unambiguous single target or a user-specified scope."""
from collections import Counter, defaultdict
from typing import NamedTuple, Optional

from determine_mux import mux_selection, unknown_mux
from port_evidence import extract_port
from sfp_input import port_id
from verify_svg import dumps


class Target(NamedTuple):
    bbp: str
    rru: Optional[str]
    image: Optional[str]


def index_ports(rows):
    """Assign a stable number per unique address. Never assign endpoint roles here."""
    observed = defaultdict(list)
    invalid_waves, conflicting_waves = set(), set()
    for row in rows:
        if row.get("invalidWavelength"):
            invalid_waves.add(row["port"])
        if row.get("waveConflict"):
            conflicting_waves.add(row["port"])
        pair = (row["supportOtdr"], row["wavelength"])
        if pair not in observed[row["port"]]:
            observed[row["port"]].append(pair)
    index = {}
    for port, observations in observed.items():
        flag, wave = zip(*observations)
        index[port] = dict(support=flag[0] if len(set(flag)) == 1 else None,
                           wave=wave[0] if len(set(wave)) == 1 else None,
                           waveConflict=len(set(wave)) > 1 or port in conflicting_waves,
                           invalidWave=port in invalid_waves,
                           conflicts=observations if len(observations) > 1 else [])
    return index


def inventory(index, images):
    yield "SFP [编号,端口,支持OTDR,波长(nm),可选冲突记录]"
    for pos, (port, facts) in enumerate(index.items(), 1):
        values = [f"P{pos}", port, facts["support"], facts["wave"]]
        if facts["conflicts"]:
            values.append(facts["conflicts"])
        if facts["invalidWave"]:
            values.append("波长格式异常")
        if facts["waveConflict"] and not facts["conflicts"]:
            values.append("波长冲突")
        yield dumps(values)
    yield "SVG [编号,文件名]"
    for ref, path in images.items():
        yield dumps([ref, path.name])


def single_target(index, images):
    """Unknown capabilities or conflicting candidate rows cannot prove uniqueness."""
    candidates = [key for key, row in index.items() if row["support"] is not False]
    if len(images) == 1 and len(candidates) == 1:
        key = candidates[0]
        if index[key]["support"] is True and not index[key]["conflicts"] and not index[key]["waveConflict"]:
            return Target(key, None, next(iter(images)))
    return None


def resolve_targets(index, images, pairs, port=None):
    """Only user-supplied pairings determine the expected endpoints and coverage."""
    aliases = {f"P{i}": key for i, key in enumerate(index, 1)}

    def resolve(value):
        key = aliases.get(value.upper()) or port_id(value)
        if not key:
            raise ValueError("请使用清单中的 P 编号或完整的柜-框-槽-端口号")
        return key

    if port:
        args = (port,) if isinstance(port, str) else port
        if len(args) not in (1, 2):
            raise ValueError("--port 需要一个 BBP 端口，可再指定图号 F1")
        pairs = [(args[0], None, *args[1:])]
    targets = []
    used_files, used_bbp, used_rru = set(), set(), set()
    for args in pairs:
        if len(args) not in (2, 3):
            raise ValueError("--pair 需要 BBP 和 RRU 两个端口，可再指定图号 F1")
        bbp = resolve(args[0])
        rru = resolve(args[1]) if args[1] else None
        ref = args[2].upper() if len(args) == 3 else None
        if ref and ref not in images:
            raise ValueError("指定的 SVG 图号不在本次清单中")
        if ref and ref in used_files:
            raise ValueError("同一张图不能重复分配，请确认图号")
        if bbp in used_bbp:
            raise ValueError("同一个 BBP 端口被重复选择，请确认配对")
        if bbp == rru or bbp in used_rru or rru in used_bbp:
            raise ValueError("端口角色冲突，请确认 BBP 和 RRU")
        used_bbp.add(bbp)
        used_rru.add(rru)
        used_files.add(ref)
        if len(pairs) == len(images) == 1:
            # A wrong port printed in the only supplied drawing is a discrepancy.
            ref = next(iter(images))
        targets.append(Target(bbp, rru, ref))
    return targets


def selected_images(images, targets):
    pinned = {t.image for t in targets}
    if None in pinned:
        return images
    return {ref: path for ref, path in images.items() if ref in pinned}


def _endpoint(index, key, role):
    facts = index.get(key)
    if not facts:
        # The user can identify a remote port even when only the BBP was queried.
        if role == "RRU":
            return None, None, []
        return None, None, [f"SFP 未列出 {role} 端口"]
    issues = []
    if facts["conflicts"]:
        issues.append(f"{role} SFP 记录冲突 " + dumps(facts["conflicts"]))
    if role == "BBP" and not facts["wave"]:
        issues.append(f"{role} 预期波长待确认")
    return facts["support"], facts["wave"], issues


def _compare_side(seen, role, port, wave, issues):
    if port:
        issues.extend(seen["issues"])
        if seen["port"] and port != seen["port"]:
            issues.append(f"{role} 端口不符，预期 {port}")
        if wave and seen["wavelength"] and wave != seen["wavelength"]:
            issues.append(f"{role} 波长不符，预期 {wave} nm")
    return [seen["port"], seen["wavelength"], seen["evidence"]]


def _mux_evidence(index, bbp, rru, wave, peer_wave):
    """Only normalized SFP values may select a MUX, never the SVG labels."""
    for role, port, value in (("BBP", bbp, wave), ("RRU", rru, peer_wave)):
        facts = index.get(port, {})
        if facts.get("waveConflict"):
            return unknown_mux(role + " 波长冲突")
        if facts.get("invalidWave") or (value and not value.isdecimal()):
            return unknown_mux(role + " 波长必须为整数 nm")
    return mux_selection(wave, peer_wave)


def compare_ports(index, records, targets):
    """Scope missing/duplicate checks to selected BBPs, never to all SFP entries."""
    pinned = {t.image for t in targets if t.image}
    candidates = defaultdict(list)
    bbps = {}
    for ref, record in records.items():
        bbps[ref] = extract_port(record)
        if ref not in pinned:
            candidates[bbps[ref]["port"]].append(ref)
    lines, pair_rows, drawings, matched, layers = [], [], [], {}, []
    mux_rows = []
    scoped = set()
    supported = unknown = 0
    for target in targets:
        bbp, rru, ref = target
        refs = [ref] if ref else candidates.get(bbp, [])
        scoped.update(refs)
        capable, wave, issues = _endpoint(index, bbp, "BBP")
        _, peer_wave, peer_issues = _endpoint(index, rru, "RRU")
        if capable is True:
            supported += 1
        elif capable is False:
            issues.append("选定 BBP 不支持 OTDR")
        else:
            unknown += 1
            issues.append("OTDR 能力待确认")
        if not refs:
            unassigned = candidates.get(None, [])
            if unassigned:
                issues.append("未匹配，存在端口不明的图，请指定图号")
                if any(records[r]["mode"] == "INVALID" for r in unassigned):
                    issues.append("有未分配文件无法解析 SVG")
            else:
                issues.append("缺图")
        elif len(refs) > 1:
            issues.append("同端口重复图，请指定图号")
        elif capable is True and records[refs[0]]["mode"] != "INVALID":
            matched[bbp] = refs[0]
        lines.append(dumps([bbp, capable, wave, refs, issues]))
        pair_rows.append(dumps([bbp, rru, [wave, peer_wave], refs, peer_issues]))
        mux = _mux_evidence(index, bbp, rru, wave, peer_wave)
        mux_rows.append("MUX " + dumps(dict(files=refs, bbp=bbp, rru=rru, bbpNm=wave,
                                             rruNm=peer_wave, **mux)))
        for item in refs:
            record = records[item]
            errors = []
            if record["mode"] == "INVALID":
                left = right = None
                errors.append("无法解析 SVG")
            else:
                left = _compare_side(bbps[item], "BBP", bbp, wave, errors)
                peer = extract_port(record, "rru", require_wave=peer_wave is not None)
                right = _compare_side(peer, "RRU", rru, peer_wave, errors)
                for role, seen in (("BBP", bbps[item]), ("RRU", peer)):
                    for layer in seen.get("layers", []):
                        layers.append(dumps([item, role, *layer]))
            checks = Counter(c["code"] for c in record["tables"]["checks"].values())
            drawings.append(dumps([item, record["file"], record["mode"], left, right, errors, checks]))
    counts = (f"本次选择 {len(targets)} 个 BBP，支持 OTDR {supported} 个，能力待确认 {unknown} 个，"
              f"范围内 SVG {len(drawings)} 张，唯一匹配 {len(matched)} 个（仅图号分配）")
    lines[:0] = [counts, "SFP [BBP,支持OTDR,波长(nm),图号,问题]"]
    lines.append("配对 [BBP,RRU,SFP波长对[BBP,RRU](nm),图号,问题]")
    lines.extend(pair_rows)
    lines.extend(mux_rows)
    absent = sorted({t.rru for t in targets if t.rru and t.rru not in index})
    if absent:
        lines.append("SFP 未查询到的对端（仅已知端口）" + dumps(absent))
    lines.append("SVG [图号,文件,模式,BBP,RRU,问题,checks] 两端均为[图中端口,波长(nm),文字编号]")
    lines.extend(drawings)
    if layers:
        lines.append("分层 [图号,端点,层编号,层名,可见,组,端口,波长,文字,问题]")
        lines.extend(layers)
    return lines, matched, scoped
