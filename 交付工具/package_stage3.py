"""在指定输出目录生成可独立解压的文件夹和 ZIP。示例：python 交付工具/package_stage3.py .."""
import argparse
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "第三阶段提交_郑立峰_李维政"
STAGE = "第三阶段提交/"
REPORT = STAGE + "报告/"
WEB = "第7-9周业务产出/"
FILES = {
    "交付工具/第三阶段提交说明.md": "README.md",
    REPORT + "第三阶段实验报告-修订版.pdf": "第10-13周_阶段实验报告.pdf",
    "report-stage2/SYSUReport.cls": REPORT + "模板/SYSUReport.cls",
    "report-stage2/figures/sysu.jpg": REPORT + "模板/sysu.jpg",
}
KEEP = (
    "run_store_demo.py", "run_store_demo.cmd",
    "10-13周小组分工/问题决策.md", "第1-4周业务产出/第一周 业务设计.md",
    "第六周业务产出/migration.sql",
    *(STAGE + f for f in ("README.md", "A侧交接.md", "设计与交接.md", "ai_log.md",
                          "isolated_store.py", "prepare_stage3.py", "打开A侧验收.py")),
    REPORT + "README.md", REPORT + "main.tex", REPORT + "slides_a_3.html",
    STAGE + "结果/2026-12-06_预购隔离联测.txt",
    STAGE + "结果/2026-12-06_正式A库预购流水.txt",
    *(WEB + f for f in ("run.py", "config.example.json", "requirements.txt", "requirements-browser.txt",
                        "requirements-windows.txt", "scripts/init_demo.py", "scripts/upgrade_presale.py",
                        "scripts/reset_web_password.py", "tests/test_password_reset.py", "tests/conftest.py")),
)
LINK = re.compile(r"\]\((<[^>]+>|[^)\n]+)\)")


def package_files():
    entries = dict(FILES)
    entries.update((name, name) for name in KEEP)
    # 这些目录也有真实账号、操作日志和缓存；只选 Git 已跟踪的交付文件，内容取当前工作树。
    tracked = subprocess.check_output(
        ["git", "-c", f"safe.directory={ROOT.as_posix()}", "-C", str(ROOT), "ls-files", "-z"]
    ).decode().split("\0")
    groups = (STAGE + "代码/", STAGE + "测试/", STAGE + "结果/", WEB + "app/", WEB + "sql/")
    for name in tracked:
        if name.startswith(groups) or re.fullmatch(r"第1-4周业务产出/0[1-7]_[^/]+\.sql", name):
            entries[name] = name
    return entries


def adapt_document(source, path, entries):
    content = path.read_text(encoding="utf-8")
    if source == REPORT + "README.md":
        content = content.replace("仓库内的 \x60report-stage2/SYSUReport.cls\x60、\x60report-stage2/figures/sysu.jpg\x60",
                                  "本目录的 \x60模板/SYSUReport.cls\x60、\x60模板/sysu.jpg\x60")
    if source == STAGE + "README.md":
        content = content.replace("[第二阶段运行说明](../第二阶段提交/第7-9周_Web应用与集成测试/README.md)",
                                  "[本包环境准备](../README.md#首次建库与启动)")

    def relocate(match):
        url = match[1].strip("<>")
        target, mark, anchor = url.partition("#")
        origin = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(target)))
        if origin in entries and entries[origin] != origin:
            relative = posixpath.relpath(entries[origin], posixpath.dirname(entries[source]))
            return "](" + relative + mark + anchor + ")"
        return match[0]

    # 总入口的链接已经按交付位置编写。
    if entries[source] != "README.md":
        content = LINK.sub(relocate, content)
    path.write_text(content, encoding="utf-8")


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    final = output / NAME
    archive = output / (NAME + ".zip")
    if final.exists() or archive.exists():
        raise FileExistsError("同名交付物已经存在。请指定空输出目录，保留已有版本。")
    entries = package_files()
    with tempfile.TemporaryDirectory(dir=output) as temp:
        folder = Path(temp) / NAME
        for source, target in entries.items():
            path = folder / target
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, path)
            if path.suffix == ".md":
                adapt_document(source, path, entries)
        for path in folder.rglob("*.md"):
            for ref in LINK.findall(path.read_text(encoding="utf-8")):
                target = unquote(ref.strip("<>").partition("#")[0])
                if target and "://" not in target and not (path.parent / target).exists():
                    raise ValueError(f"{path.relative_to(folder)} 中的链接未收录：{ref}")
        zipped = Path(temp) / archive.name
        with ZipFile(zipped, "w", ZIP_DEFLATED, compresslevel=9) as z:
            for target in sorted(entries.values()):
                z.write(folder / target, NAME + "/" + target)
        with ZipFile(zipped) as z:
            assert z.testzip() is None and len(z.namelist()) == len(entries)
        folder.rename(final)
        try:
            zipped.rename(archive)
        except OSError:
            final.rename(folder)
            raise
    print(f"{len(entries)} 个文件\n{final}\n{archive}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output.resolve())
