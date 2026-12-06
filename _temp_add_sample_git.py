"""把示例数据文件夹加入源码项目，并给 .gitignore 加例外。"""
import shutil
from pathlib import Path

SRC = Path(r"D:\mine\安装包\自己写的软件\TimeManager\示例数据")
DST = Path(r"D:\mine\AI\时间管理\TimeManager\示例数据")
GI = Path(r"D:\mine\AI\时间管理\TimeManager\.gitignore")

if DST.exists():
    shutil.rmtree(DST, ignore_errors=True)
shutil.copytree(SRC, DST)
print(f"copied sample folder: {sum(1 for _ in DST.rglob('*') if _.is_file())} files")

text = GI.read_text(encoding="utf-8")
EXCEPTION = (
    "\n# 示例数据（虚构，可公开；覆盖上面的真实数据忽略规则）\n"
    "!示例数据/\n"
    "!示例数据/**\n"
)
if "!示例数据" not in text:
    GI.write_text(text.rstrip("\n") + "\n" + EXCEPTION, encoding="utf-8")
    print("updated .gitignore")
else:
    print(".gitignore already has exception")
