"""仅发送白名单模式、模板和问题。两批共 15 题，不执行模型输出。"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def questions(batch='main'):
    with (HERE / 'questions.tsv').open(encoding='utf-8') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    return rows[:13] if batch == 'main' else rows[13:]


def request(n, batch='main'):
    prompt = (HERE / f'prompt{n}.txt').read_text(encoding='utf-8')
    schema = (HERE / 'schema.md').read_text(encoding='utf-8')
    lines = [f"{q['id']} {q['question']}" for q in questions(batch)]
    return '\n\n'.join((prompt, schema, '\n'.join(lines)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('round', choices=['1', '2'])
    parser.add_argument('--batch', choices=['main', 'presale'], default='main')
    parser.add_argument('--model', default='gpt-6.2-sol')
    parser.add_argument('--out', type=Path, required=True, help='必须是新目录')
    args = parser.parse_args()
    prompt = request(args.round, args.batch)
    cli = os.getenv('CODEX_APP_RUNTIME_CLI_PATH') or shutil.which('codex.cmd') or shutil.which('codex')
    if not cli:
        raise SystemExit('请先安装并登录 Codex CLI')
    args.out.mkdir(parents=True, exist_ok=False)
    raw = args.out.resolve() / 'raw.json'
    command = [cli, 'exec', '--ignore-user-config', '--skip-git-repo-check',
               '--ephemeral', '-s', 'read-only', '-m', args.model,
               '-c', 'model_reasoning_effort="low"', '-o', str(raw), '-']
    with tempfile.TemporaryDirectory() as folder:
        start = dt.datetime.now().astimezone()
        proc = subprocess.run(command, cwd=folder, input=prompt.encode(), capture_output=True, timeout=300)
        if proc.returncode:
            errors = [s for s in proc.stderr.decode('utf-8', 'replace').splitlines() if s.startswith('ERROR:')]
            raise SystemExit(errors[-1][:450] if errors else 'CLI 未成功返回结果，请核对登录和模型名称。')
    answers = json.loads(raw.read_text(encoding='utf-8-sig'))['answers']
    if sorted(a['id'] for a in answers) != [q['id'] for q in questions(args.batch)]:
        raise ValueError('题号缺失或重复，保留原始响应供核查')
    for item in answers:
        (args.out / (item['id'] + '.sql')).write_bytes(item['sql'].encode())
    config = dict(round=int(args.round), model=args.model, effort='low',
                  cli=subprocess.check_output([cli, '--version'], text=True).strip(),
                  started=start.isoformat(), finished=dt.datetime.now().astimezone().isoformat(),
                  prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                  raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest())
    (args.out / 'run.json').write_text(json.dumps(config, indent=2), encoding='utf-8')
    print(config)


if __name__ == '__main__':
    main()
