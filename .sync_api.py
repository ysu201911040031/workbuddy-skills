# -*- coding: utf-8 -*-
"""用 GitHub REST API 把本地工作区同步到远端。

为什么要这个脚本：本机走代理时 `git push` 反复被掐断
（CONNECT tunnel failed 502 / Empty reply from server），但 REST API 稳定。

做法：对比本地与远端 tree，算出增/改/删，再用 Git Data API 一次提交。
已存在的 blob 复用 sha，不做无用上传。
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

OWNER = 'ysu201911040031'
REPO = 'workbuddy-skills'
BRANCH = 'main'
ROOT = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
API = 'https://api.github.com'
COMMIT_MSG_FILE = os.path.join(ROOT, '.commit-msg')

SKIP_DIRS = {'.git', '__pycache__', '.venv', 'node_modules'}
SKIP_FILES = {'.commit-msg'}


def token():
    out = subprocess.run(['git', 'credential', 'fill'],
                         input='protocol=https\nhost=github.com\n\n',
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith('password='):
            return line.split('=', 1)[1]
    raise SystemExit('拿不到令牌')


TOKEN = token()


def api(method, path, payload=None, retries=5, allow404=False):
    data = json.dumps(payload).encode() if payload is not None else None
    last = None
    for i in range(retries):
        req = urllib.request.Request(API + path, data=data, method=method)
        req.add_header('Authorization', 'Bearer ' + TOKEN)
        req.add_header('Accept', 'application/vnd.github+json')
        req.add_header('Content-Type', 'application/json')
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                body = r.read().decode()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:200]
            if e.code == 404 and allow404:
                return None
            last = 'HTTP %d %s' % (e.code, detail)
            if 400 <= e.code < 500 and e.code != 429:
                raise SystemExit('%s %s → %s' % (method, path, last))
        except Exception as e:
            last = '%s: %s' % (type(e).__name__, e)
        time.sleep(1.5 * (i + 1))
    raise SystemExit('重试耗尽 %s %s: %s' % (method, path, last))


def local_files():
    out = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn in SKIP_FILES or fn.endswith('.pyc'):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT).replace('\\', '/')
            out[rel] = full
    return out


def remote_tree():
    """返回 {path: blob_sha}；仓库为空返回 {}。"""
    ref = api('GET', '/repos/%s/%s/git/ref/heads/%s' % (OWNER, REPO, BRANCH),
              allow404=True)
    if not ref:
        return {}, None
    head = ref['object']['sha']
    tree = api('GET', '/repos/%s/%s/git/trees/%s?recursive=1' % (OWNER, REPO, head))
    return {i['path']: i['sha'] for i in tree.get('tree', [])
            if i['type'] == 'blob'}, head


def blob_sha(content: bytes) -> str:
    """Git 计算 blob sha 的方式：'blob <len>\\0' + content 的 sha1。

    本地就能算出，用于跳过内容未变的文件，避免无谓上传。
    """
    import hashlib
    h = hashlib.sha1()
    h.update(b'blob %d\x00' % len(content))
    h.update(content)
    return h.hexdigest()


def main():
    local = local_files()
    remote, head = remote_tree()
    print('本地 %d 个文件，远端 %d 个' % (len(local), len(remote)))

    tree_items = []
    added = changed = 0
    for rel, full in sorted(local.items()):
        content = open(full, 'rb').read()
        sha = blob_sha(content)
        if remote.get(rel) == sha:
            tree_items.append({'path': rel, 'mode': '100644',
                               'type': 'blob', 'sha': sha})
            continue
        blob = api('POST', '/repos/%s/%s/git/blobs' % (OWNER, REPO),
                   {'content': base64.b64encode(content).decode(),
                    'encoding': 'base64'})
        tree_items.append({'path': rel, 'mode': '100644',
                           'type': 'blob', 'sha': blob['sha']})
        if rel in remote:
            changed += 1
        else:
            added += 1

    deleted = sorted(set(remote) - set(local))
    print('新增 %d，修改 %d，删除 %d' % (added, changed, len(deleted)))
    for d in deleted[:20]:
        print('  - %s' % d)

    # 提交完整 tree（不用 base_tree）。
    # 原因：本仓库是「全量镜像」语义，删除文件必须靠「不在 tree_items 里」生效；
    # 若带 base_tree，被删的文件会继续留在远端。本地文件数不多，全量 tree 更不容易错。
    tree = api('POST', '/repos/%s/%s/git/trees' % (OWNER, REPO), {'tree': tree_items})

    msg_path = COMMIT_MSG_FILE
    msg = open(msg_path, encoding='utf-8').read().strip() if os.path.exists(msg_path) \
        else 'chore: 同步'

    commit = api('POST', '/repos/%s/%s/git/commits' % (OWNER, REPO),
                 {'message': msg, 'tree': tree['sha'], 'parents': [head]})
    api('PATCH', '/repos/%s/%s/git/refs/heads/%s' % (OWNER, REPO, BRANCH),
        {'sha': commit['sha'], 'force': False})
    print('已推送 commit %s' % commit['sha'][:8])
    print('https://github.com/%s/%s' % (OWNER, REPO))
    return 0


if __name__ == '__main__':
    sys.exit(main())
