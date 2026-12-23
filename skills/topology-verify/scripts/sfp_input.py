"""Parse DSP SFP once and expose only port facts, with wavelengths in nm."""
import json
from pathlib import Path
import re
import subprocess
import sys

from parse_opt_path_mml import COUNT
from parse_sfp_mml import COLUMNS, EMPTY_WAVES, is_header, parse_dsp_sfp, read_text


SCRIPTS = Path(__file__).resolve().parent
LOCAL_PARSER = SCRIPTS / "parse_sfp_mml_local.py"
if not (SCRIPTS / "svg_tool.py").is_file() and SCRIPTS.parent.parent.name == "skills":
    repo = SCRIPTS.parents[2]
    if (repo / "install_skill.py").is_file() and (repo / "svg_tool.py").is_file():
        LOCAL_PARSER = repo / "local" / "parse_sfp_mml.py"
PORT_FIELDS = (("cn", "cabinet", "cabinetNo", "柜号"),
               ("srn", "subrack", "subrackNo", "框号"),
               ("sn", "slot", "slotNo", "槽号"),
               ("pn", "port", "portNo", "portNumber", "端口号"))
PORT = ("cn-sn-rn-port", "portKey", "portId", "bbpInfo", "port", "端口", "端口号")
WAVE = ("wavelength", "wavelengthNm", "wave", "波长", "波长(nm)", "光模块波长")
SUPPORT = ("supportOtdr", "isSupportOtdr", "otdrSupported", "supportsOtdr", "otdrSupport",
           "otdr", "支持OTDR", "是否支持OTDR", "是否支持OTDR探测", "是否支持OTDR光路质量探测")


def _key(value):
    return re.sub(r"[\s_-]", "", str(value).lower())


WAVE_KEYS = {_key(name) for name in WAVE}


def get(row, names):
    return next((row[_key(name)] for name in names if _key(name) in row), None)


def port_id(value):
    parts = re.split(r"\s*[-/]\s*", str(value).strip())
    if len(parts) == 4 and all(re.fullmatch(r"[0-9]{1,8}", p) for p in parts):
        return "-".join(str(int(p)) for p in parts)


def wavelength(value):
    match = re.fullmatch(r"([0-9]{1,6})(?:\.([0-9]+))?\s*(?:nm|纳米)?", str(value).strip(), re.I)
    if match:
        fraction = (match[2] or "").rstrip("0")
        if int(match[1]) or fraction:
            return str(int(match[1])) + ("." + fraction if fraction else "")


def capability(value):
    flag = str(value).strip().lower()
    if flag in ("true", "yes", "1", "supported", "support", "支持", "是"):
        return True
    if flag in ("false", "no", "0", "unsupported", "not supported", "不支持", "否"):
        return False


def row_port(row):
    combined = "-".join(str(get(row, names)) for names in PORT_FIELDS)
    keys = {port_id(get(row, (field,))) for field in PORT} | {port_id(combined)}
    keys.discard(None)
    if len(keys) > 1:
        raise ValueError("同一条 SFP 数据含有冲突的端口号")
    return next(iter(keys), None)


def normalize(data):
    if isinstance(data, dict):
        if str(data.get("retCode", 0)).strip() != "0":
            raise ValueError("DSP SFP 查询未成功，无法确定应画端口")
        if not data.keys() - {"retCode"}:
            raise ValueError("SFP 输出缺少端口列表")
        data = data.get("ports", data.get("data", data))
    if isinstance(data, dict):
        keys = {_key(k): True for k in data}
        if get(keys, PORT) or all(get(keys, names) for names in PORT_FIELDS):
            data = [data]
        else:
            rows = []
            for key, row in data.items():
                if key == "retCode":
                    continue
                if not port_id(key) or not isinstance(row, dict):
                    raise ValueError("SFP 映射的键应为完整端口号，值应为端口属性")
                inner = row_port({_key(k): v for k, v in row.items()})
                if inner and inner != port_id(key):
                    raise ValueError("SFP 映射键与记录中的端口号不一致")
                rows.append(dict(row, portKey=key))
            data = rows
    if not isinstance(data, list):
        raise ValueError("SFP 输出需要端口数组或按端口编号索引的对象")
    result = []
    for i, item in enumerate(data, 1):
        row = {_key(k): v for k, v in item.items()} if isinstance(item, dict) else {}
        key = row_port(row)
        if not key:
            raise ValueError(f"SFP 第 {i} 条缺少完整的柜号、框号、槽号、端口号")
        # Inspect aliases before key folding. A null alias must not hide an actual
        # measurement, nor should JSON key order decide which MUX a pair selects.
        waves = {wavelength(v) for k, v in item.items() if _key(k) in WAVE_KEYS
                 and v is not None and str(v).strip().upper() not in EMPTY_WAVES}
        record = dict(port=key, wavelength=None, supportOtdr=capability(get(row, SUPPORT)))
        if row.get("invalidwavelength") is True or None in waves:
            record["invalidWavelength"] = True
        elif len(waves) > 1:
            record["waveConflict"] = True
        elif waves:
            record["wavelength"] = waves.pop()
        result.append(record)
    return result


def _parse_reply(text):
    """Only a dynamic information table stores wavelength in hundredths of a nm."""
    codes = re.findall(r"\bRETCODE\s*=\s*([+-]?\d+)", text, re.I)
    if len(codes) > 1 or (codes and int(codes[0]) != 0):
        raise ValueError("请提供单条查询成功的 DSP SFP 回显")
    for line in text.splitlines():
        if is_header(line) and any(label in line.lower() for label in COLUMNS["function"]):
            return parse_dsp_sfp(text, strict=True)
    return _table(text)


def _table(text):
    """Accept an explicit port, wavelength (nm), OTDR capability table."""
    headers, rows = None, []
    for line in text.splitlines():
        line = line.strip().strip("|").strip()
        if not line or re.fullmatch(r"[-=+|\s]+", line):
            continue
        count = COUNT.search(line)
        if count and headers:
            if int(count[1]) != len(rows):
                raise ValueError("SFP 表格与声明的结果个数不符，请检查回显或使用本机解析脚本")
            return rows
        cells = re.split(r"\s*\|\s*|\s{2,}|\t", line)
        if headers is None:
            keys = {_key(c): True for c in cells}
            has_port = get(keys, PORT) or all(get(keys, n) for n in PORT_FIELDS)
            if has_port and get(keys, WAVE) and get(keys, SUPPORT):
                headers = cells
        elif re.match(r"^\d", line):
            if len(cells) != len(headers):
                raise ValueError("SFP 表格列数不一致，请使用本机解析脚本")
            rows.append(dict(zip(headers, cells)))
    if not rows:
        raise ValueError("未识别到 DSP SFP 动态信息表或明确的端口、波长及 OTDR 能力列，请检查表头或提供解析后的 JSON")
    return rows


def read_sfp(path):
    if path.suffix.lower() == ".json":
        source = path.read_text(encoding="utf-8-sig")
    elif LOCAL_PARSER.is_file():
        # Never select code from the directory of untrusted input files.
        try:
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(LOCAL_PARSER), str(path.resolve())],
                                  cwd=LOCAL_PARSER.parent, capture_output=True, timeout=60, check=True)
            source = proc.stdout.decode("utf-8-sig")
        except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
            raise ValueError("本机 parse_sfp_mml.py 执行失败或输出不是 UTF-8") from exc
    else:
        return normalize(_parse_reply(read_text(path)))
    try:
        return normalize(json.loads(source))
    except json.JSONDecodeError as exc:
        raise ValueError("SFP 解析结果不是有效 JSON，请检查脚本的标准输出") from exc
