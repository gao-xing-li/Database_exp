"""仅重放已逐条检查、已登记摘要的原始 SELECT，不自动执行新响应。"""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sys

from generate import HERE, questions, request
from reference import reference

sys.path.insert(0, str(HERE.parent / "common"))
from db import DB, EVIDENCE, connect

# 按 main、presale 顺序固定已核对的原始响应。新生成的 SQL 必须先另行审阅。
REVIEWED = {
    1: ("a02badb7c3d3f1cbe11d29d58aa42c061eadcf0ba006a76b9d9165e8d8aba2e1",
        "d64e81c52f20bb9b00f6fbbc5868a0536f2a55579fedb3e8e5090079819004bf"),
    2: ("9dede8b9b28155fd771258965fc646456749cc86411300e224ceb7a54f5d3d0e",
        "5721f777f4674b78a2a6d067ce8058ac560b1c36fbcf6f1b412cb24219559749"),
}


def reviewed(n):
    queries = {}
    for batch, digest in zip(("main", "presale"), REVIEWED[n]):
        folder = EVIDENCE / "第14周" / f"r{n}"
        if batch == "presale":
            folder /= batch
        raw = (folder / "raw.json").read_bytes()
        run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        if hashlib.sha256(raw).hexdigest() != digest or run["raw_sha256"] != digest:
            raise ValueError(f"{folder} 未经复核的响应")
        if hashlib.sha256(request(n, batch).encode()).hexdigest() != run["prompt_sha256"]:
            raise ValueError(f"{folder} 输入已变化")
        for answer in json.loads(raw)["answers"]:
            key = answer["id"]
            sql = (folder / f"{key}.sql").read_text(encoding="utf-8")
            if sql != answer["sql"] or key in queries:
                raise ValueError(f"{key} 重复或文件与原始 SQL 不符")
            queries[key] = sql
    ids = [row["id"] for b in ("main", "presale") for row in questions(b)]
    if sorted(queries) != ids:
        raise ValueError("题号不完整")
    return queries


def query(conn, sql):
    cur = conn.execute(sql)
    columns = [c[0] for c in cur.description]
    rows = [tuple(r) for r in cur]
    if cur.nextset():
        raise ValueError("每题仅允许一个结果集")
    return columns, rows


@contextmanager
def reader():
    with closing(connect()) as conn:
        conn.timeout = 15
        conn.execute("EXECUTE AS USER='Stage4Reader'")
        try:
            if conn.execute("SELECT USER_NAME()").fetchval() != "Stage4Reader":
                raise RuntimeError("未切换到只读用户")
            yield conn
        finally:
            # 连接交回 ODBC 池前恢复身份，避免下一轮重用模拟上下文。
            conn.execute("REVERT")


def run(n):
    queries = reviewed(n)
    records = {}
    with reader() as conn:
        expected = reference(conn)
        for key, sql in queries.items():
            row = {"expected": expected[key]}
            try:
                columns, rows = query(conn, sql)
                row.update(executed=True, columns=columns, rows=rows, correct=rows == expected[key])
            except Exception as exc:
                row.update(executed=False, error=str(exc), correct=False)
            records[key] = row
            print(key, "OK" if row["correct"] else row)
    counts = {k: sum(row[k] for row in records.values()) for k in ("executed", "correct")}
    print(DB, n, counts)
    return {"round": n, **counts, "results": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("round", type=int, choices=REVIEWED)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.round)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, default=str, ensure_ascii=False, indent=2)
