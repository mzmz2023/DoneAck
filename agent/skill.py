"""Install a self-contained copy of the offline CLI in an Agent Skills directory."""

import argparse
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent / "doneack"
TEMPLATE = HERE / "skills" / "doneack"
RUNTIME = (
    "__init__.py", "cli.py", "acceptance.py", "core.py", "hints.py", "features.py", "history.py",
    "unittest_runner.py",
    "report.html", "report.js", "report.css", "board.js", "features.js", "history.js", "guidance.js", "session.js", "client.css",
)
PROMPT = "用 $doneack 生成离线验收报告，列出缺失、失败或过期的证据，等待我确认。"


def default_dir():
    return Path.home() / ".agents" / "skills"


def files():
    for name in ("SKILL.md", "agents/openai.yaml", "scripts/run.py"):
        yield Path(name), TEMPLATE / name
    for name in RUNTIME:
        yield Path("scripts", "doneack", name), PACKAGE / name


def status(directory):
    target = directory / "doneack"
    if target.is_symlink():
        return "conflict"
    if not target.exists():
        return "absent"
    for relative, source in files():
        path = target / relative
        if not path.is_file() or path.read_bytes() != source.read_bytes():
            return "conflict"
    return "installed"


def install(directory):
    directory = directory.expanduser().resolve()
    target = directory / "doneack"
    state = status(directory)
    if state == "conflict":
        raise FileExistsError(f"已有其他版本或同名文件，未覆盖。请先将原目录移到技能目录外备份。\n{target}")
    if state == "absent":
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            staged = Path(tmp) / "doneack"
            for relative, source in files():
                dest = staged / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(source.read_bytes())
            staged.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="将独立的 DoneAck Skill 部署到 Agent 技能目录")
    parser.add_argument("--skills-dir", type=Path, default=default_dir())
    args = parser.parse_args()
    try:
        print(install(args.skills_dir))
        print(PROMPT)
    except OSError as err:
        parser.error(str(err))
