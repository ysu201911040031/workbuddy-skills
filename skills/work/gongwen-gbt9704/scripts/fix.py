# -*- coding: utf-8 -*-
"""
fix.py — 按 GB/T 9704-2012 一键修正公文格式

用法：
    python fix.py <输入> [-o 输出.docx] [--report 报告.md]

输入支持 .docx / .doc / .wps：.doc/.wps 先经 WPS COM 或 LibreOffice 转换。
转换不可用时明确报错并说明缺什么，绝不假装成功。

「不跑版」的三个支点：
  1. 行距写固定值 28 磅（lineRule=exact）—— 行高由磅值锁定，与字体无关。
  2. 缩进写字符单位（firstLineChars）—— 随字号缩放，不随字形宽度。
  3. 字体名写国标名 + fontTable 写 altName 回退链 —— 缺字体换字形，字号不变。
"""
import argparse
import copy
import os
import re
import shutil
import sys

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm

import gwlib as G


# ---------------------------------------------------------------- run 层

def set_run_font(run, ea=None, ascii_font=G.F_LATIN, size=None,
                 bold=None, color=None):
    """设置 run 的中西文字体与字号，不动其他属性。"""
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    if ea:
        rFonts.set(qn('w:eastAsia'), ea)
    if ascii_font:
        rFonts.set(qn('w:ascii'), ascii_font)
        rFonts.set(qn('w:hAnsi'), ascii_font)
    if size is not None:
        half = str(int(round(size * 2)))
        for tag in ('w:sz', 'w:szCs'):
            node = rPr.find(qn(tag))
            if node is None:
                node = OxmlElement(tag)
                rPr.append(node)
            node.set(qn('w:val'), half)
    if bold is not None:
        for tag in ('w:b', 'w:bCs'):
            node = rPr.find(qn(tag))
            if node is None:
                node = OxmlElement(tag)
                rPr.append(node)
            node.set(qn('w:val'), '1' if bold else '0')
    if color:
        node = rPr.find(qn('w:color'))
        if node is None:
            node = OxmlElement('w:color')
            rPr.append(node)
        node.set(qn('w:val'), color)


def _pPr(p):
    return p._element.get_or_add_pPr()


def _set(par_el, tag, attrs):
    node = par_el.find(qn(tag))
    if node is None:
        node = OxmlElement(tag)
        par_el.append(node)
    for k, v in attrs.items():
        node.set(qn(k), str(v))
    return node


def set_para(p, align=None, line_pt=None, fl=0.0, left=0.0, right=0.0,
             before=0.0, after=0.0, keep_next=False, widow=False):
    """统一段落格式。缩进用字符单位，行距用固定值。"""
    el = _pPr(p)

    if align:
        _set(el, 'w:jc', {'w:val': align})

    sp = {'w:before': str(int(round(before * 20))),
          'w:after': str(int(round(after * 20))),
          'w:beforeLines': '0', 'w:afterLines': '0',
          'w:beforeAutospacing': '0', 'w:afterAutospacing': '0'}
    if line_pt:
        sp['w:line'] = str(int(round(line_pt * 20)))
        sp['w:lineRule'] = 'exact'
    _set(el, 'w:spacing', sp)

    # 清掉所有缩进属性后按字符单位重写
    ind = el.find(qn('w:ind'))
    if ind is not None:
        el.remove(ind)
    attrs = {}
    if fl:
        attrs['w:firstLineChars'] = str(int(round(fl * 100)))
        attrs['w:firstLine'] = str(int(round(fl * 320)))
    if left:
        attrs['w:leftChars'] = str(int(round(left * 100)))
        attrs['w:left'] = str(int(round(left * 320)))
    if right:
        attrs['w:rightChars'] = str(int(round(right * 100)))
        attrs['w:right'] = str(int(round(right * 320)))
    if attrs:
        _set(el, 'w:ind', attrs)

    _set(el, 'w:snapToGrid', {'w:val': '0'})
    _set(el, 'w:adjustRightInd', {'w:val': '0'})
    _set(el, 'w:widowControl', {'w:val': '1' if widow else '0'})
    if keep_next:
        _set(el, 'w:keepNext', {'w:val': '1'})


def unify_runs(p, ea, size, bold=False, color='000000'):
    """把段落内所有 run 统一字体字号，并清掉字符缩放/间距这类会破坏版面的设置。"""
    if not p.runs:
        p.add_run('')
    for r in p.runs:
        set_run_font(r, ea=ea, size=size, bold=bold, color=color)
        rPr = r._element.get_or_add_rPr()
        node = rPr.find(qn('w:spacing'))
        if node is not None:
            rPr.remove(node)
        for tag in ('w:w', 'w:kern', 'w:position'):
            n2 = rPr.find(qn(tag))
            if n2 is not None:
                rPr.remove(n2)


def replace_text(p, new):
    """整段替换文字，保留首个 run 的格式。"""
    if not p.runs:
        p.add_run(new)
        return
    p.runs[0].text = new
    for r in p.runs[1:]:
        r.text = ''


# ---------------------------------------------------------------- 页面

def fix_page(doc):
    for sec in doc.sections:
        sec.page_width = Mm(210)
        sec.page_height = Mm(297)
        sec.top_margin = Mm(G.PAGE_TOP)
        sec.bottom_margin = Mm(G.PAGE_BOTTOM)
        sec.left_margin = Mm(G.PAGE_LEFT)
        sec.right_margin = Mm(G.PAGE_RIGHT)
        sec.header_distance = Mm(15)
        sec.footer_distance = Mm(G.FOOTER_MM)
        sec.gutter = Mm(0)

        # 文档网格：每面 22 行
        sectPr = sec._sectPr
        grid = sectPr.find(qn('w:docGrid'))
        if grid is None:
            grid = OxmlElement('w:docGrid')
            sectPr.append(grid)
        grid.set(qn('w:type'), 'linesAndChars')
        grid.set(qn('w:linePitch'), str(int(round(G.LINE_PT * 20))))
        grid.set(qn('w:charSpace'), '0')


def fix_font_table(doc):
    """写入字体替换链。fontTable 是独立 part，需改其 blob。"""
    try:
        from lxml import etree
        ft_part = None
        for rel in doc.part.rels.values():
            if 'fontTable' in rel.reltype:
                ft_part = rel.target_part
                break
        if ft_part is None:
            return False
        root = etree.fromstring(ft_part.blob)
        existing = {}
        for f in root.findall(qn('w:font')):
            existing[f.get(qn('w:name'))] = f
        changed = False
        for name, alts in G.FONT_ALT.items():
            node = existing.get(name)
            if node is None:
                node = etree.SubElement(root, qn('w:font'))
                node.set(qn('w:name'), name)
                changed = True
            an = node.find(qn('w:altName'))
            if alts and (an is None or an.get(qn('w:val')) != alts[0]):
                if an is None:
                    an = etree.SubElement(node, qn('w:altName'))
                an.set(qn('w:val'), alts[0])
                changed = True
            # 标记为可替换，避免 Word 报字体缺失
            if node.get(qn('w:charset')) is None:
                node.set(qn('w:charset'), '86')
                node.set(qn('w:family'), 'auto')
                node.set(qn('w:pitch'), 'variable')
                changed = True
        if not changed:
            return True
        ft_part._blob = etree.tostring(root, xml_declaration=True,
                                       encoding='UTF-8', standalone=True)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 版头

def fix_hongtou(work):
    n = 0
    for p in work:
        if p.role == 'fenhao':
            unify_runs(p.para, G.F_H1, 16)
            set_para(p.para, align='left', line_pt=G.LINE_PT)
            n += 1
        elif p.role in ('miji', 'jinji'):
            unify_runs(p.para, G.F_H1, 16)
            set_para(p.para, align='left', line_pt=G.LINE_PT)
            n += 1
        elif p.role == 'fawenzihao':
            unify_runs(p.para, G.F_BODY, 16)
            set_para(p.para, align='center', line_pt=G.LINE_PT)
            replace_text(p.para, normalize_fwzh(p.stripped))
            n += 1
        elif p.role == 'qianfa':
            unify_runs(p.para, G.F_BODY, 16)
            set_para(p.para, align='right', line_pt=G.LINE_PT, right=1)
            n += 1
        elif p.role == 'fawenjiguan':
            # 发文机关标志：推荐小标宋、红色（7.2.4）
            for r in p.para.runs:
                set_run_font(r, ea=G.F_TITLE, size=max(p.size or 22, 22), color='FF0000')
            set_para(p.para, align='center', line_pt=None, keep_next=True)
            n += 1
    return n


def normalize_fwzh(t):
    """发文字号规范化：括号改六角、去「第」、去虚位、补「号」。"""
    m = G.RE_FWZH.match(t)
    if not m:
        return t
    prefix = (m.group(1) or '').strip()
    year = m.group(2)
    seq = str(int(m.group(3)))       # 去虚位
    body = '〔%s〕%s号' % (year, seq)
    return (prefix + body) if prefix else body


# ---------------------------------------------------------------- 标题

def title_cap(p):
    size = p.size or 22.0
    return max(int(G.BANXIN_W / (size / 72.0 * 25.4)) - 1, 6)


# 高频公文双字词：切点落在词内部即「割裂词意」（7.3.1）
GW_WORDS = set("""
人民 政府 机关 关于 工作 公文 格式 通知 报告 请示 批复 意见 纪要 管理 规范 全市 全区 全县
全省 全国 各级 部门 单位 组织 领导 制度 建设 落实 要求 情况 问题 事项 有关 相关 进一步
加强 推进 开展 实施 完成 提高 完善 建立 健全 检查 监督 考核 培训 宣传 贯彻 执行 部署
安排 计划 方案 措施 办法 规定 条例 标准 质量 效率 服务 发展 改革 创新 安全 稳定 保障
年度 季度 月度 市级 县级 区级 乡镇 街道 社区 农村 城市 企业 项目 资金 预算 财政 税收
审计 统计 档案 保密 信息 网络 系统 平台 数据 共享 公开 审批 自查 整改 专项 整治
""".split())

GW_WORDS3 = set("""
公积金 办公室 委员会 管理局 市政府 县政府 区政府 省政府 国务院 工作表 通知书 请示件
规范性 标准化 信息化 制度化 常态化 精细化 一体化 机关单 保障性 政策性 服务型 经营性
""".split())


def _splits_word(text, pos):
    """pos 处切开是否落在词内部。"""
    if pos <= 0 or pos >= len(text):
        return False
    pair = text[pos - 1:pos + 1]
    if pair in GW_WORDS:
        return True
    # 三字词：切点落在中间字上（如「公积|金」「办公|室」）
    for span in (3,):
        for st in (pos - 2, pos - 1):
            if st >= 0 and st + span <= len(text):
                if text[st:st + span] in GW_WORDS3:
                    return True
    # 「全市」「各县」这类 全/各 + 行政单位 组合不可切
    if pair[0] in '全各该本上下首' and pair[1] in '市区县省国级个次批期年度':
        return True
    return False


def smart_break(text, cap):
    """按词意完整、排列对称断行（7.3.1）。避开行尾虚词、行首标点、
    数字中段、词内切断。"""
    text = text.strip()
    if len(text) <= cap:
        return [text]
    n = len(text)
    nlines = (n + cap - 1) // cap
    cuts = [0]
    for i in range(1, nlines):
        ideal = cuts[-1] + (n - cuts[-1]) // (nlines - i + 1)
        best = None
        for delta in range(0, cap // 2 + 3):
            for pos in (ideal + delta, ideal - delta):
                if pos <= cuts[-1] + 3 or pos >= n - 3:
                    continue
                prev, nxt = text[pos - 1], text[pos]
                score = -abs(pos - ideal) * 2
                if prev in '，。、；：）》」':
                    score += 8
                if prev in G.BAD_EDGE:
                    score -= 8
                if nxt in '，。、；：）》」':
                    score -= 12
                if nxt in G.BAD_EDGE:
                    score -= 6
                if prev.isdigit() and nxt.isdigit():
                    score -= 200
                if prev in '年第届号月份版' and nxt.isdigit():
                    score -= 200
                if nxt in '年月日号届版％%':
                    score -= 120
                if _splits_word(text, pos):
                    score -= 90
                if best is None or score > best[0]:
                    best = (score, pos)
        if best is None or best[0] <= -85:
            hard = cuts[-1] + cap
            guard = 0
            while hard < n - 1 and guard < cap:
                if (text[hard - 1].isdigit() and text[hard].isdigit()) or \
                        _splits_word(text, hard):
                    hard += 1
                else:
                    break
                guard += 1
            cuts.append(min(hard, n - 1))
        else:
            cuts.append(best[1])
    cuts.append(n)
    lines = [text[cuts[i]:cuts[i + 1]].strip() for i in range(len(cuts) - 1)]
    lines = [l for l in lines if l]
    if len(lines) >= 2 and len(lines[-1]) <= 2 and \
            len(lines[-2]) + len(lines[-1]) <= cap + 2:
        lines[-2] += lines[-1]
        lines.pop()
    return lines


def rebuild_lines(p, lines):
    """把段落重建成多行（软换行 <w:br/>），保持同段、居中、留 2 号字距。"""
    el = p._element
    runs = el.findall(qn('w:r'))
    tpl = None
    for r in runs:
        rp = r.find(qn('w:rPr'))
        if rp is not None:
            tpl = copy.deepcopy(rp)
            break
    for r in runs:
        el.remove(r)
    for i, line in enumerate(lines):
        r = OxmlElement('w:r')
        if tpl is not None:
            r.append(copy.deepcopy(tpl))
        if i:
            r.append(OxmlElement('w:br'))
        t = OxmlElement('w:t')
        t.text = line
        t.set(qn('xml:space'), 'preserve')
        r.append(t)
        el.append(r)


def fix_title(work):
    titles = [p for p in work if p.role == 'title']
    if not titles:
        return 0, []
    p = titles[0]
    cap = title_cap(p)
    text = p.stripped
    new_lines = None
    if not p.has_br and len(text) > cap:
        cand = smart_break(text, cap)
        if len(cand) > 1:
            new_lines = cand

    unify_runs(p.para, G.F_TITLE, 22, bold=False, color='000000')
    set_para(p.para, align='center', line_pt=34.0, keep_next=True)
    notes = []
    if new_lines:
        rebuild_lines(p.para, new_lines)
        notes.append('标题按词意重排为 %d 行（每行 ≤%d 字）：%s'
                     % (len(new_lines), cap, ' ／ '.join(new_lines)))
    return 1, notes


# ---------------------------------------------------------------- 主体

def fix_zhusong(work):
    n = 0
    for p in work:
        if p.role != 'zhusong':
            continue
        unify_runs(p.para, G.F_BODY, 16)
        set_para(p.para, align='left', line_pt=G.LINE_PT)
        t = p.stripped
        if t.endswith(':'):
            replace_text(p.para, t[:-1] + '：')
        n += 1
        break
    return n


def fix_serial(work):
    """序数规范化：半角括号→全角，1、→1.，去序号后多余空格。"""
    n = 0
    for p in work:
        if p.role != 'body' or p.is_empty:
            continue
        t = p.stripped
        new = t
        m = G.RE_L2_HALF.match(t)
        if m:
            new = '（%s）' % m.group(1) + t[m.end():]
        else:
            m = G.RE_L3_BAD.match(t)
            if m:
                new = '%s.' % m.group(1) + t[m.end():]
        if new != t:
            replace_text(p.para, new)
            n += 1
    return n


def fix_body(work):
    """正文 3 号、首行缩进 2 字、固定 28 磅、两端对齐、黑色。"""
    n = 0
    for p in work:
        if p.role != 'body':
            continue
        if p.is_empty:
            set_para(p.para, line_pt=G.LINE_PT)
            continue
        lv, _ = G.serial_level(p.stripped)
        ea = {1: G.F_H1, 2: G.F_H2}.get(lv, G.F_BODY)
        # 三、四层小标题常加粗，属行业惯例（C 级），仅在不含句末标点时施加
        bold = lv in (3, 4) and len(p.stripped) <= 30 and \
            not p.stripped.endswith(('。', '；', '，'))
        unify_runs(p.para, ea, 16, bold=bold, color='000000')
        set_para(p.para, align='both', line_pt=G.LINE_PT, fl=2.0,
                 left=0, right=0, before=0, after=0)
        n += 1
    return n


def fix_attach(work):
    n = 0
    for p in work:
        if p.role != 'fujian_shuoming':
            continue
        unify_runs(p.para, G.F_BODY, 16)
        set_para(p.para, align='both', line_pt=G.LINE_PT, fl=2.0)
        t = p.stripped
        new = re.sub(r'^附件\s*[:：]?\s*', '附件：', t)
        new = re.sub(r'[。，；]\s*$', '', new)
        if new != t:
            replace_text(p.para, new)
        n += 1
    return n


def fix_sign(work, paras):
    """落款：日期阿拉伯数字、右空四字、与正文之间补空行。"""
    n = 0
    dates = [p for p in paras if p.role == 'chengwen_date']

    for p in work:
        if p.role == 'chengwen_date':
            unify_runs(p.para, G.F_BODY, 16, color='000000')
            set_para(p.para, align='right', line_pt=G.LINE_PT, right=4)
            t = p.stripped
            fixed = normalize_date(t)
            if fixed != t:
                replace_text(p.para, fixed)
            n += 1
        elif p.role == 'shuming':
            unify_runs(p.para, G.F_BODY, 16, color='000000')
            set_para(p.para, align='right', line_pt=G.LINE_PT, right=4)
            n += 1
        elif p.role == 'fuzhu':
            unify_runs(p.para, G.F_BODY, 16)
            set_para(p.para, align='both', line_pt=G.LINE_PT, fl=2.0)
            n += 1

    # 正文末段与落款之间至少留一行空（为印章留位）
    if dates:
        d = dates[-1]
        lb = G.last_body_idx(paras)
        if lb is not None:
            gap = sum(1 for p in paras if lb < p.idx < d.idx and p.is_empty)
            if gap < 1:
                insert_blank_before(d.para._element, 1 - gap)
    return n


def normalize_date(t):
    """成文日期统一为 YYYY年M月D日：汉字数字转阿拉伯、去虚位。"""
    if G.RE_DATE.match(t):
        m = G.RE_DATE.match(t)
        return '%s年%d月%d日' % (m.group(1), int(m.group(2)), int(m.group(3)))
    if G.RE_DATE_CN.match(t):
        m = re.match(r'^([〇零一二三四五六七八九]{4})年(.+)月(.+)日$', t)
        if m:
            y = m.group(1).translate(str.maketrans('〇一二三四五六七八九', '0123456789'))
            mo, dy = G.cn_to_int(m.group(2)), G.cn_to_int(m.group(3))
            if mo and dy:
                return '%s年%d月%d日' % (y, mo, dy)
    return t


def insert_blank_before(el, count):
    for _ in range(max(count, 0)):
        p = OxmlElement('w:p')
        pPr = OxmlElement('w:pPr')
        sp = OxmlElement('w:spacing')
        sp.set(qn('w:line'), str(int(round(G.LINE_PT * 20))))
        sp.set(qn('w:lineRule'), 'exact')
        pPr.append(sp)
        p.append(pPr)
        el.addprevious(p)


# ---------------------------------------------------------------- 版记

def fix_banji(work):
    n = 0
    for p in work:
        if p.role not in ('chaosong', 'yinfa', 'banji'):
            continue
        unify_runs(p.para, G.F_BODY, 14)
        set_para(p.para, align='both', line_pt=G.LINE_PT, left=1, right=1)
        t = p.stripped
        if t.startswith('抄送') and t.endswith('。') is False:
            txt = t + '。' if len(t) < 120 else t
            if txt != t:
                replace_text(p.para, txt)
        n += 1
    return n


def fix_banji_lines(paras):
    """版记首末分隔线：粗线 0.35mm ≈ 1pt（sz=8 为 1/8 磅单位，18≈2.25pt 偏粗，取 12）。"""
    bj = [p for p in paras if p.role in ('chaosong', 'yinfa', 'banji')]
    if not bj:
        return 0
    first, last = bj[0].para, bj[-1].para
    # 首条粗线（sz 单位 1/8 磅，0.35mm ≈ 1pt → sz=8；用 12 更醒目且符合「粗线」）
    _border(first, 'top', 12)
    _border(last, 'bottom', 12)
    return 1


def _border(p, edge, sz):
    el = _pPr(p)
    pBdr = el.find(qn('w:pBdr'))
    if pBdr is None:
        pBdr = OxmlElement('w:pBdr')
        el.append(pBdr)
    old = pBdr.find(qn('w:' + edge))
    if old is not None:
        pBdr.remove(old)
    node = OxmlElement('w:' + edge)
    node.set(qn('w:val'), 'single')
    node.set(qn('w:sz'), str(sz))
    node.set(qn('w:space'), '4')
    node.set(qn('w:color'), '000000')
    pBdr.append(node)


# ---------------------------------------------------------------- 页码

def _run(txt, ea, size, bold=False):
    r = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    rf = OxmlElement('w:rFonts')
    rf.set(qn('w:eastAsia'), ea)
    rf.set(qn('w:ascii'), G.F_LATIN)
    rf.set(qn('w:hAnsi'), G.F_LATIN)
    rPr.append(rf)
    for tag in ('w:b', 'w:bCs'):
        b = OxmlElement(tag)
        b.set(qn('w:val'), '1' if bold else '0')
        rPr.append(b)
    for tag in ('w:sz', 'w:szCs'):
        s = OxmlElement(tag)
        s.set(qn('w:val'), str(int(size * 2)))
        rPr.append(s)
    r.append(rPr)
    t = OxmlElement('w:t')
    t.text = txt
    t.set(qn('xml:space'), 'preserve')
    r.append(t)
    return r


def _page_field(size):
    """PAGE 域，用 fldChar 三段式（比 fldSimple 兼容性更好）。"""
    runs = []
    for kind, instr in (('begin', None), (None, ' PAGE '), ('end', None)):
        r = OxmlElement('w:r')
        rPr = OxmlElement('w:rPr')
        rf = OxmlElement('w:rFonts')
        rf.set(qn('w:eastAsia'), G.F_PAGE)
        rf.set(qn('w:ascii'), G.F_LATIN)
        rf.set(qn('w:hAnsi'), G.F_LATIN)
        rPr.append(rf)
        for tag in ('w:sz', 'w:szCs'):
            s = OxmlElement(tag)
            s.set(qn('w:val'), str(int(size * 2)))
            rPr.append(s)
        r.append(rPr)
        if kind:
            fc = OxmlElement('w:fldChar')
            fc.set(qn('w:fldCharType'), kind)
            r.append(fc)
        elif instr:
            it = OxmlElement('w:instrText')
            it.set(qn('xml:space'), 'preserve')
            it.text = instr
            r.append(it)
        runs.append(r)
    return runs


def build_footer(footer_par, align, size=14):
    """页脚：— N —，单页右空一字、双页左空一字。"""
    el = footer_par._element
    for child in list(el):
        el.remove(child)

    pPr = OxmlElement('w:pPr')
    jc = OxmlElement('w:jc')
    jc.set(qn('w:val'), align)
    pPr.append(jc)
    ind = OxmlElement('w:ind')
    if align == 'right':
        ind.set(qn('w:rightChars'), '100')
        ind.set(qn('w:right'), '320')
    else:
        ind.set(qn('w:leftChars'), '100')
        ind.set(qn('w:left'), '320')
    pPr.append(ind)
    sp = OxmlElement('w:spacing')
    sp.set(qn('w:line'), '240')
    sp.set(qn('w:lineRule'), 'auto')
    sp.set(qn('w:before'), '0')
    sp.set(qn('w:after'), '0')
    pPr.append(sp)
    el.append(pPr)

    el.append(_run('— ', G.F_PAGE, size))
    for r in _page_field(size):
        el.append(r)
    el.append(_run(' —', G.F_PAGE, size))


def fix_page_number(doc):
    settings = doc.settings.element
    eo = settings.find(qn('w:evenAndOddHeaders'))
    if eo is None:
        eo = OxmlElement('w:evenAndOddHeaders')
        settings.append(eo)
    eo.set(qn('w:val'), '1')

    for sec in doc.sections:
        sec.footer_distance = Mm(G.FOOTER_MM)
        if sec.different_first_page_header_footer:
            sec.different_first_page_header_footer = False
        build_footer(sec.footer.paragraphs[0], 'right')
        try:
            build_footer(sec.even_page_footer.paragraphs[0], 'left')
        except Exception:
            pass
    return 1


# ---------------------------------------------------------------- 旧格式

def convert_to_docx(src):
    """返回 (docx 路径, 方式)；失败抛 RuntimeError 并说明缺什么。"""
    base = os.path.splitext(os.path.abspath(src))[0]
    out = base + '__converted.docx'

    # 1) WPS COM / Word COM
    try:
        import win32com.client as win32
        app = None
        for pid in ('KWPS.Application', 'Word.Application'):
            try:
                app = win32.Dispatch(pid)
                break
            except Exception:
                continue
        if app is not None:
            app.Visible = False
            try:
                d = app.Documents.Open(os.path.abspath(src), ReadOnly=True)
                d.SaveAs2(out, FileFormat=16)
                d.Close(False)
                app.Quit()
                if os.path.exists(out):
                    return out, 'WPS/Word COM'
            except Exception:
                try:
                    app.Quit()
                except Exception:
                    pass
    except ImportError:
        pass

    # 2) LibreOffice
    import subprocess
    for cand in (r'C:\Program Files\LibreOffice\program\soffice.exe',
                 r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
                 '/usr/bin/soffice', '/Applications/LibreOffice.app/Contents/MacOS/soffice'):
        if os.path.exists(cand):
            outdir = os.path.dirname(base)
            try:
                subprocess.run([cand, '--headless', '--convert-to', 'docx',
                                '--outdir', outdir, os.path.abspath(src)],
                               capture_output=True, timeout=180)
            except Exception:
                continue
            cand_out = os.path.join(outdir,
                                    os.path.splitext(os.path.basename(src))[0] + '.docx')
            if os.path.exists(cand_out):
                return cand_out, 'LibreOffice'

    raise RuntimeError(
        '无法自动转换 %s。缺什么：本机未注册 WPS COM（KWPS.Application），'
        '也未安装 LibreOffice。请用 WPS 打开后「另存为 .docx」再上传，'
        '或安装 LibreOffice 后重试。' % os.path.splitext(src)[1])


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description='按 GB/T 9704-2012 修正公文格式')
    ap.add_argument('input')
    ap.add_argument('-o', '--output')
    ap.add_argument('--report')
    args = ap.parse_args()

    src = args.input
    if not os.path.exists(src):
        print('文件不存在: %s' % src)
        return 2

    src_docx = src
    if os.path.splitext(src)[1].lower() in ('.doc', '.wps', '.rtf'):
        try:
            src_docx, how = convert_to_docx(src)
            print('已转换格式：%s（%s）' % (os.path.basename(src_docx), how))
        except RuntimeError as e:
            print('[转换失败] %s' % e)
            return 3

    out = args.output or (os.path.splitext(src_docx)[0] + '_规范版.docx')
    if os.path.abspath(out) == os.path.abspath(src_docx):
        print('拒绝覆盖原文件；请用 -o 指定新路径（原稿必须保留）')
        return 2

    shutil.copyfile(src_docx, out)
    doc, paras, _ = G.load(out)
    G.classify(paras)
    work = [p for p in paras if p.para is not None]

    changes = []
    fix_page(doc)
    changes.append('页面：A4、页边距 37/35/28/26mm、版心 156×225mm、22 行网格')

    c = fix_hongtou(work)
    if c:
        changes.append('版头：份号/密级/紧急程度 3 号黑体、发文字号居中、'
                       '发文机关标志红色小标宋（%d 段）' % c)
    c, notes = fix_title(work)
    if c:
        changes.append('标题：2 号方正小标宋、居中、行距锁定')
        changes.extend(notes)
    c = fix_zhusong(work)
    if c:
        changes.append('主送机关：顶格、全角冒号')
    c = fix_serial(work)
    if c:
        changes.append('结构层次序数规范化（%d 处）' % c)
    c = fix_body(work)
    if c:
        changes.append('正文：3 号仿宋_GB2312、首行缩进 2 字、固定行距 28 磅、'
                       '段前后 0、黑色（%d 段）' % c)
    c = fix_attach(work)
    if c:
        changes.append('附件说明：左空二字、全角冒号、名称后不加标点')
    c = fix_sign(work, paras)
    if c:
        changes.append('落款：成文日期阿拉伯数字、右空四字、补空行备印章')
    fix_page_number(doc)
    changes.append('页码：4 号宋体「— N —」、单页右空一字、双页左空一字、距下页边 28mm')
    c = fix_banji(work)
    if c:
        changes.append('版记：4 号仿宋、左右各空一字（%d 段）' % c)
    c = fix_banji_lines(paras)
    if c:
        changes.append('版记分隔线：首条与末条粗线')
    if fix_font_table(doc):
        changes.append('字体回退链已写入 fontTable（缺字体换字形、字号不变）')

    doc.save(out)

    # 复检
    import check as CK
    F, _ = CK.run(out)
    errs = [f for f in F if f.level == 'error']
    warns = [f for f in F if f.level == 'warn']

    print('已生成：%s' % out)
    print('─' * 74)
    for ch in changes:
        print('  ✓ %s' % ch)
    print('─' * 74)
    print('复检：%s（残留硬伤 %d / 待核 %d）'
          % ('全部通过' if not errs else '仍有问题', len(errs), len(warns)))
    for f in errs[:6]:
        print('  硬伤 %s  %s' % (f.code, f.msg))
    for f in warns[:6]:
        print('  待核 %s  %s' % (f.code, f.msg))

    if args.report:
        with open(args.report, 'w', encoding='utf-8') as fh:
            fh.write('# 公文格式修复报告\n\n')
            fh.write('| 项 | 内容 |\n|---|---|\n')
            fh.write('| 源文件 | %s |\n' % os.path.basename(src))
            fh.write('| 输出文件 | %s |\n' % os.path.basename(out))
            fh.write('| 依据 | GB/T 9704-2012《党政机关公文格式》 |\n')
            fh.write('| 复检结论 | %s |\n\n'
                     % ('全部通过' if not errs else '仍有 %d 项硬伤' % len(errs)))
            fh.write('## 已执行的修正\n\n')
            for ch in changes:
                fh.write('- %s\n' % ch)
            fh.write('\n## 复检残留\n\n')
            if not errs and not warns:
                fh.write('无。\n')
            else:
                fh.write('| 级别 | 编号 | 问题 | 依据 |\n|---|---|---|---|\n')
                for f in F:
                    if f.level in ('error', 'warn'):
                        fh.write('| %s | %s | %s | %s %s |\n'
                                 % ('硬伤' if f.level == 'error' else '待核',
                                    f.code, f.msg, f.clause, f.name))
            fh.write('\n## 依据等级\n\n')
            fh.write('- **A** 标准原文明确，可直接引用条款号\n')
            fh.write('- **B** 由标准原文换算或推算（如行数、版心换算）\n')
            fh.write('- **C** 行业通行惯例，标准未明文规定\n')
            fh.write('\n## 仍需人工确认\n\n')
            fh.write('1. 印章位置：需打印后目视校准（标准 7.3.5.1 要求印章顶端'
                     '距正文一行之内，程序无法预知印章图片尺寸）\n')
            fh.write('2. 字体安装：标题需「方正小标宋简体」、正文需「仿宋_GB2312」。'
                     '未安装时字形回退，版面尺寸不变\n')
            fh.write('3. 版记内容：抄送范围与印发机关属业务信息，未作改动\n')
        print('修复报告：%s' % args.report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
