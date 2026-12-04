# -*- coding: utf-8 -*-
"""
gwlib.py — GB/T 9704-2012《党政机关公文格式》核心库

设计原则：
1. 纯 OOXML 层读写，不依赖 COM、不打开界面，因此无 WPS 的机器也能跑。
2. 版式锁定靠「固定行距 + 文档网格 + 字符单位缩进」，而非依赖字体存在。
   字体缺失时字形回退，但行高、每页行数、缩进宽度不变 —— 这是「不跑版」的根据。
3. 每条检查规则都带 GB/T 9704-2012 条款号与依据等级：
   A = 标准原文明确；B = 由原文换算/推算；C = 行业惯例，标准未明文。
"""
import re

from docx import Document
from docx.oxml.ns import qn

# ---------------------------------------------------------------- 常量

SIZE = {'初号': 42.0, '小初': 36.0, '一号': 26.0, '小一': 24.0, '二号': 22.0,
        '小二': 18.0, '三号': 16.0, '小三': 15.0, '四号': 14.0,
        '小四': 12.0, '五号': 10.5, '小五': 9.0}

# 国标字体名（写进 OOXML，本机没装也不改名）
F_TITLE = '方正小标宋简体'   # 标题、发文机关标志（7.3.1 / 7.2.4）
F_BODY = '仿宋_GB2312'      # 正文、发文字号、主送机关、附注、版记
F_H1 = '黑体'                # 第一层序数 / 份号 / 密级 / 紧急程度 / 附件二字
F_H2 = '楷体_GB2312'        # 第二层序数 / 签发人姓名
F_PAGE = '宋体'              # 页码
F_LATIN = 'Times New Roman'  # 数字与西文

# 缺字体时的回退链（写入 fontTable.xml 的 altName）
FONT_ALT = {
    '方正小标宋简体': ['FZXiaoBiaoSong-B05S', 'FZXBSJW--GB1-0', '宋体'],
    '仿宋_GB2312': ['FangSong_GB2312', 'FangSong', '仿宋', '宋体'],
    '楷体_GB2312': ['KaiTi_GB2312', 'KaiTi', '楷体', '宋体'],
    '黑体': ['SimHei', 'Microsoft YaHei'],
    '宋体': ['SimSun'],
    'Times New Roman': ['Times New Roman'],
}

# 各要素的合规字体集合（含常见等价写法，避免误报）
OK_FONTS = {
    'title': {'方正小标宋简体', '方正小标宋_GBK', '小标宋', 'FZXiaoBiaoSong-B05S',
              'FZXBSJW--GB1-0', '方正小标宋体', '宋体', 'SimSun'},
    'body': {'仿宋_GB2312', '仿宋', 'FangSong', 'FangSong_GB2312', 'FZFSJW--GB1-0'},
    'h1': {'黑体', 'SimHei', 'Microsoft YaHei'},
    'h2': {'楷体_GB2312', '楷体', 'KaiTi', 'KaiTi_GB2312'},
}

# 版心与页边距（5.2.1，单位 mm）
PAGE_TOP = 37.0
PAGE_BOTTOM = 35.0
PAGE_LEFT = 28.0
PAGE_RIGHT = 26.0
BANXIN_W = 156.0
BANXIN_H = 225.0

LINE_PT = 28.0          # 正文固定行距（22 行 × 28pt = 616pt ≤ 225mm）
LINES_PER_PAGE = 22
FOOTER_MM = 28.0        # 页码一字线距下页边 = 35 - 7（7.5 条）

# 结构层次序数（7.3.3）：一、 （一） 1. （1）
RE_L1 = re.compile(r'^([一二三四五六七八九十百]+)、')
RE_L2 = re.compile(r'^（([一二三四五六七八九十百]+)）')
RE_L2_HALF = re.compile(r'^\(([一二三四五六七八九十百]+)\)')
RE_L3 = re.compile(r'^(\d+)[.．]')
RE_L3_BAD = re.compile(r'^(\d+)、')
RE_L4 = re.compile(r'^[（(](\d+)[）)]')

RE_DATE = re.compile(r'^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日$')
RE_DATE_CN = re.compile(r'^[〇零一二三四五六七八九]{4}年[一二三四五六七八九十]{1,3}月'
                        r'[一二三四五六七八九十]{1,3}日$')
# 发文字号：机关代字 + 括号年份 + 第? + 顺序号 + 号；括号允许六角/方/圆，中间可有空格
RE_FWZH = re.compile(r'^(\S*?)\s*[〔\[［(（]\s*(\d{4})\s*[〕\]］)）]\s*第?\s*(\d+)\s*号$')
RE_FENHAO = re.compile(r'^\d{6}$')
RE_MIJI = re.compile(r'^(绝密|机密|秘密)(★.*)?$')
RE_JINJI = re.compile(r'^(特急|加急|特提)$')
RE_ATTACH = re.compile(r'^附件\s*[:：]')
# 发文机关署名：以机关通用后缀结尾，且整体不含句读（排除正文短句）
RE_SHUMING = re.compile(
    r'^[\u4e00-\u9fa5（）()·\s×Xx＊*]{4,28}'
    r'(政府|办公室|委员会|管理局|局|厅|部|院|委|办|中心|公司|集团|学校|大学|医院|'
    r'银行|署|会|社|所|站|队)$')
RE_SENTENCE_PUNCT = re.compile(r'[。；，、！？：:,;]')

# 标题断行的坏断点：以此结尾或起头会割裂词意
BAD_EDGE = set('的和与及或并就对于在为以从把被将对把使让')

CN_NUM = '一二三四五六七八九十'


# ---------------------------------------------------------------- 段落快照

class Para(object):
    """段落快照：把散落的 OOXML 属性摊平成可比较字段，供检查使用。"""

    __slots__ = ('idx', 'el', 'text', 'align', 'ea', 'ascii_font', 'size',
                 'bold', 'color', 'line_rule', 'line_pt', 'before', 'after',
                 'fl_chars', 'left_chars', 'right_chars', 'style',
                 'has_br', 'role', 'para')

    def __init__(self, idx, el, para=None):
        self.idx = idx
        self.el = el
        self.para = para          # python-docx Paragraph（可写），供 fix 使用
        self.has_br = any(r.find(qn('w:br')) is not None
                          for r in el.findall(qn('w:r')))
        self.text = ''.join(t.text or '' for t in el.iter(qn('w:t')))
        self.style = None
        self.align = None
        self.ea = None
        self.ascii_font = None
        self.size = None
        self.bold = False
        self.color = None
        self.line_rule = None
        self.line_pt = None
        self.before = None
        self.after = None
        self.fl_chars = 0.0
        self.left_chars = 0.0
        self.right_chars = 0.0
        self.role = 'unknown'

    def __repr__(self):
        return '<P%d %s %r>' % (self.idx, self.role, self.text[:20])

    @property
    def is_empty(self):
        return self.text.replace('\u3000', ' ').strip() == ''

    @property
    def stripped(self):
        """去首尾空白与全角空格，用于模式匹配。"""
        return self.text.replace('\u3000', ' ').strip()

    @property
    def runs(self):
        return self.para.runs if self.para is not None else []


def _write(node_parent, tag, attr, val):
    from docx.oxml import OxmlElement
    node = node_parent.find(qn(tag))
    if node is None:
        node = OxmlElement(tag)
        node_parent.append(node)
    node.set(qn(attr), val)
    return node


def _read_style(pPr_el, styles, sid):
    """沿 basedOn 链取样式里定义的属性。"""
    out = {'ea': None, 'ascii': None}
    depth = 0
    while sid and depth < 10:
        st = styles.get(sid)
        if st is None:
            break
        rPr = st.find(qn('w:rPr'))
        if rPr is not None:
            rf = rPr.find(qn('w:rFonts'))
            if rf is not None:
                out['ea'] = out['ea'] or rf.get(qn('w:eastAsia'))
                out['ascii'] = out['ascii'] or rf.get(qn('w:ascii'))
        nxt = st.find(qn('w:basedOn'))
        sid = nxt.get(qn('w:val')) if nxt is not None else None
        depth += 1
    return out


def _resolve_font(para_el, styles):
    """按 run → 段落 rPr → 样式链 → docDefaults 解析有效字体、字号、颜色、加粗。"""
    ea = ascii_font = size = color = None
    bold = False

    def take(rPr):
        nonlocal ea, ascii_font, size, color, bold
        if rPr is None:
            return
        rf = rPr.find(qn('w:rFonts'))
        if rf is not None:
            if ea is None:
                ea = rf.get(qn('w:eastAsia')) or rf.get(qn('w:ascii'))
            if ascii_font is None:
                ascii_font = rf.get(qn('w:ascii')) or rf.get(qn('w:hAnsi'))
        if size is None:
            sz = rPr.find(qn('w:sz'))
            if sz is not None and sz.get(qn('w:val')):
                try:
                    size = float(sz.get(qn('w:val'))) / 2.0
                except ValueError:
                    pass
        if color is None:
            c = rPr.find(qn('w:color'))
            if c is not None:
                color = c.get(qn('w:val'))
        if not bold:
            b = rPr.find(qn('w:b'))
            if b is not None and b.get(qn('w:val')) not in ('0', 'false'):
                bold = True

    for r in para_el.findall(qn('w:r')):
        take(r.find(qn('w:rPr')))

    pPr = para_el.find(qn('w:pPr'))
    if pPr is not None:
        take(pPr.find(qn('w:rPr')))
        ps = pPr.find(qn('w:pStyle'))
        if ps is not None and (ea is None or size is None):
            st = _read_style(pPr, styles, ps.get(qn('w:val')))
            ea = ea or st['ea']
            ascii_font = ascii_font or st['ascii']
    if ea is None or size is None:
        take(styles.get('__docdefaults__'))
    return ea, ascii_font, size, color, bold


def _ind(pPr):
    """读缩进，优先字符单位（1/100 字符），退化到绝对 twips 按三号字宽折算。"""
    out = {'fl': 0.0, 'left': 0.0, 'right': 0.0}
    if pPr is None:
        return out
    ind = pPr.find(qn('w:ind'))
    if ind is None:
        return out

    def num(attr, chars_attr, unit):
        v = ind.get(qn(chars_attr))
        if v:
            try:
                return float(v) / 100.0
            except ValueError:
                pass
        v = ind.get(qn(attr))
        if v:
            try:
                return float(v) / unit
            except ValueError:
                pass
        return 0.0

    out['fl'] = num('w:firstLine', 'w:firstLineChars', 320.0)
    out['left'] = num('w:left', 'w:leftChars', 320.0)
    out['right'] = num('w:right', 'w:rightChars', 320.0)
    if ind.get(qn('w:hanging')) or ind.get(qn('w:hangingChars')):
        out['fl'] = -(num('w:hanging', 'w:hangingChars', 320.0))
    return out


def load(path):
    """打开文档，返回 (Document, [Para], styles)。"""
    doc = Document(path)
    styles = {}
    styles_el = doc.styles.element
    for st in styles_el.findall(qn('w:style')):
        sid = st.get(qn('w:styleId'))
        if sid:
            styles[sid] = st
    dd = styles_el.find(qn('w:docDefaults'))
    if dd is not None:
        rd = dd.find(qn('w:rPrDefault'))
        if rd is not None:
            styles['__docdefaults__'] = rd.find(qn('w:rPr'))

    paras = []
    for i, pp in enumerate(doc.paragraphs):
        el = pp._element
        p = Para(i, el, pp)
        pPr = el.find(qn('w:pPr'))
        if pPr is not None:
            jc = pPr.find(qn('w:jc'))
            if jc is not None:
                p.align = jc.get(qn('w:val'))
            sp = pPr.find(qn('w:spacing'))
            if sp is not None:
                p.line_rule = sp.get(qn('w:lineRule'))
                if sp.get(qn('w:line')):
                    try:
                        p.line_pt = float(sp.get(qn('w:line'))) / 20.0
                    except ValueError:
                        pass
                for key in ('before', 'after'):
                    v = sp.get(qn('w:' + key))
                    if v:
                        try:
                            setattr(p, key, float(v) / 20.0)
                        except ValueError:
                            pass
            ps = pPr.find(qn('w:pStyle'))
            if ps is not None:
                p.style = ps.get(qn('w:val'))
        ind = _ind(pPr)
        p.fl_chars, p.left_chars, p.right_chars = ind['fl'], ind['left'], ind['right']
        p.ea, p.ascii_font, p.size, p.color, p.bold = _resolve_font(el, styles)
        paras.append(p)
    return doc, paras, styles


# ---------------------------------------------------------------- 角色识别

def classify(paras):
    """按版头 → 主体 → 版记的语序给每段打角色。

    识别不确定时留 unknown，不硬猜（避免把正文误当标题去改字号）。
    """
    # 1) 找最后一个成文日期候选（须在疑似正文之后）
    date_cand = None
    for p in paras:
        t = p.stripped
        if (RE_DATE.match(t) or RE_DATE_CN.match(t)) and len(t) <= 24:
            date_cand = p.idx

    # 2) 版记起点：成文日期之后，除圆括号附注外，其余非空段均属版记
    #    （7.1：主体止于末页首条分隔线，其下即版记；日期后只剩附注与版记）
    tail_start = None
    if date_cand is not None:
        for p in paras:
            if p.idx <= date_cand or p.is_empty:
                continue
            t = p.stripped
            if re.match(r'^[（(].+[）)]$', t):
                continue          # 7.3.6 附注，仍属主体
            tail_start = p.idx
            break

    seen_title = False
    seen_body = False
    seen_zhusong = False
    date_done = False

    for p in paras:
        t = p.stripped
        if p.is_empty:
            p.role = 'blank'
            continue

        # --- 版记
        if tail_start is not None and p.idx >= tail_start:
            if t.startswith(('抄送', '主送')):
                p.role = 'chaosong'
            elif '印发' in t:
                p.role = 'yinfa'
            else:
                p.role = 'banji'
            continue
        # --- 版头要素（顺序即 7.2.1→7.2.6）
        if RE_FENHAO.match(t) and not seen_body:
            p.role = 'fenhao'
            continue
        if RE_MIJI.match(t) and not seen_body:
            p.role = 'miji'
            continue
        if RE_JINJI.match(t) and not seen_body:
            p.role = 'jinji'
            continue
        if t.startswith('签发人') and '：' in t:
            p.role = 'qianfa'
            continue
        if not seen_body and RE_FWZH.match(t):
            p.role = 'fawenzihao'
            continue
        if not seen_body and re.search(r'文件$', t) and (p.size or 0) >= 22:
            p.role = 'fawenjiguan'
            continue

        # --- 标题：首个居中的大字段落
        if not seen_title and (p.size or 0) >= 18 and p.align in ('center', 'both', None):
            p.role = 'title'
            seen_title = True
            continue

        # --- 主送机关：标题后首个以全角冒号收尾的短段
        if seen_title and not seen_zhusong and not seen_body:
            if (t.endswith('：') or t.endswith(':')) and len(t) <= 80:
                p.role = 'zhusong'
                seen_zhusong = True
                seen_body = True
                continue

        # --- 成文日期（须先于署名判断，否则右对齐的日期会被误判为署名）
        if seen_body and (RE_DATE.match(t) or RE_DATE_CN.match(t)) and len(t) <= 24:
            p.role = 'chengwen_date'
            date_done = True
            continue

        # --- 附件说明
        if seen_body and RE_ATTACH.match(t):
            p.role = 'fujian_shuoming'
            continue

        # --- 署名：位于成文日期之前、短、以机关后缀结尾（不依赖右对齐，
        #     因为不规范文件常把署名做成居中）
        if RE_SHUMING.match(t) and not RE_SENTENCE_PUNCT.search(t) and len(t) <= 30:
            # 仅当后面紧跟着成文日期时才认定为署名，避免误吃正文
            nxt = next((q for q in paras if q.idx > p.idx and not q.is_empty), None)
            if nxt is not None and (RE_DATE.match(nxt.stripped) or
                                    RE_DATE_CN.match(nxt.stripped)):
                p.role = 'shuming'
                continue

        # --- 署名（右对齐兜底）
        if seen_body and p.align in ('right', 'end') and len(t) <= 30 \
                and not t.endswith(('。', '，', '；', '：')):
            p.role = 'shuming'
            continue

        # --- 附注：成文日期下一行的圆括号内容
        if date_done and re.match(r'^[（(].+[）)]$', t):
            p.role = 'fuzhu'
            continue

        if seen_title:
            p.role = 'body'
            seen_body = True
            continue

        p.role = 'unknown'

    # 版头大红字：位于标题之前、字号 ≥26
    for p in paras:
        if p.role == 'unknown' and (p.size or 0) >= 26:
            p.role = 'fawenjiguan'
    return paras


def body_paras(paras):
    return [p for p in paras if p.role == 'body' and not p.is_empty]


def last_body_idx(paras):
    idx = None
    for p in paras:
        if p.role == 'body' and not p.is_empty:
            idx = p.idx
    return idx


def serial_level(text):
    """返回 (level, match)；非序数返回 (0, None)。"""
    for lv, rx in ((1, RE_L1), (2, RE_L2), (3, RE_L3), (4, RE_L4)):
        m = rx.match(text)
        if m:
            return lv, m
    m = RE_L2_HALF.match(text)
    if m:
        return 2, m
    m = RE_L3_BAD.match(text)
    if m:
        return 3, m
    return 0, None


def cn_to_int(s):
    digits = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
              '六': 6, '七': 7, '八': 8, '九': 9}
    if not s:
        return 0
    if s == '十':
        return 10
    if '十' in s:
        a, _, b = s.partition('十')
        return digits.get(a, 1) * 10 + digits.get(b, 0)
    return digits.get(s, 0)
