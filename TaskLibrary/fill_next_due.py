"""命令行工具：按规则重算 TaskList.csv 的 NextDueTime 列。

用法：
    python fill_next_due.py                  # 处理脚本同目录下的 TaskList.csv
    python fill_next_due.py 其他路径.csv      # 处理指定文件
"""

import csv
import io
import sys
from pathlib import Path

_LIB_DIR = str(Path(__file__).resolve().parent)
_ROOT_DIR = str(Path(__file__).resolve().parent.parent)
for _p in (_ROOT_DIR, _LIB_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import paths  # noqa: E402
from repeat_utils import recalc_rows, upgrade_rows  # noqa: E402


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
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else paths.ensure_data_dir() / "TaskLibrary" / "TaskList.csv"
    rows, has_bom = read_rows(path)
    if not rows:
        raise ValueError("CSV 为空")
    out_rows = recalc_rows(upgrade_rows(rows))

    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(out_rows)
    data = buf.getvalue().encode("utf-8")
    if has_bom:
        data = b"\xef\xbb\xbf" + data

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)

    print(f"已更新 {path}，共 {len(out_rows) - 1} 条任务")
    for r in out_rows[1:]:
        print(f"  {r[0]}: {r[-1]}")


if __name__ == "__main__":
    main()
