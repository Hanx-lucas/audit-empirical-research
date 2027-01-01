"""Shared evidence ledger, path policy, strict JSON and human-readable labels."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import math
from pathlib import PureWindowsPath
import re
import sys
from collections import Counter

VERSION = "1.2.0"
RULES = ("version", "data", "results", "sources", "writing")
STATE = {"pass": "计算或字段核对通过", "fail": "发现冲突", "review": "请人工复核",
         "unverified": "尚未核验", "not_implemented": "未实现", "error": "执行失败"}
FAMILIES = {"version": "稿本与图表", "data": "样本与口径", "results": "统计复算",
            "sources": "引文与证据", "writing": "写作诊断", "input": "输入"}
LIMITS = [
    "只覆盖清单指定且成功读取的文件、列、锚点、公式和假设。未列项目没有通过记录。",
    "哈希和时间只标识本次输入。来源真伪、权利、原页含义、识别假设、预测有效性与原创性均须另核。",
    "未执行项目程序，未联网。复算使用内置公式。语言提示仅供作者取舍，保留必要限定和披露。",
]
MAX_BYTES = 64 * 1024 * 1024
SHA = re.compile(r"[a-fA-F0-9]{64}")
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?")

class Invalid(ValueError):
    """Invalid input, never an audit finding."""

class Unavailable(Exception):
    """Evidence cannot be accessed with current resources."""

class Unsupported(Unavailable):
    """The requested calculation or reader is outside the implemented subset."""

class Undefined(ValueError):
    """A declared calculation is undefined for the supplied data."""

def require(cond, message):
    if not cond:
        raise Invalid(message)

def finite(v):
    return type(v) in (int, float) and abs(v) <= sys.float_info.max and math.isfinite(v)

def number(s):
    s = str(s).strip().replace("−", "-")
    if not NUMBER.fullmatch(s) or not math.isfinite(float(s)):
        raise Undefined("需要有限数值，不能把缺失、百分号、货币符号或分组符自动当数值")
    value = float(s)
    if value == 0 and re.search(r"[1-9]",s.lower().split('e')[0]):
        raise Undefined("数值过小，浮点下溢")
    return value

def display(value):
    if isinstance(value, float):
        return format(value, ".10g")
    return str(value)

def tol(digits):
    return 0.5 * 10 ** -digits

def close(a, b, digits):
    return abs(a - b) <= tol(digits) + 2 * max(math.ulp(float(a)), math.ulp(float(b)))

def canonical(s):
    return re.sub(r"\s+", "", str(s)).casefold()

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def strict_json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            require(key not in result, f"JSON 键重复 {key!r}")
            result[key] = value
        return result

    def checked_number(s):
        n = float(s)
        require(math.isfinite(n) and (n != 0 or not re.search(r'[1-9]',s.lower().split('e')[0])),
                "JSON 禁止 NaN、Infinity 和浮点溢出或下溢")
        return n

    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                     parse_constant=checked_number, parse_float=checked_number)
    json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return obj

def relative(s):
    require(isinstance(s, str) and s and not PureWindowsPath(s).drive and
            not s.startswith("/") and "\\" not in s and ":" not in s and
            not re.search(r'[\x00-\x1f<>|"?*]', s) and
            all(p not in ("", ".", "..") and p == p.strip() and not p.endswith(".")
                and not re.fullmatch("(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\\..*)?", p)
                for p in s.split("/")), f"只接受项目内的相对文件路径，使用 / 分隔 {s!r}")
    return s

def resolve_inside(root, path):
    item = root
    for part in relative(path).split("/"):
        item = item / part
        require(not item.is_symlink() and not getattr(item, "is_junction", lambda: False)(),
                f"禁止链接或目录联接 {path}")
    require(item.resolve().is_relative_to(root), f"文件越出项目目录 {path}")
    return item

def stat_read(path, max_bytes=MAX_BYTES):
    if not path.is_file():
        raise Unavailable("找不到常规文件")
    start = path.stat()
    if start.st_size > max_bytes:
        raise Unsupported(f"文件超过本地上限 {max_bytes} 字节")
    with path.open("rb") as f:
        raw = f.read(max_bytes + 1)
    finish = path.stat()
    if (start.st_mtime_ns != finish.st_mtime_ns or start.st_ino != finish.st_ino
            or len(raw) != start.st_size):
        raise Unavailable("读取时文件发生变化，请冻结输入后重试")
    return raw, dt.datetime.fromtimestamp(start.st_mtime, dt.timezone.utc).isoformat()

def unavailable_status(error):
    if isinstance(error, Unsupported):
        return "not_implemented"
    if isinstance(error, (Unavailable, ImportError, FileNotFoundError)):
        return "unverified"
    return "error"

def details(error):
    if isinstance(error, (Invalid, Unavailable, Undefined)):
        return str(error)
    if isinstance(error, ImportError):
        return "缺少或无法加载可选依赖 " + (error.name or "unknown")
    if isinstance(error, json.JSONDecodeError):
        return f"JSON L{error.lineno}C{error.colno} {error.msg}"
    if isinstance(error, UnicodeError):
        return "字符编码错误，请导出 UTF-8"
    return f"{type(error).__name__}，请核对文件完整性、权限和格式"

class Ledger:
    def __init__(self, root, name, project, rules, threshold="P1", mode="audit"):
        self.root, self.name, self.cfg = root, name, project
        self.rules, self.threshold, self.mode = rules, threshold, mode
        self.files, self.entries = {}, []
        self.checked_hashes = set()
        self.docs, self.tables, self.samples = {}, {}, {}
        self.values, self.output, self.receipts = {}, {}, {}
        self.numbers, self.captions = [], []
        self.notes = list(LIMITS)
        self.readers = {}
        self.arguments = ["python", "-I", "-B", "scripts/audit.py", mode, "PROJECT/" + name]
        if mode == "audit":
            self.arguments.extend(["--rules", ",".join(rules), "--fail-on", threshold])
        self.arguments.append("--json")

    def read(self, path, sha=None, limit=MAX_BYTES):
        raw, modified = stat_read(resolve_inside(self.root, path), limit)
        h = digest(raw)
        if path in self.files and self.files[path]["sha256"] != h:
            raise Unavailable("同次审计中输入已改变，需冻结后重跑")
        self.files.setdefault(path,{}).update(path=path,bytes=len(raw),sha256=h,mtime_utc=modified)
        if sha is not None and "version" in self.rules and (path,sha) not in self.checked_hashes:
            self.checked_hashes.add((path,sha))
            self.test(sha.lower() == h, "version", "V.HASH", "P0", path, "文件指纹与基线",
                      f"基线 {sha.lower()}，本次 {h}", "可能混入其他批次的文件。",
                      "追溯签发记录并重导出对应版本，确认后再更新基线。", "文件与独立冻结的 SHA-256 一致。")
        return raw

    def add(self, area, code, state, priority, location, title, evidence,
            impact="", fix="", accept="", **facts):
        if state != "pass" and not (impact and fix and accept):
            raise RuntimeError("incomplete finding " + code)
        self.entries.append(dict(id=f"Q{len(self.entries)+1:04d}", area=area, code=code,
                                 state=state, priority=priority if state != "pass" else None,
                                 location=location, title=title, evidence=evidence, impact=impact,
                                 recommendation=fix, acceptance=accept, facts=facts,
                                 command_argv=self.arguments))

    def test(self, ok, area, code, priority, location, title, evidence, impact, fix, accept,
             *, uncertain=False, **facts):
        state = "pass" if ok else ("review" if uncertain else "fail")
        self.add(area, code, state, priority, location, title, evidence, impact, fix, accept, **facts)

    def gap(self, area, code, location, error, title="材料或复算条件不足", priority="P1"):
        self.add(area, code, unavailable_status(error), priority, location, title, details(error),
                 "相应核对无法完成，不能据此判定相符或不符。",
                 "按提示补齐文件、定位、声明或可信格式导出件，保留原文件的来源记录。",
                 "在同一版本重跑，该项有可追溯的核对结果。")

    def finish(self):
        counts = Counter(e["state"] for e in self.entries)
        importance = Counter(e["priority"] for e in self.entries if e["priority"])
        pending = bool(counts["unverified"] + counts["not_implemented"])
        conflict = any(e["priority"] and e["priority"] <= self.threshold
                       and e["state"] in ("fail", "review") for e in self.entries)
        code = 2 if counts["error"] or (self.mode == "validate" and pending) else (
            1 if conflict else 3 if pending else 0)
        return dict(schema=1, engine=VERSION, project=self.cfg["title"], command=self.mode,
                    timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(), python=sys.version.split()[0],
                    rules=list(self.rules), skipped_rules=[r for r in RULES if r not in self.rules],
                    fail_on=self.threshold, exit_code=code, incomplete=pending or bool(counts["error"]),
                    counts={k:counts[k] for k in STATE}, priorities={p:importance[p] for p in ("P0","P1","P2")},
                    files=list(self.files.values()), readers=self.readers, command_argv=self.arguments,
                    entries=self.entries, metrics=self.values, estimates=self.output,
                    captions=self.captions, bindings=self.numbers, limits=self.notes)
