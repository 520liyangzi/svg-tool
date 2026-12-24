"""Install or refresh a standalone topology-verify from this local checkout."""
import argparse
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory, mkdtemp


BASE = Path(__file__).resolve().parent
NAME = "topology-verify"
RESOURCES = ("SKILL.md", "references/svg-tool.md", "scripts/scan.py",
             "scripts/parse_opt_path_mml.py", "scripts/parse_sfp_mml.py", "scripts/otdr_routes.py",
             "scripts/verify_case.py", "scripts/case_files.py", "scripts/optpath_ports.py",
             "scripts/sfp_input.py", "scripts/port_evidence.py", "scripts/port_scope.py",
             "scripts/determine_mux.py", "scripts/otdr_baseline_chain.py",
             "scripts/verify_svg.py", "scripts/detail_pages.py", "scripts/event_hosts.py",
             "scripts/review_plan.py", "references/parallel-review.md", "references/case-review.md",
             "references/batch-review.md", "scripts/verify_batch.py", "scripts/batch_report.py",
             "agents/openai.yaml")
# Keep a fixed allowlist. Never ship templates/topology.html, user data or history.
MODULES = ("svg_tool.py", "reader.py", "inspector.py", "templates.py", "group_index.py",
           "group_svg.py", "geom.py", "compare.py", "report.py", "single.py")


def managed_files():
    for name in RESOURCES:
        yield BASE / "skills" / NAME / name, Path(name)
    for name in MODULES:
        yield BASE / name, Path("scripts") / name
    # Optional user-owned parser lives outside the tracked repository files.
    sfp = BASE / "local" / "parse_sfp_mml.py"
    if sfp.is_file():
        reject_link(sfp)
        yield sfp, Path("scripts/parse_sfp_mml_local.py")


def migrate_sfp_override(staging):
    """Older installers put a private parser at the path now used by the bundled parser."""
    scripts = staging / "scripts"
    adapter = scripts / "sfp_input.py"
    previous = scripts / "parse_sfp_mml.py"
    custom = scripts / "parse_sfp_mml_local.py"
    if (previous.is_file() and not custom.exists() and adapter.is_file()
            and b'LOCAL_PARSER = SCRIPTS / "parse_sfp_mml.py"' in adapter.read_bytes()):
        previous.rename(custom)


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
    # Older installs may lack the MML parser. A manually copied skill lacks the CLI.
    markers = ("scripts/svg_tool.py", "references/svg-tool.md")
    if (not skill.is_file() or not (destination / "scripts/scan.py").is_file()
            or not any((destination / f).is_file() for f in markers)
            or skill.read_bytes().removeprefix(b"\xef\xbb\xbf").splitlines()[:2]
            != [b"---", b"name: topology-verify"]):
        raise OSError(f"未识别为 {NAME}，拒绝更新：{destination}")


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
        if all((destination / rel).is_file() and (destination / rel).read_bytes() == source.read_bytes()
               for source, rel in managed_files()):
            print("已与本地工程一致，无需更新。")
            return destination
    elif destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination} 已存在，未覆盖。")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent.parent if update else parent, prefix=".topology-") as tmp:
        staging = Path(tmp) / NAME
        if update:
            shutil.copytree(destination, staging)
            migrate_sfp_override(staging)
        for source, rel in managed_files():
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        if update:
            replace_installation(staging, destination)
        else:
            staging.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description="从本地工程自动安装或更新 topology-verify")
    parser.add_argument("directory", type=Path, nargs="?", default=Path.home() / ".agents" / "skills",
                        help="技能父目录，默认使用当前用户的 ~/.agents/skills")
    parser.add_argument("--update", action="store_true", help="仅升级已有安装，未安装时退出")
    args = parser.parse_args()
    try:
        parent = args.directory.expanduser()
        destination = parent / NAME
        update = args.update or destination.exists() or destination.is_symlink()
        folder = install(parent, update=update)
    except OSError as exc:
        print(f"安装未完成。{exc}", file=sys.stderr)
        return 1
    print(f"{NAME} 已就绪\n{folder}")
    if (folder / "scripts/parse_sfp_mml_local.py").is_file():
        print("DSP SFP 优先使用已安装的自定义脚本 scripts/parse_sfp_mml_local.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
