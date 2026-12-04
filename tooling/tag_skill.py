# -*- coding: utf-8 -*-
"""给 SKILL.md 的 frontmatter 注入/更新 category 与 tags。

为什么要有这个脚本：
  category 必须和所在目录名一致，靠手写早晚会漂。脚本按目录路径推导 category，
  人只需要维护 tags，少一个出错点。

用法：
  python tooling/tag_skill.py <skill-dir> --tags qt,cpp,qmake
  python tooling/tag_skill.py --all          # 按 taxonomy.json 批量打标
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, 'skills')
CATEGORIES = ('dev', 'ai', 'work', 'design', 'life', 'manage')


def split_frontmatter(text):
    """返回 (frontmatter_lines, body)。没有 frontmatter 返回 (None, text)。"""
    if not text.startswith('---'):
        return None, text
    parts = text.split('---', 2)
    if len(parts) < 3:
        return None, text
    fm = parts[1].strip('\n').split('\n')
    body = parts[2]
    return fm, body


def set_field(fm_lines, key, value):
    """在 frontmatter 里设置 key: value；沿用已有行格式，不做全量重排。"""
    pat = re.compile(r'^%s:\s*' % re.escape(key))
    out, done = [], False
    for line in fm_lines:
        if pat.match(line):
            if not done:
                out.append('%s: %s' % (key, value))
                done = True
            # 重复的旧行丢弃
        else:
            out.append(line)
    if not done:
        # 插到 name 之后，保持 frontmatter 常见的顺序
        idx = next((i for i, l in enumerate(out) if l.startswith('name:')), -1)
        out.insert(idx + 1 if idx >= 0 else 0, '%s: %s' % (key, value))
    return out


def category_of(path):
    """从路径推导类别：skills/<category>/<skill>/SKILL.md"""
    rel = os.path.relpath(path, SKILLS).replace('\\', '/')
    parts = rel.split('/')
    if len(parts) < 3:
        return None
    return parts[0]


def tag_one(skill_dir, tags):
    p = os.path.join(SKILLS, skill_dir, 'SKILL.md')
    if not os.path.isfile(p):
        print('跳过（无 SKILL.md）: %s' % skill_dir)
        return False
    cat = category_of(p)
    if cat not in CATEGORIES:
        print('! 无法从路径推导类别: %s（期望 skills/<category>/<name>/）' % p)
        return False

    text = open(p, encoding='utf-8').read()
    fm, body = split_frontmatter(text)
    if fm is None:
        print('! 没有 frontmatter: %s' % p)
        return False

    fm = set_field(fm, 'category', cat)
    if tags:
        fm = set_field(fm, 'tags', ','.join(tags))

    new = '---\n%s\n---%s' % ('\n'.join(fm), body)
    if new != text:
        open(p, 'w', encoding='utf-8', newline='').write(new)
        print('已更新 %-42s category=%s tags=%s' % (skill_dir, cat, ','.join(tags) or '-'))
    else:
        print('无变化 %-42s category=%s' % (skill_dir, cat))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('skill_dir', nargs='?', help='相对 skills/ 的路径，如 dev/qmake-pro-diagnose')
    ap.add_argument('--tags', default='', help='逗号分隔的标签')
    ap.add_argument('--all', action='store_true', help='按 taxonomy.json 批量打标')
    args = ap.parse_args()

    if args.all:
        tax_path = os.path.join(ROOT, 'tooling', 'taxonomy.json')
        tax = json.load(open(tax_path, encoding='utf-8'))
        n = 0
        for cat, items in tax.items():
            for name, tags in items.items():
                if tag_one('%s/%s' % (cat, name), tags):
                    n += 1
        print('\n共处理 %d 个' % n)
        return

    if not args.skill_dir:
        ap.error('需要 skill_dir 或 --all')
    tags = [t.strip() for t in args.tags.split(',') if t.strip()]
    tag_one(args.skill_dir, tags)


if __name__ == '__main__':
    sys.exit(main())
