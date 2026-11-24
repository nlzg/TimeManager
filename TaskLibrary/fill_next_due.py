"""自动计算并填写 TaskList.csv 的最后一列 NextDueTime。

计算规则：
    下次到期日 = LastCompletionTime + Frequency
    NextDueTime = (下次到期日 - 今天) 的天数
    正数 = 还剩几天，0 = 今天到期，负数 = 已逾期几天

用法：
    python fill_next_due.py                  # 处理脚本同目录下的 TaskList.csv
    python fill_next_due.py 其他路径.csv      # 处理指定文件
"""

import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

HEADERS = ["TaskName", "AllocatedTime", "Frequency", "LastCompletionTime", "NextDueTime"]
FREQ_RE = __import__("re").compile(r"^\s*(\d+)\s*([dwm])\s*$", __import__("re").I)


def parse_frequency(text):
    """把 '1d' / '2w' / '1m' 解析为 timedelta（月按 30 天估算）。"""
    m = FREQ_RE.fullmatch(text)
    if not m:
        raise ValueError(f"无法解析频率 {text!r}，应为 1d / 2w / 1m 这类格式")
    n = int(m.group(1))
    unit = m.group(2).lower()
    if unit == "d":
        return timedelta(days=n)
    if unit == "w":
        return timedelta(weeks=n)
    return timedelta(days=30 * n)


def read_rows(path):
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    for enc in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("无法确定文件编码（已尝试 UTF-8 与 GBK）")
    return list(csv.reader(io.StringIO(text))), has_bom


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("TaskList.csv")
    rows, has_bom = read_rows(path)
    if not rows:
        raise ValueError("CSV 为空")
    if rows[0] != HEADERS:
        raise ValueError(f"表头不符，期望 {HEADERS}，实际 {rows[0]}")

    today = date.today()
    out_rows = [HEADERS]
    for idx, row in enumerate(rows[1:], 2):
        if not any(c.strip() for c in row):
            continue
        if len(row) != len(HEADERS):
            raise ValueError(f"第 {idx} 行字段数错误: {row}")
        row = list(row)
        last = date.fromisoformat(row[3].strip())
        due = last + parse_frequency(row[2])
        row[4] = str((due - today).days)
        out_rows.append(row)

    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(out_rows)
    data = buf.getvalue().encode("utf-8")
    if has_bom:
        data = b"\xef\xbb\xbf" + data

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)

    print(f"已更新 {path}（今天 {today}）")
    for r in out_rows[1:]:
        print(f"  {r[0]}: {r[4]}")


if __name__ == "__main__":
    main()
