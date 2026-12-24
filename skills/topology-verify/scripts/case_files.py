"""用户指定的文件优先。仅为未指定的回显识别输入。"""
import json
from pathlib import Path
import re


COMMANDS = {"sfp": "DSP SFP", "optical": "DSP OPTPATHQUALITYDET"}
BASELINE_NAMES = {"baseline.json", "基线.json", "otdr_baseline.json"}
DOCUMENT = re.compile(r"知识库|规则|说明|文档|示例|规范|readme|knowledge|rules?|example|"
                      r"(?:^|[^a-z])(?:kb|docs?|guide|manual)(?:$|[^a-z])", re.I)


# Match a command line, including common MML echo wrappers, not names in advice.
COMMAND_LINE = re.compile(
    r"^\s*(?:%%\s*)?(?:/\*.*?\*/\s*)?DSP[ \t]+([A-Z0-9_]+)(?=\s*(?:[;；:：]|%%|$))")
OPTICAL_TITLE = re.compile(
    r"(?:本次|上次)(?:上行|下行)光路质量探测(?:详细信息|诊断结果分析)|"
    r"(?:CURRENT|PREVIOUS)(?:DOWNLINK|UPLINK)OPTICALPATHQUALITYDETECTION"
    r"(?:DETAILS|DIAGNOSISRESULTANALYSIS)")


def _identify(path):
    """优先看命令、表头和 JSON 结构。只有返回码的回显留作候选。"""
    if path.suffix.lower() == ".json":
        try:
            with path.open(encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (ValueError, RecursionError):
            data = {}
        if isinstance(data, list) and data and isinstance(data[0], dict) and "cn-sn-rn-port" in data[0]:
            return "sfp"
        if not isinstance(data, dict):
            data = {}
        if "LineInfo" in data or "cases" in data:
            return None
        optical = bool({"downlinkNodes", "uplinkNodes", "downlinkDiagnosis",
                        "uplinkDiagnosis"} & data.keys())
        sfp = isinstance(data.get("ports"), (list, dict)) or (
            not optical and bool({"cn-sn-rn-port", "waveLength", "wavelength", "supportOtdr",
                                  "isSupportOtdr"} & data.keys()))
        evidence = "JSON 同时包含端口列表和光路结果字段"
        reply = "retCode" in data
    else:
        with path.open("rb") as stream:
            sample = stream.read(65536)
        header = sample.decode("utf-8-sig", errors="replace")
        if "\ufffd" in header[:-1]:
            header = sample.decode("gbk", errors="replace")
        header = header.upper()
        lines = header.splitlines()
        commands = {}
        for number, line in enumerate(lines, 1):
            match = COMMAND_LINE.match(line)
            if match:
                commands.setdefault(match[1], number)
        if commands:
            sfp, optical = "SFP" in commands, "OPTPATHQUALITYDET" in commands
            if not (sfp or optical):
                return None
            evidence = "、".join(f"第 {commands[key]} 行 DSP {key}"
                                for key in ("SFP", "OPTPATHQUALITYDET") if key in commands)
        else:
            titles = ["".join(line.split()).strip("-=─━—－＝_:：") for line in lines]
            optical = any(OPTICAL_TITLE.fullmatch(line) for line in titles)
            sfp = any(line in ("光模块信息", "SFPINFORMATION", "查询光电模块动态信息",
                               "DISPLAYSFPMODULEDYNAMICINFORMATION")
                      or ("柜号" in line and "波长" in line and "功能是否支持" in line)
                      or ("CABINETNO." in line and "WAVELENGTH" in line and "FUNCTIONSUPPORT" in line)
                      for line in titles)
            if not (sfp or optical):
                sfp = any(any(word in line for word in ("光模块信息", "发射光功率", "接收光功率",
                          "光模块波长", "支持OTDR", "SFPINFORMATION")) for line in titles)
                optical = any(line in ("光路质量探测", "OPTICALPATHQUALITYDETECTION")
                              for line in titles)
            evidence = "同时匹配光模块和光路探测表头"
        reply = bool(re.search(r"\bRETCODE\s*=\s*[+-]?\d+", header))

    if not (sfp or optical):
        name = re.sub(r"[._\s-]", "", path.stem.lower())
        evidence = "文件名同时包含 sfp 和 optpath"
        sfp = "sfp" in name
        optical = "optpath" in name or name in ("mml", "optical")
    if sfp and optical:
        raise ValueError(f"{path.name} 同一文件匹配两类命令（{evidence}）。"
                         "请指定 --sfp 和 --optpath 对应的文件。")
    if sfp or optical:
        return "sfp" if sfp else "optical"
    return "reply" if reply else None


def discover(folder, *, sfp=None, optical=None, baseline=None, no_baseline=False, no_optpath=False):
    """Resolve explicit inputs relative to the SVG folder, never second-guess their roles."""
    found, replies, images, baselines = {}, [], [], []
    baseline_issue = None
    if no_optpath and optical is not None:
        raise ValueError("--optpath 和 --no-optpath 不能同时使用")
    try:
        directory = Path(folder).expanduser().resolve()
        if baseline is not None:
            if no_baseline:
                raise ValueError("--baseline 和 --no-baseline 不能同时使用")
            path = directory / Path(baseline).expanduser()
            if not path.is_file() or path.is_symlink() or path.suffix.lower() == ".svg":
                baseline_issue = f"指定的基线 JSON 不存在或不是有效输入文件（{path.name}）"
            else:
                baselines.append(path.resolve())
        for role, value in (("sfp", sfp), ("optical", optical)):
            if value is None:
                continue
            path = directory / Path(value).expanduser()
            if not path.is_file() or path.is_symlink():
                raise ValueError(f"指定的 {COMMANDS[role]} 文件不存在或不是普通文件（{path.name}）")
            found[role] = path.resolve()
        explicit = set(found)
        if len(explicit) == 2 and found["sfp"].samefile(found["optical"]):
            raise ValueError("DSP SFP 和 DSP OPTPATHQUALITYDET 指定了同一文件，请分别指定")
        if no_optpath:
            # An explicitly absent measurement must never pick up a previous run.
            explicit.add("optical")
        paths = directory.iterdir()
        for path in sorted(paths, key=lambda p: (p.name.casefold(), p.name)):
            if path.name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            ext = path.suffix.lower()
            if ext == ".svg":
                images.append(path)
            elif path in found.values() or path in baselines:
                continue
            elif path.name.casefold() in BASELINE_NAMES:
                if baseline is None and not no_baseline:
                    baselines.append(path)
            elif len(explicit) == 2:
                continue
            elif ext in (".txt", ".mml", ".log", ".json") and not DOCUMENT.search(path.stem):
                role = _identify(path)
                if role in explicit:
                    continue
                if role == "reply":
                    replies.append(path)
                elif role in found:
                    raise ValueError(f"找到多份 {COMMANDS[role]} 输入（{found[role].name}、{path.name}），"
                                     "请用 --sfp 和 --optpath 指定本次文件")
                elif role:
                    found[role] = path
    except (OSError, RuntimeError):
        raise ValueError("无法读取验图目录或输入文件") from None

    missing = [key for key in COMMANDS if key not in found and key not in explicit]
    if not no_optpath and len(missing) == 1 and len(replies) == 1:
        found[missing[0]] = replies[0]
    elif missing:
        labels = "、".join(COMMANDS[key] for key in missing)
        raise ValueError(f"缺少或无法唯一识别 {labels} 输入")
    if len(baselines) > 1:
        raise ValueError("找到多份基线，请用 --baseline 指定本次文件或 --no-baseline 按无基线验证")
    if baselines:
        if any(baselines[0].samefile(p) for p in found.values()):
            raise ValueError("基线与 DSP 回显不能指定同一文件")
        found["baseline"] = baselines[0]
    if baseline_issue:
        found["baseline_issue"] = baseline_issue
    if no_optpath:
        found["optical"] = None
    return dict(found, images=images)
