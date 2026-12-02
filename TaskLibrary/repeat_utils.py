"""任务库重复规则的共用逻辑。

CSV 共 7 列：
    TaskName, AllocatedTime, RepeatType, Frequency,
    LastCompletionTime, NextDueTime, JoinTimeline

RepeatType 五种取值：按天 / 按周 / 按月 / 按年 / 不重复

Frequency 输入格式（都不写括号，多个值用英文逗号隔开）：
    按天     2             隔 2 天执行一次
    按周     1,2,3         每周一、周二、周三（1=周一 … 7=周日）
    按月     1,2,21        每月 1 号、2 号、21 号
    按年     02-13,12-25   每年 2 月 13 日、12 月 25 日（MM-DD）
    不重复   2027-01-24    一次性任务的截止日期（YYYY-MM-DD）

LastCompletionTime：上次执行日期（YYYY-MM-DD），用户填写。
NextDueTime：下次执行日期（YYYY-MM-DD），系统按规则算出，用户不得输入。
JoinTimeline：加入 / 不加入。

任务状态不落盘，由 NextDueTime 与当天日期现算：
    正数 = X天后，0 = 今日推荐任务，负数 = 逾期X天。
"""

import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

DEFAULT_DAY_BOUNDARY = "00:00"

HEADERS = [
    "TaskName", "AllocatedTime", "RepeatType", "Frequency",
    "LastCompletionTime", "NextDueTime", "JoinTimeline",
]
REPEAT_TYPES = ("按天", "按周", "按月", "按年", "不重复")
JOIN_YES, JOIN_NO = "加入", "不加入"

I_NAME, I_TIME, I_TYPE, I_FREQ, I_LAST, I_DUE, I_JOIN = range(7)

_TYPE_ALIASES = {
    "按天": "按天", "天": "按天", "day": "按天", "d": "按天", "每日": "按天", "daily": "按天",
    "按周": "按周", "星期": "按周", "周": "按周", "week": "按周", "w": "按周",
    "按月": "按月", "月": "按月", "month": "按月", "m": "按月",
    "按年": "按年", "年": "按年", "year": "按年", "y": "按年",
    "不重复": "不重复", "none": "不重复", "无": "不重复",
    "-": "不重复", "once": "不重复", "single": "不重复",
}
_DAY_RE = re.compile(r"^\s*(\d+)\s*$")
_YMD_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MD_RE = re.compile(r"^(\d{2})-(\d{2})$")
_SPLIT_RE = re.compile(r"[,，]")


_BOUNDARY_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def is_valid_day_boundary(text):
    """判断输入是否为合法的 HH:MM 日界线。"""
    return bool(_BOUNDARY_RE.fullmatch(str(text).strip()))


def normalize_day_boundary(text):
    """校验 HH:MM 日界线；非法时回退到 00:00。"""
    s = str(text).strip()
    if _BOUNDARY_RE.fullmatch(s):
        return s
    return DEFAULT_DAY_BOUNDARY


def _default_config_path():
    """配置路径：打包后为 PyInstaller 解压目录，源码下为项目根目录。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "timer_config.json"


def read_day_boundary(config_path=None):
    """从 timer_config.json 读取 day_boundary，缺失或损坏时返回 00:00。"""
    path = config_path or _default_config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        value = data.get("day_boundary", DEFAULT_DAY_BOUNDARY)
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT_DAY_BOUNDARY
    return normalize_day_boundary(value)


def logical_today(config_path=None, now=None, boundary=None):
    """按日界线返回逻辑日期字符串 YYYY-MM-DD。

    日界线 HH:MM 表示「下一天的这一刻才算今天结束」：
    - 00:00：与自然日一致（默认）
    - 04:00：当天 04:00 至次日 04:00 算同一天，次日 04:00 前完成的任务计入前一天
    """
    b = normalize_day_boundary(boundary) if boundary is not None else read_day_boundary(config_path)
    hour, minute = (int(x) for x in b.split(":"))
    now = now or datetime.now()
    cutoff = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now >= cutoff:
        return now.date().isoformat()
    return (now.date() - timedelta(days=1)).isoformat()


def _default_data_path(name):
    """数据文件路径：打包后为 PyInstaller 解压目录，源码下为项目根目录。"""
    return _default_config_path().parent / name


def read_done_minutes(path=None):
    """读取已完成耗时，返回 {逻辑日期: 分钟}。

    兼容旧格式 {"date": "yyyy-mm-dd", "minutes": n}，
    新格式为 {"yyyy-mm-dd": minutes, ...}，避免日界线回退时覆盖历史数据。
    """
    p = path or _default_data_path("done_minutes.txt")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    if "date" in data and "minutes" in data:
        raw = str(data["date"])
        try:
            date.fromisoformat(raw)
        except ValueError:
            return {}
        try:
            return {raw: float(data["minutes"])}
        except (ValueError, TypeError):
            return {}
    out = {}
    for key, value in data.items():
        try:
            d = date.fromisoformat(str(key)).isoformat()
        except ValueError:
            continue
        try:
            out[d] = float(value)
        except (ValueError, TypeError):
            continue
    return out


def normalize_type(text):
    """把各种写法归一为五种取值之一；空值/未知值按“按天”处理。"""
    key = str(text).strip().lower()
    return _TYPE_ALIASES.get(key, "按天") if key else "按天"


def normalize_join(text):
    return JOIN_YES if str(text).strip() in (JOIN_YES, "是", "yes", "1", "true") else JOIN_NO


def _int_list(text, low, high):
    parts = [p.strip() for p in _SPLIT_RE.split(str(text).strip()) if p.strip()]
    if not parts:
        raise ValueError("不能为空")
    nums = []
    for p in parts:
        if not p.isdigit():
            raise ValueError(f"无效数字：{p}")
        n = int(p)
        if not low <= n <= high:
            raise ValueError(f"超出范围 {low}-{high}：{p}")
        nums.append(n)
    return sorted(set(nums))


def parse_ymd(text):
    """解析 YYYY-MM-DD，返回 date；不合法抛 ValueError。"""
    s = str(text).strip()
    m = _YMD_RE.fullmatch(s)
    if not m:
        raise ValueError("请填写日期 YYYY-MM-DD，如 2027-01-24")
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError(f"无效日期：{s}")


def _md_list(text):
    parts = [p.strip() for p in _SPLIT_RE.split(str(text).strip()) if p.strip()]
    if not parts:
        raise ValueError("不能为空")
    pairs = set()
    for p in parts:
        m = _MD_RE.fullmatch(p)
        if not m:
            raise ValueError("应为 MM-DD（如 02-13）：" + p)
        month, day = int(m.group(1)), int(m.group(2))
        try:
            date(2000, month, day)
        except ValueError:
            raise ValueError("无效日期：" + p)
        pairs.add((month, day))
    return sorted(pairs)


def validate_frequency(repeat_type, text):
    """校验并规范化 Frequency；不合法时抛 ValueError。"""
    rtype = normalize_type(repeat_type)
    s = str(text).strip()
    if rtype == "不重复":
        return parse_ymd(s).isoformat()
    if rtype == "按天":
        m = _DAY_RE.fullmatch(s)
        if not m or not 1 <= int(m.group(1)) <= 36500:
            raise ValueError("按天：请输入 1-36500 之间的间隔天数，如 2")
        return str(int(m.group(1)))
    if rtype == "按周":
        return ",".join(str(n) for n in _int_list(s, 1, 7))
    if rtype == "按月":
        return ",".join(str(n) for n in _int_list(s, 1, 31))
    return ",".join(f"{m:02d}-{d:02d}" for m, d in _md_list(s))


def _days_delta(freq):
    m = _DAY_RE.fullmatch(str(freq).strip())
    return int(m.group(1)) if m else None


def _matcher(repeat_type, freq):
    rtype = normalize_type(repeat_type)
    if rtype == "按周":
        wanted = set(_int_list(freq, 1, 7))
        return lambda d: d.isoweekday() in wanted
    if rtype == "按月":
        wanted = set(_int_list(freq, 1, 31))
        return lambda d: d.day in wanted
    wanted = set(_md_list(freq))
    return lambda d: (d.month, d.day) in wanted


def next_due_date(repeat_type, freq, last_str):
    """按上次执行日算下一次到期日；数据无效时返回 None。"""
    try:
        last = date.fromisoformat(str(last_str).strip())
    except (ValueError, TypeError):
        return None
    rtype = normalize_type(repeat_type)
    try:
        if rtype == "不重复":
            return parse_ymd(freq)
        if rtype == "按天":
            delta = _days_delta(freq)
            if not delta or delta < 1:
                return None
            return last + timedelta(days=delta)
        match = _matcher(rtype, freq)
        for i in range(1, 366 * 8 + 1):
            d = last + timedelta(days=i)
            if match(d):
                return d
    except (ValueError, TypeError, OverflowError):
        return None
    return None


def compute_next_due(repeat_type, freq, last_str):
    """返回 NextDueTime（YYYY-MM-DD 绝对日期）；无法计算返回空串。"""
    due = next_due_date(repeat_type, freq, last_str)
    return due.isoformat() if due else ""


def recalc_rows(rows):
    """重算整张任务库的 NextDueTime 列。"""
    out = [list(HEADERS)] if rows else []
    for row in rows[1:]:
        row = list(row)
        row[I_DUE] = compute_next_due(row[I_TYPE], row[I_FREQ], row[I_LAST])
        out.append(row)
    return out


def _logical_date():
    """把逻辑日字符串转成 date 对象，供需要日期运算的函数共用。"""
    return date.fromisoformat(logical_today())


def status_text(due_str, today=None):
    """按 NextDueTime 与当天日期现算任务状态文字。"""
    today = today or _logical_date()
    try:
        due = date.fromisoformat(str(due_str).strip())
    except (ValueError, TypeError):
        return ""
    days = (due - today).days
    if days > 0:
        return f"{days}天后"
    if days == 0:
        return "今日推荐任务"
    return f"逾期{-days}天"


def status_days(due_str, today=None):
    """返回 NextDueTime 距今天的天数；无效返回 inf。"""
    today = today or _logical_date()
    try:
        return (date.fromisoformat(str(due_str).strip()) - today).days
    except (ValueError, TypeError):
        return float("inf")


def upgrade_rows(rows, today=None):
    """兼容旧版 5/6 列任务库，迁移为新 7 列结构。

    旧 5 列：TaskName,AllocatedTime,Frequency,LastCompletionTime,NextDueTime(相对天数)
    旧 6 列：TaskName,RepeatType,AllocatedTime,Frequency,LastCompletionTime,NextDueTime(相对天数)
    """
    today = today or _logical_date()
    out = [list(HEADERS)]
    for row in rows[1:] if rows else []:
        row = list(row)
        if not row or not any(str(c).strip() for c in row):
            continue
        if len(row) == 5:
            row = [row[0], row[1], "按天", row[2], row[3], row[4], JOIN_NO]
        elif len(row) == 6:
            row = [row[0], row[2], row[1], row[3], row[4], row[5], JOIN_NO]
        row = (row + [""] * len(HEADERS))[:len(HEADERS)]
        row[I_TYPE] = normalize_type(row[I_TYPE])
        row[I_JOIN] = normalize_join(row[I_JOIN])
        freq = row[I_FREQ].strip()
        if row[I_TYPE] == "按年":
            parts = [p for p in _SPLIT_RE.split(freq) if p.strip()]
            new = []
            for p in parts:
                if re.fullmatch(r"\d{4}", p):
                    new.append(p[:2] + "-" + p[2:])
                else:
                    new.append(p)
            row[I_FREQ] = ",".join(new)
        elif row[I_TYPE] == "不重复" and re.fullmatch(r"\d{8}", freq):
            row[I_FREQ] = f"{freq[:4]}-{freq[4:6]}-{freq[6:]}"
        due = row[I_DUE].strip()
        if re.fullmatch(r"-?\d+", due):
            try:
                row[I_DUE] = (today + timedelta(days=int(due))).isoformat()
            except (OverflowError, ValueError):
                row[I_DUE] = ""
        elif not _YMD_RE.fullmatch(due):
            row[I_DUE] = ""
        out.append(row)
    return out


def generate_timeline(rows, today=None, days=365):
    """生成从今天起一年内的时间轴，返回 [(任务名, date), ...] 按日期升序。"""
    today = today or _logical_date()
    end = today + timedelta(days=days)
    result = []
    for row in rows[1:] if rows else []:
        if row[I_JOIN].strip() != JOIN_YES:
            continue
        name = row[I_NAME].strip()
        if not name:
            continue
        rtype = normalize_type(row[I_TYPE])
        freq = row[I_FREQ].strip()
        last = row[I_LAST].strip()
        try:
            if rtype == "不重复":
                d = parse_ymd(freq)
                if today <= d <= end:
                    result.append((name, d))
                continue
            d = next_due_date(rtype, freq, last)
            # 上次执行时间距今很远时，直接跳到今天附近再推进，
            # 避免 2000 次 guard 在到达今天之前就耗尽。
            if d is not None and d < today:
                if rtype == "按天":
                    # 按天间隔必须保持 last 的相位，不能用昨天重算（会整体偏移）。
                    delta = _days_delta(freq)
                    if not delta or delta < 1:
                        continue
                    last_date = date.fromisoformat(last)
                    elapsed = (today - last_date).days
                    d = last_date + timedelta(days=((elapsed + delta - 1) // delta) * delta)
                else:
                    d = next_due_date(rtype, freq, (today - timedelta(days=1)).isoformat())
        except (ValueError, TypeError, OverflowError):
            continue
        guard = 0
        while d and d <= end and guard < 2000:
            guard += 1
            result.append((name, d))
            d = next_due_date(rtype, freq, d.isoformat())
    result.sort(key=lambda x: x[1])
    return result
