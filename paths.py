"""路径统一管理：资源目录与数据目录分离。

资源目录（只读）：图标、主题、子窗口源码等随程序一起分发的内容。
    - 源码运行：项目根目录
    - 打包运行：PyInstaller 解压目录（sys._MEIPASS）

数据目录（可写）：任务库、今日任务、配置、完成记录等用户数据。
    - 源码运行：项目根目录（保持原有调试习惯）
    - 打包运行：%APPDATA%\\时间管理（Windows 用户目录，普通用户可写）

首次在打包模式下运行时，会把资源目录里的初始/历史数据迁移到数据目录；
迁移只复制目标不存在的文件，可安全中断后续跑，绝不覆盖已有用户数据。
"""

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "时间管理"

# 自定义数据目录存放在注册表 HKCU（普通用户恒定可写，不依赖安装目录权限）
DATA_DIR_REG_KEY = r"Software\TimeManager"
DATA_DIR_REG_VALUE = "DataDir"

# 需要迁移的数据文件（相对目录）
DATA_FILES = (
    Path("TaskLibrary") / "TaskList.csv",
    Path("DailyTasks") / "TodayTasks.csv",
    Path("DailyTasks") / "FixedTasks.csv",
    Path("WishList") / "WishList.csv",
    Path("DoneOnceTasks.csv"),
    Path("done_minutes.txt"),
    Path("last_clear.txt"),
    Path("timer_config.json"),
)


def is_frozen():
    """是否为 PyInstaller 打包后的运行环境。"""
    return bool(getattr(sys, "frozen", False))


def resource_dir():
    """资源目录：随程序分发的只读内容所在位置。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def get_custom_data_dir():
    """读取用户自定义数据目录（注册表 HKCU），未设置返回 None。"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, DATA_DIR_REG_KEY)
        try:
            value, _ = winreg.QueryValueEx(key, DATA_DIR_REG_VALUE)
        finally:
            winreg.CloseKey(key)
        value = str(value).strip()
        return Path(value) if value else None
    except (OSError, FileNotFoundError, ValueError):
        return None


def set_custom_data_dir(path):
    """把自定义数据目录写入注册表 HKCU，返回是否成功。"""
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, DATA_DIR_REG_KEY)
        try:
            winreg.SetValueEx(key, DATA_DIR_REG_VALUE, 0, winreg.REG_SZ, str(path))
        finally:
            winreg.CloseKey(key)
        return True
    except OSError:
        return False


def clear_custom_data_dir():
    """清除自定义数据目录设置，恢复默认位置。"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, DATA_DIR_REG_KEY, 0,
                             winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(key, DATA_DIR_REG_VALUE)
        except FileNotFoundError:
            pass
        finally:
            winreg.CloseKey(key)
        return True
    except OSError:
        return False


def data_dir():
    """数据目录：自定义目录优先，其次打包默认位置。"""
    custom = get_custom_data_dir()
    if custom is not None:
        return custom
    if not is_frozen():
        return Path(__file__).resolve().parent
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    elif sys.platform == "win32":
        base = Path.home() / "AppData" / "Roaming"
    else:
        base = Path.home() / ".config"
    return base / APP_NAME


def _copy_if_missing(src, dst):
    """仅当目标不存在时原子复制单个文件，返回是否发生了复制。"""
    if dst.exists() or not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".migrate.tmp")
    try:
        shutil.copy2(src, tmp)
        tmp.replace(dst)
        return True
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def ensure_data_dir():
    """创建数据目录并在首次运行时迁移历史数据，返回数据目录 Path。

    迁移规则：只复制目标尚不存在的文件，因此中途失败可再次运行续传，
    且永远不会用打包内的旧模板覆盖用户已经产生的数据。
    """
    target = data_dir()
    target.mkdir(parents=True, exist_ok=True)
    if not is_frozen():
        return target

    source = resource_dir()
    if source.resolve() == target.resolve():
        return target
    for rel in DATA_FILES:
        src = source / rel
        dst = target / rel
        if not dst.exists() and src.is_file():
            _copy_if_missing(src, dst)
    return target


def migrate_data(src, dst):
    """把旧数据目录里的用户数据复制到新目录，只复制目标不存在的文件。

    返回实际复制的文件数量；两目录相同则不做事。
    """
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return 0
    dst.mkdir(parents=True, exist_ok=True)
    count = 0
    for rel in DATA_FILES:
        s, d = src / rel, dst / rel
        if s.is_file() and not d.exists():
            if _copy_if_missing(s, d):
                count += 1
    return count


def data_path(relative):
    """返回数据目录下某个相对路径的绝对路径。"""
    return data_dir() / Path(relative)
