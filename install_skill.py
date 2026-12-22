"""Assemble a portable topology-verify folder from the current offline CLI."""
import argparse
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory, mkdtemp


BASE = Path(__file__).resolve().parent
NAME = "topology-verify"
RESOURCES = ("SKILL.md", "references/svg-tool.md", "scripts/scan.py",
             "scripts/parse_opt_path_mml.py", "scripts/otdr_routes.py",
             "scripts/verify_svg.py", "agents/openai.yaml")
# Keep a fixed allowlist. Never ship templates/topology.html, user data or history.
MODULES = ("svg_tool.py", "reader.py", "inspector.py", "templates.py", "group_index.py",
           "group_svg.py", "geom.py", "compare.py", "report.py", "single.py")


def reject_link(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError(f"拒绝通过符号链接或目录联接更新：{path}")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise OSError(f"不支持的文件类型：{path}")


def check_installation(destination):
    source = BASE / "skills" / NAME
    if source.is_relative_to(destination) or destination.is_relative_to(source):
        raise OSError(f"不能升级工程源码目录：{destination}")
    if destination.parent == destination.parent.parent:
        raise OSError("无法在磁盘根目录之外创建备份，请使用单独的 skills 目录。")
    reject_link(destination)
    if not destination.is_dir():
        raise OSError(f"目标不是目录：{destination}")
    # Check every level before descending, including Windows junctions.
    pending = [destination]
    while pending:
        for entry in pending.pop().iterdir():
            reject_link(entry)
            if entry.is_dir():
                pending.append(entry)
    skill = destination / "SKILL.md"
    required = ("scripts/scan.py", "scripts/svg_tool.py", "scripts/parse_opt_path_mml.py")
    if (not skill.is_file() or not all((destination / f).is_file() for f in required)
            or skill.read_bytes().splitlines()[:2] != [b"---", b"name: topology-verify"]):
        raise OSError(f"未识别为 {NAME} 独立安装，拒绝更新：{destination}")


def replace_installation(staging, destination):
    # Keep the original outside the skills directory, even if rollback fails.
    root = Path(mkdtemp(dir=destination.parent.parent, prefix=f".{NAME}-backup-"))
    backup = root / NAME
    try:
        destination.rename(backup)
        try:
            staging.rename(destination)
        except BaseException:
            try:
                backup.rename(destination)
            except OSError as exc:
                raise OSError(f"自动恢复失败，请从此处恢复旧版：{backup}") from exc
            raise
    finally:
        if not backup.exists():
            root.rmdir()
    print(f"旧版已完整备份到 {backup}")


def install(parent, *, update=False):
    parent = Path(parent).expanduser()
    if update:
        for component in (*reversed(parent.parents), parent):
            reject_link(component)
    parent = parent.resolve()
    destination = parent / NAME
    if update:
        check_installation(destination)
    elif destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination} 已存在，未覆盖。升级已有安装请显式添加 --update。")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent.parent if update else parent, prefix=".topology-") as tmp:
        staging = Path(tmp) / NAME
        if update:
            shutil.copytree(destination, staging)
        for filename in RESOURCES:
            target = staging / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE / "skills" / NAME / filename, target)
        for filename in MODULES:
            shutil.copyfile(BASE / filename, staging / "scripts" / filename)
        if update:
            replace_installation(staging, destination)
        else:
            staging.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description="将独立可用的 topology-verify 复制到指定的技能目录")
    parser.add_argument("directory", type=Path, nargs="?", default=BASE/"local"/"skills",
                        help="CodeAgent 的 skills 父目录，默认在本工程 local/skills 下生成可复制版本")
    parser.add_argument("--update", action="store_true", help="完整备份已有独立安装并升级，保留自定义文件")
    args = parser.parse_args()
    try:
        folder = install(args.directory, update=args.update)
    except OSError as exc:
        print(f"安装未完成。{exc}", file=sys.stderr)
        return 1
    print(f"技能目录已生成\n{folder}\n请在 CodeAgent 中加载此目录中的 SKILL.md。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
