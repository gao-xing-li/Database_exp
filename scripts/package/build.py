"""从当前提交导出两份课程材料和一份独立的公开源码包。只使用 Git 和 Python 标准库。"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import json
import posixpath
import re
import subprocess
import tarfile
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = "单门店经营系统源码"
PHASE = "第四阶段作业_v3.0"
FULL = "完整实验项目"
ASSIGNMENTS = "docs/小组分工.md"
REPORT = "reports/第四阶段/第四阶段实验报告.pdf"
SHARED = (
    "database/", "analytics/", "scripts/stage4/", "tests/concurrency/",
    "tests/prediction/", "tests/restock/", "tests/modeling/",
    "docs/课程要求/第14-17周/", "experiments/第四阶段/", "reports/第四阶段/",
)
EARLIER = (
    "web/", "scripts/stage2/", "scripts/stage3/", "tests/stage3/",
    "docs/课程要求/第10-13周/", "docs/设计与决策/",
    "experiments/第一阶段/", "experiments/第二阶段/", "experiments/第三阶段/",
    "reports/第一阶段/", "reports/第二阶段/", "reports/第三阶段/",
)
CONTEXT = {
    ASSIGNMENTS, "experiments/第一阶段/第一周 业务设计.md",
    "experiments/第一阶段/第二周 数据库设计.md",
}
INTERNAL = {
    "docs/设计与决策/仓库整理与交付.md", "experiments/第三阶段/整改设计与自审.md",
    "experiments/第四阶段/第16-17周交接.docx",  # 前两周结束时的旧版操作说明
}
LINK = re.compile(r"(!?\[[^\]\n]*\])\(([^)\n]+)\)")


def git(*args):
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=ROOT)


def select(name, full):
    if name in INTERNAL:
        return False
    if name in CONTEXT or name.startswith(SHARED):
        return True
    if name.startswith("tests/stage3/") and name.endswith(".sql"):
        return True
    return full and (name.startswith(EARLIER) or name in {"docs/README.md", "README.md"})


def check_path(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
            or any(part.startswith(".") or part in {"__pycache__", "output"} for part in path.parts)
            or ".local." in name or path.suffix.lower() in {".zip", ".bak", ".pyc", ".log", ".jsonl", ".env", ".pem", ".key"}
            or (name.startswith("web/") and name.endswith(".json") and name != "web/config.example.json")):
        raise ValueError(f"禁止打包本地或未审查的文件 {name}")


def markdown(name, body, names):
    """只将明确留在维护库中的引用改为文字，其他缺失引用直接阻止导出。"""
    def resolve(match):
        label, url = match.groups()
        target = unquote(url.strip("<>").split("#", 1)[0])
        if not target or re.match(r"^(https?://|mailto:)", target):
            return match.group()
        ref = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
        if ref in names or any(f.startswith(ref + "/") for f in names):
            return match.group()
        if (ref.startswith("docs/过程记录/") or ref in INTERNAL or ref == "web/01_架构与接口.md"):
            return label[1:-1] + "（见小组维护仓库）"
        raise ValueError(f"缺少包内引用 {name} → {ref}")
    return LINK.sub(resolve, body)


def prepare(source, full, commit):
    files = {k: v for k, v in source.items() if select(k, full)}
    if full:
        main = files["README.md"].decode().split("## 仓库维护与交付")[0].rstrip()
        files["README.md"] = (main + "\n\n本包涵盖第 1–17 周，版本见 [VERSION.txt](VERSION.txt)。\n").encode()
    else:
        intro = source["scripts/package/第四阶段说明.md.in"].decode()
        guide = files["experiments/第四阶段/README.md"].decode()
        # 复制操作说明到阶段包首页，原位置仍可供周记录反向引用。
        guide = guide[guide.index("## 运行环境与新建独立副本"):]
        def rebase(match):
            label, url = match.groups()
            if url.startswith(("#", "https://", "http://")):
                return match.group()
            return label + "(" + posixpath.normpath("experiments/第四阶段/" + url) + ")"
        files["README.md"] = (intro.rstrip() + "\n\n" + LINK.sub(rebase, guide)).encode()
        team = files[ASSIGNMENTS].decode()
        files[ASSIGNMENTS] = ("# 第四阶段小组分工\n\n" + team[team.index("## 第14—17周"):]).encode()
    files["VERSION.txt"] = f"{FULL if full else PHASE}\nGit {commit}\n".encode()
    for name, data in files.items():
        check_path(name)
        if name.endswith(".md"):
            files[name] = markdown(name, data.decode("utf-8"), files).encode()
    for name in (REPORT, "reports/第四阶段/main.tex", "reports/第四阶段/SYSUReport.cls",
                 "reports/第四阶段/figures/sysu.jpg", "reports/第四阶段/LICENSE",
                 "experiments/第四阶段/实机复现/截图/01-refund.png",
                 "experiments/第四阶段/实机复现/截图/06-restock.png",
                 "analytics/prediction/train_predict.py", "scripts/stage4/prepare.py",
                 "scripts/stage4/verify.py", "scripts/stage4/demo.sql", "experiments/第四阶段/ai_log.md",
                 "database/restock/prediction_restock.sql", "tests/restock/integration.py"):
        if not files.get(name):
            raise ValueError(f"缺少交付材料 {name}")
    if full and not all(files.get(n) for n in ("web/run.py", "tests/stage3/replay.py", "web/config.example.json")):
        raise ValueError("完整包缺少工作台或复验入口")
    return files


def prepare_public(source):
    """只选运行所需的源码、合成样例和已核对查询，不从含身份信息的课程包删减。"""
    files = {"README.md": source["scripts/package/公开源码说明.md.in"]}
    for name, data in source.items():
        path = PurePosixPath(name)
        if (name.startswith(("web/", "database/", "analytics/", "tests/", "scripts/stage2/",
                             "scripts/stage3/", "scripts/stage4/"))
                and path.suffix in {".py", ".sql", ".js", ".css", ".html", ".cmd", ".ps1"}):
            files[name] = data
    for name in ("web/compose.yaml", "web/config.example.json", "web/requirements.txt",
                 "web/requirements-windows.txt", "web/requirements-browser.txt", "analytics/requirements.txt",
                 "analytics/nl2sql/questions.tsv", "analytics/nl2sql/schema.md",
                 "analytics/nl2sql/prompt1.txt", "analytics/nl2sql/prompt2.txt"):
        files[name] = source[name]

    base = "experiments/第四阶段/"
    for n in (1, 2):
        root = f"{base}第14周/r{n}/"
        files[root+"results.json"] = source[root+"results.json"]
        for part in ("", "presale/"):
            folder = root + part
            raw = source[folder+"raw.json"]
            files[folder+"raw.json"] = raw
            run = json.loads(source[folder+"run.json"])
            hashes = {k: run[k] for k in ("prompt_sha256", "raw_sha256")}
            files[folder+"run.json"] = (json.dumps(hashes, indent=2)+"\n").encode()
            for answer in json.loads(raw)["answers"]:
                name = folder + answer["id"] + ".sql"
                files[name] = source[name]
    for item in ("calendar.csv", "feature_dataset.csv", "history.csv", "quality.json",
                 "stock.csv", "train.csv", "test.csv"):
        name = base + "第15周/data/" + item
        files[name] = source[name]
    for demo in ("01-refund.sql", "02-arrival.sql", "03-columns.sql"):
        name = base + "实机复现/" + demo
        sql = source[name].decode("utf-8-sig")
        if not sql.startswith("USE [AnimeGoodsStoreDB_Week6_Stage4_"):
            raise ValueError(f"请复核演示脚本的选库语句 {name}")
        files[name] = ("SELECT DB_NAME() AS current_database;\n" + sql.split("\n", 1)[1]).encode()

    # 从小组分工获取本组学号和姓名，避免把身份清单再抄一份。源码包内也不放 Git 提交号。
    identities = re.findall(r"(?m)^(\S+)\s+计算机学院[^0-9\n]*(\d{8})", source[ASSIGNMENTS].decode())
    if len(identities) != 2:
        raise ValueError("请先核对小组分工中的身份信息再导出公开源码")
    private = re.compile(r"(?i)C:[\\/]+Users[\\/]|/home/|/Users/|DESKTOP-[a-z0-9]+|"
                         r"\bsk-[a-z0-9_-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                         r"github\.com/|[a-z0-9_.+-]+@[a-z0-9_-]+\.[a-z]{2,}")
    for name, data in files.items():
        check_path(name)
        enc = "gb18030" if re.match(r"database/base/0[0-5]_", name) else "utf-8-sig"
        text = name + "\n" + data.decode(enc)
        if private.search(text) or any(s in text for pair in identities for s in pair):
            raise ValueError(f"公开包中有待核对的身份、路径或凭据信息 {name}")
    markdown("README.md", files["README.md"].decode(), files)
    return files


def build():
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    with tarfile.open(fileobj=BytesIO(git("archive", "--format=tar", commit)), mode="r:") as tar:
        source = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
    bundles = {PHASE: prepare(source, False, commit), FULL: prepare(source, True, commit),
               PUBLIC: prepare_public(source)}
    for title, files in bundles.items():
        output = ROOT / "output" / ("公开源码" if title == PUBLIC else "交付") / commit[:7]
        output.mkdir(parents=True, exist_ok=True)
        target = output / (f"{title}.zip" if title == PUBLIC else f"{title}_郑立峰_李维政.zip")
        with BytesIO() as buffer:
            with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
                for name, data in sorted(files.items()):
                    info = ZipInfo(f"{title}/{name}")
                    info.create_system = 0
                    info.compress_type = ZIP_DEFLATED
                    archive.writestr(info, data)
            content = buffer.getvalue()
        with ZipFile(BytesIO(content)) as check:
            if check.testzip() or len(check.namelist()) != len(files):
                raise ValueError(f"归档校验失败 {title}")
        if target.exists():
            if target.read_bytes() != content:
                raise FileExistsError(f"已有不同内容的同名文件，请先核对 {target}")
        else:
            with target.open("xb") as f:
                f.write(content)
        print(target.relative_to(ROOT), len(files), "文件", sha256(content).hexdigest())


if __name__ == "__main__":
    build()
