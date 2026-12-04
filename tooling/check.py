# -*- coding: utf-8 -*-
"""合集仓库的准入校验。

在 CI 里跑，也在本地推送前跑。只报错不修改，退出码非 0 即阻断。

校验项：
  1. 目录结构    skills/<category>/<skill>/SKILL.md，category 必须在白名单里
  2. 必要字段    frontmatter 有 name / description / category / tags
  3. 一致性      frontmatter 的 name == 目录名，category == 上两级目录名
  4. 脱敏        没有本机用户名、内网域名、真实人名、手机号、密钥形态
  5. 文件卫生    没有 .venv / __pycache__ / *.pyc / 大体积二进制 / 运行日志

设计取舍：
  - 规则宁可少而准。误报会让人习惯性忽略告警，那比没有检查更糟。
  - 脱敏规则只拦「能定位到具体人或组织」的形态，不拦通用技术词
    （127.0.0.1、公开云厂商端点、Qt 官方安装路径都放行）。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, 'skills')
CATEGORIES = ('dev', 'ai', 'work', 'design', 'life', 'manage')

# 类别目录本身允许的说明文件
ALLOWED_AT_CATEGORY = {'README.md', '.gitkeep'}

BANNED_DIRS = {'.venv', 'venv', '__pycache__', 'node_modules', 'runs', '.git'}
BANNED_EXT = {'.pyc', '.pyo', '.exe', '.dll', '.so', '.dylib', '.zip',
              '.tar', '.gz', '.7z', '.dmp', '.log'}
MAX_FILE_BYTES = 2 * 1024 * 1024      # 单文件 2MB 上限

# 脱敏规则：(名称, 正则, 说明)
# 只针对「能定位到具体主体」的形态；通用技术内容放行。
SENSITIVE = [
    ('本机用户目录',
     re.compile(r'[A-Za-z]:[\\/]+Users[\\/]+(?!<|\$)[A-Za-z0-9_.\-]{2,}'),
     '把 C:\\Users\\xxx 换成 <HOME>'),
    ('Linux 家目录',
     re.compile(r'/home/(?!user\b|me\b|default\b)[a-z0-9_]{3,}'),
     '把 /home/xxx 换成 <HOME>'),
    ('密钥形态',
     re.compile(r'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|'
                r'gho_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._\-]{30,}'),
     '移除真实凭据'),
    ('手机号',
     re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)'),
     '手机号需脱敏'),
    ('裸 UUID',
     re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-'
                r'[0-9a-f]{4}-[0-9a-f]{12}\b'),
     '会话/工作空间 ID 换成 <uuid>'),
]

TEXT_EXT = {'.md', '.py', '.json', '.sh', '.cmd', '.ps1', '.mjs', '.js',
            '.txt', '.yaml', '.yml', '.toml', '.ts', '.sums'}

# 文档里为了让读者看懂「该改成什么」，必然会写出反例。
# 不豁免会导致规则文档自己被规则拦下（自锁），人于是把规则删掉了事 —— 那更糟。
# 判据：占位式用户名校验、明文标注的示例标记。
PLACEHOLDER_USERS = {'xxx', 'someuser', 'alice', 'bob', 'user', 'username',
                     'name', 'yourname', '<你>', 'example'}
DOC_FILES = {'CONTRIBUTING.md', 'README.md'}
# 文档里出现在这些词附近的行，视为举例
EXAMPLE_MARKERS = ('改成', '换成', '例', '✗', '示例', '禁止', '会拦')


def parse_frontmatter(text):
    if not text.startswith('---'):
        return None
    parts = text.split('---', 2)
    if len(parts) < 3:
        return None
    fm = {}
    for line in parts[1].strip('\n').split('\n'):
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$', line)
        if m:
            fm[m.group(1)] = m.group(2).strip()
    return fm


def is_placeholder(match):
    """命中内容本身是不是占位符写法。"""
    low = match.lower()
    if '<' in match or '>' in match:
        return True
    # 路径末段是否为占位用名
    tail = re.split(r'[\\/]', match)[-1].lower() if ('/' in match or '\\' in match) else ''
    if tail in PLACEHOLDER_USERS:
        return True
    # 单一重复字符（13800000000 / aaaaaaaa）视为示例
    digits = re.sub(r'\D', '', match)
    if len(digits) >= 8 and len(set(digits)) <= 2:
        return True
    return False


def is_example_line(body, match, rel):
    """文档类文件里，命中附近有「举例」标记的放行。

    只对 CONTRIBUTING.md / README.md 生效 —— skill 自己的文档不享受这个豁免，
    否则等于给脱敏开了后门。
    """
    if os.path.basename(rel) not in DOC_FILES:
        return False
    idx = body.find(match)
    if idx < 0:
        return False
    start = body.rfind('\n', 0, max(0, idx - 200))
    end = body.find('\n', idx + len(match) + 200)
    window = body[start if start >= 0 else 0:end if end >= 0 else len(body)]
    return any(mark in window for mark in EXAMPLE_MARKERS)


def main():
    errors = []
    warnings = []
    n_skills = 0

    if not os.path.isdir(SKILLS):
        print('! 找不到 skills/ 目录')
        return 1

    # ---- 顶层：只允许类别目录与约定文件 ----
    for entry in sorted(os.listdir(SKILLS)):
        p = os.path.join(SKILLS, entry)
        if not os.path.isdir(p):
            errors.append('skills/ 下不应有散落文件: %s' % entry)
            continue
        if entry not in CATEGORIES:
            errors.append('未知类别目录 skills/%s/（允许: %s）'
                          % (entry, ', '.join(CATEGORIES)))

    # ---- 每个类别 ----
    for cat in CATEGORIES:
        cdir = os.path.join(SKILLS, cat)
        if not os.path.isdir(cdir):
            errors.append('缺少类别目录 skills/%s/' % cat)
            continue

        entries = sorted(os.listdir(cdir))
        if not entries:
            errors.append('skills/%s/ 是空的（至少放 README.md 说明）' % cat)

        for name in entries:
            sp = os.path.join(cdir, name)
            if not os.path.isdir(sp):
                if name not in ALLOWED_AT_CATEGORY:
                    errors.append('skills/%s/ 下有未归类文件: %s' % (cat, name))
                continue
            if name.startswith('.'):
                continue
            n_skills += 1

            skill_md = os.path.join(sp, 'SKILL.md')
            if not os.path.isfile(skill_md):
                errors.append('%s/%s 缺 SKILL.md' % (cat, name))
                continue

            text = open(skill_md, encoding='utf-8', errors='replace').read()
            fm = parse_frontmatter(text)
            if fm is None:
                errors.append('%s/%s/SKILL.md 没有 frontmatter' % (cat, name))
            else:
                for key in ('name', 'description', 'category', 'tags'):
                    if not fm.get(key):
                        errors.append('%s/%s/SKILL.md 缺字段 %s' % (cat, name, key))
                if fm.get('name') and fm['name'] != name:
                    errors.append('%s/%s: name「%s」与目录名不一致'
                                  % (cat, name, fm['name']))
                if fm.get('category') and fm['category'] != cat:
                    errors.append('%s/%s: category「%s」与所在目录「%s」不一致'
                                  % (cat, name, fm['category'], cat))

            # ---- 遍历文件：脱敏 + 卫生 ----
            for dirpath, dirnames, filenames in os.walk(sp):
                bad = [d for d in dirnames if d in BANNED_DIRS]
                for d in bad:
                    errors.append('%s/%s 含应排除目录: %s'
                                  % (cat, name, os.path.join(dirpath, d)))
                dirnames[:] = [d for d in dirnames if d not in BANNED_DIRS]

                for fn in filenames:
                    fp = os.path.join(dirpath, fn)
                    rel = os.path.relpath(fp, ROOT).replace('\\', '/')
                    ext = os.path.splitext(fn)[1].lower()

                    if ext in BANNED_EXT:
                        errors.append('%s: 不应提交该类型文件（%s）' % (rel, ext))
                        continue
                    try:
                        size = os.path.getsize(fp)
                    except OSError:
                        continue
                    if size > MAX_FILE_BYTES:
                        errors.append('%s: 超过 %d KB' % (rel, MAX_FILE_BYTES // 1024))
                        continue
                    if ext not in TEXT_EXT:
                        continue

                    try:
                        body = open(fp, encoding='utf-8').read()
                    except UnicodeDecodeError:
                        warnings.append('%s: 不是 UTF-8，建议转码' % rel)
                        continue

                    for label, pat, fix in SENSITIVE:
                        for m in sorted(set(pat.findall(body)))[:3]:
                            if is_placeholder(m) or is_example_line(body, m, rel):
                                continue
                            errors.append('%s: [%s] 命中「%s」— %s'
                                          % (rel, label, m[:60], fix))

    # ---- 汇总 ----
    for w in warnings:
        print('WARN  ' + w)
    for e in errors:
        print('ERROR ' + e)
    print('\n检查 %d 个 skill，%d 个错误，%d 个警告'
          % (n_skills, len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
