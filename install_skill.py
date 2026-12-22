"""Assemble a portable topology-verify folder from the current offline CLI."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


BASE = Path(__file__).resolve().parent
NAME = "topology-verify"
RESOURCES = ("SKILL.md", "references/svg-tool.md", "scripts/scan.py",
             "scripts/parse_opt_path_mml.py", "agents/openai.yaml")
# Keep a fixed allowlist. Never ship templates/topology.html, user data or history.
MODULES = ("svg_tool.py", "reader.py", "inspector.py", "templates.py", "group_index.py",
           "group_svg.py", "geom.py", "compare.py", "report.py", "single.py")


def install(parent):
    parent = Path(parent).expanduser().resolve()
    destination = parent / NAME
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination} 已存在，未覆盖。请选择空的目标位置或先移走旧版。")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent, prefix=".topology-") as tmp:
        staging = Path(tmp) / NAME
        for filename in RESOURCES:
            target = staging / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE / "skills" / NAME / filename, target)
        for filename in MODULES:
            shutil.copyfile(BASE / filename, staging / "scripts" / filename)
        staging.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description="将独立可用的 topology-verify 复制到指定的技能目录")
    parser.add_argument("directory", type=Path, nargs="?", default=BASE/"local"/"skills",
                        help="CodeAgent 的 skills 父目录，默认在本工程 local/skills 下生成可复制版本")
    args = parser.parse_args()
    try:
        folder = install(args.directory)
    except OSError as exc:
        print(f"安装未完成。{exc}", file=sys.stderr)
        return 1
    print(f"技能目录已生成\n{folder}\n请在 CodeAgent 中加载此目录中的 SKILL.md。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
