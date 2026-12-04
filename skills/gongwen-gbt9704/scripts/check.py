# -*- coding: utf-8 -*-
"""
check.py — 公文格式体检（GB/T 9704-2012）

用法：
    python check.py <文件.docx> [--json]

每条结论都带条款号与依据等级：
    A 标准原文明确 / B 由原文换算 / C 行业通行惯例（标准未明文）
退出码：0 = 无 error；1 = 存在 error
"""
import json
import os
import re
import sys

import gwlib as G

# (code, 名称, 条款, 等级)
RULES = [
    ('GW-01', '页边距与版心尺寸', '5.2.1', 'A'),
    ('GW-02', '正文字体与字号', '5.2.2', 'A'),
    ('GW-03', '每面行数与每行字数', '5.2.3', 'B'),
    ('GW-04', '文字颜色', '5.2.4', 'A'),
    ('GW-05', '正文行距', '5.2.3', 'C'),
    ('GW-06', '段前段后间距', '7.3.3', 'C'),
    ('GW-07', '纸张幅面', '5.1', 'A'),
    ('GW-10', '标题字体字号', '7.3.1', 'A'),
    ('GW-11', '标题居中与颜色', '7.3.1', 'A'),
    ('GW-12', '标题断行与排列形状', '7.3.1', 'B'),
    ('GW-13', '标题末尾标点', '7.3.1', 'C'),
    ('GW-20', '主送机关顶格与全角冒号', '7.3.2', 'A'),
    ('GW-21', '正文首行缩进二字', '7.3.3', 'A'),
    ('GW-22', '结构层次序数与字体', '7.3.3', 'A'),
    ('GW-23', '首页必须显示正文', '7.3.3', 'A'),
    ('GW-30', '附件说明编排', '7.3.4', 'A'),
    ('GW-40', '署名与成文日期位置', '7.3.5.1', 'A'),
    ('GW-41', '成文日期数字写法', '7.3.5.4', 'A'),
    ('GW-42', '落款与正文之间空行', '7.3.5.1', 'B'),
    ('GW-43', '附注编排', '7.3.6', 'A'),
    ('GW-50', '发文字号写法', '7.2.5', 'A'),
    ('GW-51', '份号', '7.2.1', 'A'),
    ('GW-52', '密级与紧急程度字体', '7.2.2/7.2.3', 'A'),
    ('GW-60', '页码字体与格式', '7.5', 'A'),
    ('GW-61', '页码奇偶页位置', '7.5', 'A'),
    ('GW-62', '页码距下页边距离', '7.5', 'B'),
    ('GW-70', '版记字体与空字', '7.4.2/7.4.3', 'A'),
    ('GW-71', '版记分隔线', '7.4.1', 'A'),
    ('GW-80', '字体安装情况', '5.2.2', 'C'),
]
RULE_MAP = {r[0]: r for r in RULES}

# 常见中文字体（用于「缺字体不跑版」提示，仅作信息，不判错）
COMMON_FONTS = {'宋体', 'SimSun', '黑体', 'SimHei', '楷体', 'KaiTi', '仿宋',
                'FangSong', '微软雅黑', 'Microsoft YaHei', '等线', 'DengXian',
                '方正小标宋简体', '仿宋_GB2312', '楷体_GB2312', 'Times New Roman'}


class Finding(object):
    def __init__(self, code, level, msg, para=None, expected=None, actual=None):
        rule = RULE_MAP.get(code, (code, '', '', ''))
        self.code = code
        self.name = rule[1]
        self.clause = rule[2]
        self.grade = rule[3]
        self.level = level          # error / warn / info
        self.msg = msg
        self.para = para
        self.expected = expected
        self.actual = actual

    def to_dict(self):
        return {'code': self.code, 'level': self.level, 'name': self.name,
                'clause': ('GB/T 9704-2012 ' + self.clause) if self.clause else '',
                'grade': self.grade, 'para': self.para, 'msg': self.msg,
                'expected': self.expected, 'actual': self.actual}


def mm(v):
    return None if v is None else round(v.mm, 1)


def pt(v):
    return None if v is None else round(v.pt, 1)


# ---------------------------------------------------------------- 页面

def check_page(doc, F):
    for si, sec in enumerate(doc.sections):
        tag = '' if si == 0 else '（第%d节）' % (si + 1)
        pw, ph = mm(sec.page_width), mm(sec.page_height)
        top, bot = mm(sec.top_margin), mm(sec.bottom_margin)
        left, right = mm(sec.left_margin), mm(sec.right_margin)

        if pw is not None and ph is not None and (abs(pw - 210) > 1 or abs(ph - 297) > 1):
            F.append(Finding('GW-07', 'error',
                             '纸张不是 A4%s，实测 %.1f×%.1f mm' % (tag, pw, ph),
                             expected='210×297 mm',
                             actual='%.1f×%.1f mm' % (pw, ph)))

        exp = (('上', 37.0, top), ('下', 35.0, bot),
               ('左', 28.0, left), ('右', 26.0, right))
        bad = [(k, e, a) for k, e, a in exp if a is None or abs(a - e) > 1.0]
        if bad:
            F.append(Finding('GW-01', 'error',
                             '页边距不符%s：%s' % (tag, '；'.join(
                                 '%s %.1fmm（应 %.0fmm）' % (k, a, e) if a is not None
                                 else '%s 未设置（应 %.0fmm）' % (k, e)
                                 for k, e, a in bad)),
                             expected='上37 下35 左28 右26 mm',
                             actual='上%s 下%s 左%s 右%s' % (
                                 top, bot, left, right)))

        if None not in (pw, ph, top, bot, left, right):
            bw, bh = pw - left - right, ph - top - bot
            if abs(bw - 156.0) > 1.5 or abs(bh - 225.0) > 2.0:
                F.append(Finding('GW-01', 'warn',
                                 '版心尺寸 %.1f×%.1f mm，标准为 156×225 mm%s'
                                 % (bw, bh, tag),
                                 expected='156×225 mm',
                                 actual='%.1f×%.1f mm' % (bw, bh)))


# ---------------------------------------------------------------- 正文

def check_body(doc, paras, F):
    body = G.body_paras(paras)
    if not body:
        F.append(Finding('GW-21', 'warn', '未识别到正文段落，字体/缩进/行距检查跳过'))
        return

    bad_font, bad_size = [], []
    for p in body:
        lv, _ = G.serial_level(p.stripped)
        want = {1: G.F_H1, 2: G.F_H2}.get(lv, G.F_BODY)
        ok = G.OK_FONTS['h1' if lv == 1 else ('h2' if lv == 2 else 'body')]
        if p.ea and p.ea not in ok:
            bad_font.append((p, want))
        if p.size and abs(p.size - 16.0) > 0.6:
            bad_size.append((p, 16.0))

    if bad_font:
        p, want = bad_font[0]
        F.append(Finding('GW-02', 'error',
                         '正文中文字体不符，共 %d 处；如第%d段「%s」为「%s」，应「%s」'
                         % (len(bad_font), p.idx, p.stripped[:16], p.ea, want),
                         para=p.idx, expected=want, actual=p.ea))
    if bad_size:
        p, want = bad_size[0]
        F.append(Finding('GW-02', 'error',
                         '正文字号不符，共 %d 处；如第%d段为 %g 磅，应为三号 16 磅'
                         % (len(bad_size), p.idx, p.size),
                         para=p.idx, expected='三号 16pt', actual='%gpt' % p.size))

    # 行距：标准 5.2.3 只约束行数，未规定固定值 → 判 C 级
    bad_line = [p for p in body
                if p.line_rule != 'exact' or p.line_pt is None
                or abs(p.line_pt - G.LINE_PT) > 0.6]
    if bad_line:
        p = bad_line[0]
        cur = ('固定值 %.1f 磅' % p.line_pt) if p.line_pt else (p.line_rule or '未设置')
        F.append(Finding('GW-05', 'warn',
                         '正文行距应为固定值 28 磅，共 %d 处不符；如第%d段为 %s'
                         % (len(bad_line), p.idx, cur),
                         para=p.idx, expected='固定值 28 磅', actual=cur))

    # 每面行数：由版心高与行距推算（B 级换算）
    sec = doc.sections[0]
    bh = (sec.page_height.mm if sec.page_height else 297.0) - \
         (sec.top_margin.mm if sec.top_margin else 37.0) - \
         (sec.bottom_margin.mm if sec.bottom_margin else 35.0)
    lines = bh / (G.LINE_PT / 72.0 * 25.4)
    if lines < 21.5:
        F.append(Finding('GW-03', 'warn',
                         '按当前版心高与 28 磅行距只能排 %.1f 行，标准为每面 22 行' % lines,
                         expected='22 行/面', actual='%.1f 行/面' % lines))

    bad_sp = [p for p in body
              if (p.before or 0) > 0.5 or (p.after or 0) > 0.5]
    if bad_sp:
        p = bad_sp[0]
        F.append(Finding('GW-06', 'warn',
                         '段前/段后间距应为 0，共 %d 处；如第%d段为 %g / %g 磅'
                         % (len(bad_sp), p.idx, p.before or 0, p.after or 0),
                         para=p.idx, expected='0 / 0 磅',
                         actual='%g / %g' % (p.before or 0, p.after or 0)))

    bad_ind = [p for p in body
               if abs(p.fl_chars - 2.0) > 0.15 or abs(p.left_chars) > 0.15]
    if bad_ind:
        p = bad_ind[0]
        F.append(Finding('GW-21', 'error',
                         '正文自然段应左空二字（首行缩进 2 字符），共 %d 处不符；'
                         '如第%d段首行缩进 %g 字符、左缩进 %g 字符'
                         % (len(bad_ind), p.idx, p.fl_chars, p.left_chars),
                         para=p.idx, expected='首行缩进 2 字符 / 左缩进 0',
                         actual='%g / %g 字符' % (p.fl_chars, p.left_chars)))

    bad_color = [p for p in body
                 if p.color and p.color.upper() not in ('000000', 'AUTO')]
    if bad_color:
        p = bad_color[0]
        F.append(Finding('GW-04', 'error',
                         '正文出现非黑色文字，共 %d 处；如第%d段为 #%s'
                         % (len(bad_color), p.idx, p.color),
                         para=p.idx, expected='黑色 #000000', actual='#%s' % p.color))


def check_serial(paras, F):
    """7.3.3：序数形式、层级递进、层次字体。"""
    seq = []
    for p in G.body_paras(paras):
        lv, _ = G.serial_level(p.stripped)
        if lv:
            seq.append((p, lv))

    forms = []
    for p, lv in seq:
        t = p.stripped
        if G.RE_L2_HALF.match(t):
            forms.append((p, '第二层应写全角括号「（一）」，实为半角「(一)」'))
        elif G.RE_L3_BAD.match(t):
            forms.append((p, '第三层应写「1.」加下脚点，实为「1、」'))
        elif re.match(r'^\d+\s+\S', t):
            forms.append((p, '第三层序号缺下脚点「.」'))
    if forms:
        p, why = forms[0]
        F.append(Finding('GW-22', 'error',
                         '结构层次序数写法有误，共 %d 处；第%d段「%s」—— %s'
                         % (len(forms), p.idx, p.stripped[:14], why),
                         para=p.idx, expected='（一） / 1. / （1）',
                         actual=p.stripped[:10]))

    max_seen = 0
    for p, lv in seq:
        if max_seen and lv > max_seen + 1:
            F.append(Finding('GW-22', 'warn',
                             '结构层次跳跃：第%d段「%s」为第%d层，此前最深仅第%d层'
                             % (p.idx, p.stripped[:14], lv, max_seen),
                             para=p.idx, expected='层级依次递进',
                             actual='第%d层接第%d层' % (max_seen, lv)))
            break
        max_seen = max(max_seen, lv)

    font_bad = []
    for p, lv in seq:
        if len(p.stripped) > 40:       # 长段是正文，不按层次标题校字体
            continue
        key = {1: 'h1', 2: 'h2'}.get(lv, 'body')
        if p.ea and p.ea not in G.OK_FONTS[key]:
            font_bad.append((p, lv, {1: G.F_H1, 2: G.F_H2}.get(lv, G.F_BODY)))
    if font_bad:
        p, lv, want = font_bad[0]
        F.append(Finding('GW-22', 'error',
                         '层次标题字体不符，共 %d 处；第%d层「%s」为「%s」，应「%s」'
                         % (len(font_bad), lv, p.stripped[:14], p.ea, want),
                         para=p.idx, expected='第%d层用 %s' % (lv, want),
                         actual=p.ea))


# ---------------------------------------------------------------- 标题

def title_lines(p):
    """切分标题显示行：优先手动换行，否则按字宽估算容量。"""
    if p.has_br:
        lines, cur = [], []
        for node in p.el.iter():
            if node.tag == G.qn('w:t') and node.text:
                cur.append(node.text)
            elif node.tag == G.qn('w:br'):
                if cur:
                    lines.append(''.join(cur))
                    cur = []
        if cur:
            lines.append(''.join(cur))
        lines = [l.strip() for l in lines if l.strip()]
        if lines:
            return lines
    t = p.stripped
    if not t:
        return []
    size = p.size or 22.0
    cap = max(int(G.BANXIN_W / (size / 72.0 * 25.4)), 6)
    return [t[i:i + cap] for i in range(0, len(t), cap)]


def check_title(paras, F):
    titles = [p for p in paras if p.role == 'title']
    if not titles:
        F.append(Finding('GW-10', 'warn', '未识别到公文标题，标题相关检查跳过'))
        return
    t = titles[0]

    if t.size and abs(t.size - 22.0) > 0.6:
        F.append(Finding('GW-10', 'error',
                         '标题为 %g 磅，标准为 2 号（22 磅）' % t.size,
                         para=t.idx, expected='二号 22pt', actual='%gpt' % t.size))
    if t.ea and t.ea not in G.OK_FONTS['title']:
        F.append(Finding('GW-10', 'error',
                         '标题字体为「%s」，标准推荐小标宋体' % t.ea,
                         para=t.idx, expected='方正小标宋简体', actual=t.ea))
    if t.align not in ('center', None):
        F.append(Finding('GW-11', 'error',
                         '标题未居中（对齐方式 %s）' % t.align,
                         para=t.idx, expected='居中', actual=t.align))
    if t.color and t.color.upper() not in ('000000', 'AUTO'):
        F.append(Finding('GW-11', 'error',
                         '标题为彩色字 #%s，7.3.1 未设例外，应按 5.2.4 用黑色' % t.color,
                         para=t.idx, expected='黑色 #000000', actual='#%s' % t.color))
    if t.stripped and t.stripped[-1] in '。，、；：':
        F.append(Finding('GW-13', 'warn',
                         '标题末尾加了标点「%s」' % t.stripped[-1],
                         para=t.idx, expected='无句末标点', actual=t.stripped[-1]))

    lines = title_lines(t)
    if len(lines) >= 2:
        probs = []
        for i, ln in enumerate(lines[:-1]):
            if ln and ln[-1] in G.BAD_EDGE:
                probs.append('第%d行以「%s」结尾，割裂词意' % (i + 1, ln[-1]))
            nxt = lines[i + 1]
            if nxt and nxt[0] in G.BAD_EDGE:
                probs.append('第%d行以「%s」起头，割裂词意' % (i + 2, nxt[0]))
            if nxt and nxt[0] in '，。、；：）》」':
                probs.append('第%d行以标点「%s」起头' % (i + 2, nxt[0]))
        lens = [len(l) for l in lines]
        if min(lens) <= 4 and max(lens) >= 2 * min(lens) and len(lines) <= 4:
            probs.append('各行长短悬殊（%s 字），未成梯形或菱形'
                         % '/'.join(str(n) for n in lens))
        if probs:
            F.append(Finding('GW-12', 'warn',
                             '标题断行不佳：%s' % '；'.join(probs[:2]),
                             para=t.idx, expected='词意完整、排列对称，梯形或菱形',
                             actual=' ／ '.join(lines)))


# ---------------------------------------------------------------- 主送/附件/落款

def check_zhusong(paras, F):
    zs = [p for p in paras if p.role == 'zhusong']
    if not zs:
        return
    p = zs[0]
    if not p.stripped.endswith('：'):
        F.append(Finding('GW-20', 'error',
                         '主送机关末尾未用全角冒号「：」',
                         para=p.idx, expected='全角冒号', actual=p.stripped[-1:]))
    if abs(p.fl_chars) > 0.15 or abs(p.left_chars) > 0.15:
        F.append(Finding('GW-20', 'error',
                         '主送机关应居左顶格，当前首行缩进 %g / 左缩进 %g 字符'
                         % (p.fl_chars, p.left_chars),
                         para=p.idx, expected='顶格（缩进 0）',
                         actual='%g / %g' % (p.fl_chars, p.left_chars)))


def check_attach(paras, F):
    for p in paras:
        if p.role != 'fujian_shuoming':
            continue
        t = p.stripped
        if not re.match(r'^附件[:：]', t):
            F.append(Finding('GW-30', 'warn',
                             '附件说明「%s」缺全角冒号' % t[:16],
                             para=p.idx, expected='附件：1. ×××', actual=t[:16]))
        if abs(p.fl_chars - 2.0) > 0.15:
            F.append(Finding('GW-30', 'warn',
                             '附件说明应左空二字，当前 %g 字符' % p.fl_chars,
                             para=p.idx, expected='左空二字', actual='%g' % p.fl_chars))
        if t and t[-1] in '。，；：':
            F.append(Finding('GW-30', 'warn',
                             '附件名称后不加标点，实为「%s」' % t[-1],
                             para=p.idx, expected='无标点', actual=t[-1]))
        break


def check_sign(paras, F):
    dates = [p for p in paras if p.role == 'chengwen_date']
    if not dates:
        F.append(Finding('GW-41', 'warn', '未识别到成文日期，落款检查跳过'))
        return
    d = dates[-1]
    t = d.stripped

    if G.RE_DATE_CN.match(t):
        F.append(Finding('GW-41', 'error',
                         '成文日期用汉字数字「%s」，应用阿拉伯数字' % t,
                         para=d.idx, expected='2025年6月1日', actual=t))
    elif not G.RE_DATE.match(t):
        F.append(Finding('GW-41', 'warn',
                         '成文日期格式不规范：「%s」' % t,
                         para=d.idx, expected='2025年6月1日', actual=t))
    else:
        raw_m = re.search(r'年\s*(\d+)', t).group(1)
        raw_d = re.search(r'月\s*(\d+)', t).group(1)
        if len(raw_m) > 1 and raw_m.startswith('0') or \
                len(raw_d) > 1 and raw_d.startswith('0'):
            F.append(Finding('GW-41', 'error',
                             '成文日期编了虚位「%s」，月、日不编虚位' % t,
                             para=d.idx, expected='2025年6月1日', actual=t))

    if d.align not in ('right', 'end'):
        F.append(Finding('GW-40', 'error',
                         '成文日期未右对齐（当前 %s）' % (d.align or '未设置'),
                         para=d.idx, expected='右对齐 → 右空四字',
                         actual=d.align or '未设置'))
    elif abs(d.right_chars - 4.0) > 0.15 and abs(d.left_chars) < 3.5:
        F.append(Finding('GW-40', 'warn',
                         '成文日期右空 %g 字符、左空 %g 字符；加盖印章时应右空四字'
                         % (d.right_chars, d.left_chars),
                         para=d.idx, expected='右空四字',
                         actual='右 %g / 左 %g' % (d.right_chars, d.left_chars)))

    lb = G.last_body_idx(paras)
    if lb is not None:
        gap = sum(1 for p in paras if lb < p.idx < d.idx and p.is_empty)
        if gap == 0:
            F.append(Finding('GW-42', 'warn',
                             '正文末尾与成文日期之间无空行，印章无处加盖',
                             para=d.idx,
                             expected='正文下空一行以上（7.3.5.1 印章顶端距正文一行之内）',
                             actual='0 行'))


def check_fuzhu(paras, F):
    for p in paras:
        if p.role != 'fuzhu':
            continue
        if abs(p.fl_chars - 2.0) > 0.15:
            F.append(Finding('GW-43', 'warn',
                             '附注应居左空二字，当前 %g 字符' % p.fl_chars,
                             para=p.idx, expected='左空二字', actual='%g' % p.fl_chars))


# ---------------------------------------------------------------- 版头

def check_hongtou(paras, F):
    for p in paras:
        t = p.stripped
        if p.role == 'fenhao' and len(t) != 6:
            F.append(Finding('GW-51', 'warn',
                             '份号「%s」应为 6 位阿拉伯数字，实为 %d 位' % (t, len(t)),
                             para=p.idx, expected='6 位', actual='%d 位' % len(t)))
        if p.role in ('miji', 'jinji') and p.ea and p.ea not in G.OK_FONTS['h1']:
            F.append(Finding('GW-52', 'warn',
                             '「%s」应用 3 号黑体，实为「%s」' % (t, p.ea),
                             para=p.idx, expected='黑体 三号', actual=p.ea))

    for p in paras:
        if p.role != 'fawenzihao':
            continue
        t = p.stripped
        m = G.RE_FWZH.match(t)
        probs = []
        if re.search(r'[\[［]', t) or re.search(r'[\]］]', t):
            probs.append('年份应用六角括号「〔〕」，实为方括号')
        elif re.search(r'[（(]\s*\d{4}\s*[）)]', t):
            probs.append('年份应用六角括号「〔〕」，实为圆括号')
        if '第' in t:
            probs.append('顺序号不加「第」字')
        if m and m.group(3).startswith('0') and len(m.group(3)) > 1:
            probs.append('顺序号编了虚位「%s」，应写作 %d'
                         % (m.group(3), int(m.group(3))))
        if not t.endswith('号'):
            probs.append('顺序号后应加「号」字')
        if probs:
            F.append(Finding('GW-50', 'error',
                             '发文字号「%s」：%s' % (t, '；'.join(probs)),
                             para=p.idx, expected='×××〔2025〕1号', actual=t))
        break


# ---------------------------------------------------------------- 页码

def check_page_number(doc, F):
    for sec in doc.sections:
        try:
            foot_xml = sec.footer._element.xml
        except Exception:
            foot_xml = ''
        if 'PAGE' not in foot_xml:
            F.append(Finding('GW-60', 'error', '页脚中没有页码域（PAGE field）'))
            continue

        try:
            even_xml = sec.even_page_footer._element.xml
        except Exception:
            even_xml = ''
        settings = doc.settings.element
        eo = settings.find(G.qn('w:evenAndOddHeaders'))
        has_eo = eo is not None and eo.get(G.qn('w:val')) not in ('0', 'false')
        if 'PAGE' not in even_xml or not has_eo:
            F.append(Finding('GW-61', 'warn',
                             '未启用「奇偶页不同」页脚，双页码无法居左空一字'))

        fd = sec.footer_distance
        if fd is not None and abs(fd.mm - G.FOOTER_MM) > 1.5:
            F.append(Finding('GW-62', 'warn',
                             '页脚距边界 %.1f mm，页码一字线应距下页边 28 mm' % fd.mm,
                             expected='28 mm', actual='%.1f mm' % fd.mm))

        if '宋体' not in foot_xml:
            F.append(Finding('GW-60', 'warn',
                             '页码未使用宋体（标准 7.5 要求 4 号半角宋体）'))
        if 'w:sz w:val="28"' not in foot_xml:
            F.append(Finding('GW-60', 'warn',
                             '页码字号可能不是 4 号（14 磅）'))
        if '—' not in foot_xml and '-' not in foot_xml:
            F.append(Finding('GW-60', 'warn',
                             '页码两侧缺一字线（应为 — 1 — 形式）'))


# ---------------------------------------------------------------- 版记

def check_banji(paras, F):
    bj = [p for p in paras if p.role in ('chaosong', 'yinfa', 'banji')]
    if not bj:
        return
    bad = [p for p in bj if p.size and abs(p.size - 14.0) > 0.6]
    if bad:
        p = bad[0]
        F.append(Finding('GW-70', 'warn',
                         '版记应为 4 号（14 磅），第%d段为 %g 磅' % (p.idx, p.size),
                         para=p.idx, expected='四号 14pt', actual='%gpt' % p.size))
    badf = [p for p in bj if p.ea and p.ea not in G.OK_FONTS['body']]
    if badf:
        p = badf[0]
        F.append(Finding('GW-70', 'warn',
                         '版记应为仿宋体，第%d段为「%s」' % (p.idx, p.ea),
                         para=p.idx, expected='仿宋_GB2312', actual=p.ea))
    for p in bj:
        if p.stripped.startswith(('抄送', '主送')) and abs(p.left_chars - 1.0) > 0.2:
            F.append(Finding('GW-70', 'warn',
                             '版记「%s…」应左右各空一字，当前左缩进 %g 字符'
                             % (p.stripped[:6], p.left_chars),
                             para=p.idx, expected='左空一字', actual='%g' % p.left_chars))
            break


def check_banji_lines(paras, F):
    bj = [p for p in paras if p.role in ('chaosong', 'yinfa', 'banji')]
    if not bj:
        return
    has = False
    for p in bj:
        pPr = p.el.find(G.qn('w:pPr'))
        if pPr is not None and pPr.find(G.qn('w:pBdr')) is not None:
            has = True
            break
    if not has:
        F.append(Finding('GW-71', 'warn',
                         '版记缺分隔线（首条与末条应为粗线 0.35mm）'))


# ---------------------------------------------------------------- 字体可用性

def check_font_avail(paras, F):
    used = set()
    for p in paras:
        if p.ea:
            used.add(p.ea)
    minor = [f for f in used if f not in COMMON_FONTS]
    if minor:
        F.append(Finding('GW-80', 'info',
                         '文件使用了非常见字体：%s。若本机未安装，字形会回退，'
                         '但字号与行距已锁定，版面不跑' % '、'.join(sorted(minor))))


# ---------------------------------------------------------------- 主流程

def run(path):
    doc, paras, _ = G.load(path)
    G.classify(paras)
    F = []
    check_page(doc, F)
    check_hongtou(paras, F)
    check_title(paras, F)
    check_zhusong(paras, F)
    check_body(doc, paras, F)
    check_serial(paras, F)
    check_attach(paras, F)
    check_sign(paras, F)
    check_fuzhu(paras, F)
    check_page_number(doc, F)
    check_banji(paras, F)
    check_banji_lines(paras, F)
    check_font_avail(paras, F)
    return F, paras


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    as_json = '--json' in sys.argv
    if not args:
        print('用法: python check.py <文件.docx> [--json]')
        return 2
    path = args[0]
    if not os.path.exists(path):
        print('文件不存在: %s' % path)
        return 2
    if os.path.splitext(path)[1].lower() not in ('.docx', '.docm', '.dotx'):
        print('只支持 .docx 格式。收到：%s' % os.path.splitext(path)[1])
        print('若是 .doc / .wps，请先用 fix.py 转换，或在本机 WPS 中「另存为 .docx」。')
        return 2

    try:
        F, _ = run(path)
    except Exception as e:
        print('无法解析该文件：%s' % e)
        print('可能原因：不是有效的 .docx（可能是改了扩展名的 .doc），或文件已加密/损坏。')
        return 2
    errs = [f for f in F if f.level == 'error']
    warns = [f for f in F if f.level == 'warn']
    infos = [f for f in F if f.level == 'info']

    if as_json:
        print(json.dumps({'file': os.path.basename(path),
                          'pass': not errs,
                          'summary': {'error': len(errs), 'warn': len(warns),
                                      'info': len(infos)},
                          'findings': [f.to_dict() for f in F]},
                         ensure_ascii=False, indent=2))
    else:
        print('公文格式体检 · GB/T 9704-2012')
        print('文件：%s' % os.path.basename(path))
        print('结论：%s（硬伤 %d / 待核 %d / 提示 %d）'
              % ('合格' if not errs else '不合格', len(errs), len(warns), len(infos)))
        print('─' * 74)
        for group, label in ((errs, '【硬伤】必须改'), (warns, '【待核】建议改'),
                             (infos, '【提示】无需改')):
            if not group:
                continue
            print(label)
            for f in group:
                print('  %s［%s］%s' % (f.code, f.grade, f.msg))
                print('        └ 依据 GB/T 9704-2012 %s「%s」' % (f.clause, f.name))
                if f.expected:
                    print('        └ 应为 %s ｜ 实为 %s' % (f.expected, f.actual or '—'))
            print('')
        print('─' * 74)
        print('依据等级：A 标准原文明确 · B 由原文换算 · C 行业惯例（标准未明文）')
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main())
