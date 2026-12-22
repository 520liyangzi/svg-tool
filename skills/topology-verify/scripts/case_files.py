"""只识别本层的两份业务输入，SVG 仅列路径。"""
import json
from pathlib import Path
import re


COMMANDS = {"sfp": "DSP SFP", "optical": "DSP OPTPATHQUALITYDET"}
DOCUMENT = re.compile(r"知识库|规则|说明|文档|示例|规范|readme|knowledge|rules?|example|"
                      r"(?:^|[^a-z])(?:kb|docs?|guide|manual)(?:$|[^a-z])", re.I)


def _identify(path):
    """优先看命令、表头和 JSON 结构。只有返回码的回显留作候选。"""
    if path.suffix.lower() == ".json":
        try:
            with path.open(encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (ValueError, RecursionError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        sfp = isinstance(data.get("ports"), (list, dict)) or bool(
            {"wavelength", "supportOtdr", "isSupportOtdr"} & data.keys())
        optical = bool({"downlinkNodes", "uplinkNodes", "downlinkDiagnosis",
                        "uplinkDiagnosis"} & data.keys())
        reply = "retCode" in data
    else:
        with path.open("rb") as stream:
            header = stream.read(65536).decode("utf-8-sig", errors="replace").upper()
        commands = set(re.findall(r"\bDSP[ \t]+([A-Z0-9_]+)\b", header))
        if commands:
            sfp, optical = "SFP" in commands, "OPTPATHQUALITYDET" in commands
            if not (sfp or optical):
                return None
        else:
            compact = "".join(header.split())
            sfp = any(word in compact for word in ("光模块信息", "发射光功率", "接收光功率",
                                                   "光模块波长", "支持OTDR", "SFPINFORMATION"))
            optical = "光路质量探测" in compact or "OPTICALPATHQUALITYDETECTION" in compact
        reply = bool(re.search(r"\bRETCODE\s*=\s*[+-]?\d+", header))

    if not (sfp or optical):
        name = re.sub(r"[._\s-]", "", path.stem.lower())
        sfp = "sfp" in name
        optical = "optpath" in name or name in ("mml", "optical")
    if sfp and optical:
        raise ValueError("同一文件匹配两类命令，请分别提供两份输入")
    if sfp or optical:
        return "sfp" if sfp else "optical"
    return "reply" if reply else None


def discover(folder):
    """返回绝对路径。无 SVG 时保留空列表，供调用方报告缺图。"""
    found, replies, images = {}, [], []
    try:
        paths = Path(folder).expanduser().resolve().iterdir()
        for path in sorted(paths, key=lambda p: (p.name.casefold(), p.name)):
            if path.name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            ext = path.suffix.lower()
            if ext == ".svg":
                images.append(path)
            elif ext in (".txt", ".mml", ".log", ".json") and not DOCUMENT.search(path.stem):
                role = _identify(path)
                if role == "reply":
                    replies.append(path)
                elif role in found:
                    raise ValueError(f"找到多份 {COMMANDS[role]} 输入，请仅保留一份")
                elif role:
                    found[role] = path
    except (OSError, RuntimeError):
        raise ValueError("无法读取验图目录或输入文件") from None

    missing = [key for key in COMMANDS if key not in found]
    if len(missing) == 1 and len(replies) == 1:
        found[missing[0]] = replies[0]
    elif missing:
        labels = "、".join(COMMANDS[key] for key in missing)
        raise ValueError(f"缺少或无法唯一识别 {labels} 输入")
    return dict(sfp=found["sfp"], optical=found["optical"], images=images)
