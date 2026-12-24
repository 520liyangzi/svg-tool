"""把已核对的批次结果排成一份本地 Markdown，不读取附件或重判业务规则。"""
from collections import Counter
from html import escape
from pathlib import Path, PureWindowsPath

STATUS = {"FAIL": "不通过", "UNKNOWN": "待确认", "BLOCKED": "受阻",
          "PENDING": "未跑", "PASS": "通过", "NA": "不适用"}
STAGES = {"assembly": "组装", "svg": "绘图"}
FILES = {"input": "组装输入", "response": "实际响应", "svg": "实际 SVG",
         "sfp": "DSP SFP", "optpath": "DSP OPTPATHQUALITYDET", "baseline": "基线"}
SPECIAL = {ord(c): f"&#{ord(c)};" for c in r"\|`[]!*_~$:@"}


def _text(value):
    text = " ↵ ".join(str(value).splitlines())
    return escape(text, quote=False).translate(SPECIAL)


def _counts(rows):
    counts = Counter(rows)
    return "，".join(f"{label} {counts[k]}" for k, label in STATUS.items() if counts[k]) or "未核"


def _labels(cases):
    labeled = [c for c in cases if c.get("expected") is not None]
    if not labeled:
        return "本批未标注预期结果。"
    hits = sum(c.get("match") is True for c in labeled)
    pending = sum(c.get("match") is None for c in labeled)
    parts = [f"**标签命中 {hits}/{len(labeled)}**"]
    for title, negative in (("正例", False), ("负例", True)):
        group = [c for c in labeled if bool(c["expected"]) == negative]
        if group:
            parts.append(f"{title}命中 {sum(c.get('match') is True for c in group)}/{len(group)}")
    return "，".join(parts + [f"未判定 {pending}", f"未标注 {len(cases) - len(labeled)}"]) + "。负例命中不计入业务通过。"


def _comparison(case):
    expected = case.get("expected")
    if expected is None:
        return "未标注", ""
    match = case.get("match")
    verdict = {True: "命中", False: "**未命中**", None: "未判定"}[match]
    parts = ["标注预期为" + ("差错 " + "、".join(map(_text, expected)) if expected else "通过")]
    if match is False:
        actual = {row[1] for row in case["checks"] if row[2] == "FAIL"}
        for label, rules in (("漏检", set(expected) - actual), ("额外差错", actual - set(expected))):
            if rules:
                parts.append(label + " " + "、".join(map(_text, sorted(rules))))
    return verdict, "，".join(parts) + "。"


def render_report(result: dict) -> str:
    """按案例展示外部提供的业务结论、标签命中及检查证据。"""
    links = {}

    def link(raw, label=None):
        path = Path(raw)
        if not path.is_absolute():
            path = PureWindowsPath(raw)
        if not path.is_absolute() or str(raw).startswith(("//", "\\\\")):
            return _text(raw)
        uri = path.as_uri()
        ref = links.setdefault(uri, len(links) + 1)
        return f"[{_text(label or path.name)}][file-{ref}]"

    cases = result["cases"]
    stages = ["assembly"] if result["scope"] == "assembly" else list(STAGES)
    scope = "数据组装" if len(stages) == 1 else "数据组装与绘图"
    head = ["# OTDR 批量验证报告", "",
            f"**{scope}共 {_text(result['total'])} 例**。业务结果按案例统计，"
            + _counts(c["status"] for c in cases) + "。", "", _labels(cases), ""]
    if result.get("knowledge"):
        head.extend(["核对依据　" + " · ".join(link(p) for p in result["knowledge"]), ""])
    if result.get("rules"):
        head.extend(["按清单核对规则编号覆盖，缺项保留在待办中。", ""])
    else:
        head.extend(["未提供规则编号清单。通过仅表示已提交的检查项通过，未核实规则覆盖。", ""])
    if result.get("labels"):
        head.extend([f"存在漏检的案例 {result['missedCases']} 个，存在预期外差错的案例 "
                     f"{result['unexpectedCases']} 个。同一案例可能同时计入两类。", ""])
    if result.get("warnings"):
        head.extend(["## 批次提示", ""])
        head.extend(["- " + _text(w) for w in dict.fromkeys(result["warnings"])] + [""])
    columns = ["案例", "名称", "业务结论"] + [STAGES[k] + "检查项" for k in stages] + ["标签", "需关注"]
    head.extend(['<a id="summary"></a>', "", "## 案例总表", "",
                 "| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)])
    detail = []
    order = list(STATUS)
    ranked = sorted(cases, key=lambda c: (order.index(c["status"]), c.get("match") is not False))
    for i, case in enumerate(ranked, 1):
        status, files, checks = case["status"], case["files"], case["checks"]
        cid, name = _text(case["id"]), _text(case["name"])
        label, comparison = _comparison(case)
        verdict = STATUS[status] if status == "PASS" else "**" + STATUS[status] + "**"
        counts = [_counts(r[2] for r in checks if r[0] == stage) for stage in stages]
        issues = list(dict.fromkeys(case.get("issues", [])))
        focus = list(dict.fromkeys(r[1] for r in checks if r[2] in ("FAIL", "UNKNOWN")))
        note = "、".join(map(_text, focus[:3])) + (" 等" if len(focus) > 3 else "")
        if not note and issues:
            note = _text(issues[0][:48]) + ("…" if len(issues[0]) > 48 else "")
        row = [f"[{cid}](#case-{i})", name, verdict, *counts, label, note or "—"]
        head.append("| " + " | ".join(row) + " |")

        detail.extend([f'<a id="case-{i}"></a>', "", f"### {cid}　{name}　·　{verdict}", ""])
        attachments = [link(files[k], title) for k, title in FILES.items() if files.get(k)]
        if case.get("index") is not None:
            attachments.insert(0, f"cases[{_text(case['index'])}]")
        if attachments:
            detail.extend([" · ".join(attachments), ""])
        if comparison:
            detail.extend([comparison, ""])
        if issues:
            detail.extend(["- " + _text(issue) for issue in issues] + [""])
        if checks:
            detail.extend(["| 阶段 | 规则 | 结论 | 预期 | 实际 | 证据位置 |",
                           "| --- | --- | --- | --- | --- | --- |"])
            for stage, rule, state, expected, actual, evidence in sorted(checks, key=lambda r: order.index(r[2])):
                cells = [STAGES[stage], rule, STATUS[state], expected, actual, evidence]
                detail.append("| " + " | ".join(map(_text, cells)) + " |")
            detail.append("")
        detail.extend(["[返回总表](#summary)", ""])
    if detail:
        head.extend(["", "## 案例明细", ""])
    if "svg" in stages:
        detail.extend(["绘图仅核对静态配置，未验证实际点击和 Canvas 显示。", ""])
    refs = [f"[file-{ref}]: {uri}" for uri, ref in links.items()]
    return "\n".join(head + detail + refs).rstrip() + "\n"
