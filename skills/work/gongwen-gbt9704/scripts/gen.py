# -*- coding: utf-8 -*-
"""
gen.py — 从零生成 GB/T 9704-2012 标准版式公文

用法：
    python gen.py --type 通知 --title "关于开展××工作的通知" \
                  --org "××市人民政府办公室" --to "各县（市、区）人民政府" \
                  --date 2025-06-01 --body body.txt -o 通知.docx

    python gen.py --list          # 列出 15 种法定文种
    python gen.py --type 请示 --demo    # 生成该文种的示例件

正文来源：--body 指定 txt（一段一行，空行分段），或 --demo 用内置示例。
"""
import argparse
import os
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm

import gwlib as G
from fix import (set_para, set_run_font, build_footer, _border)

# 《党政机关公文处理工作条例》第八条 15 种法定文种
TYPES = [
    ('决议', '下行', '会议讨论通过的重大决策事项'),
    ('决定', '下行', '对重要事项作出决策和部署'),
    ('命令（令）', '下行', '公布行政法规和规章、宣布施行重大强制性措施'),
    ('公报', '下行', '公布重要决定或者重大事项'),
    ('公告', '下行', '向国内外宣布重要事项或者法定事项'),
    ('通告', '下行', '在一定范围内公布应当遵守或者周知的事项'),
    ('意见', '下行/上行', '对重要问题提出见解和处理办法'),
    ('通知', '下行', '发布、传达要求下级机关执行和有关单位周知或者执行的事项'),
    ('通报', '下行', '表彰先进、批评错误、传达重要精神和告知重要情况'),
    ('报告', '上行', '向上级机关汇报工作、反映情况、回复上级机关的询问'),
    ('请示', '上行', '向上级机关请求指示、批准'),
    ('批复', '下行', '答复下级机关请示事项'),
    ('议案', '上行', '各级人民政府按照法律程序向同级人大或其常委会提请审议事项'),
    ('函', '平行', '不相隶属机关之间商洽工作、询问和答复问题、请求批准和答复审批事项'),
    ('纪要', '下行', '记载会议主要情况和议定事项'),
]
TYPE_MAP = {t[0]: t for t in TYPES}
# 上行文须标注签发人（7.2.6「只有上行文才需注明签发人」）
UPWARD = {'报告', '请示', '议案', '意见'}

DEMO_BODY = {
    '通知': ['为深入贯彻落实上级关于规范公文处理工作的部署要求，进一步提高机关公文质量，'
             '经研究，现就有关事项通知如下。',
             '一、提高思想认识',
             '公文是机关履行职能的重要工具，格式规范直接影响机关形象和工作效率。'
             '各单位要充分认识公文规范化的重要意义，把格式规范作为公文办理的基础环节抓紧抓实。',
             '（一）明确责任分工',
             '各单位办公室（秘书科）为本单位公文格式审核的责任部门，负责发文前的格式把关。',
             '1.建立审核台账',
             '对每一份对外发文登记格式审核情况，做到有据可查。',
             '2.实行双人复核',
             '重要公文由两人分别审核，避免漏检。',
             '二、抓好整改落实',
             '各单位要对照本通知要求开展自查，发现问题及时纠正。'],
    '请示': ['为提升机关公文处理规范化水平，我单位拟开展公文格式专项整治工作。'
             '现将有关事项请示如下。',
             '一、工作必要性',
             '当前部分公文存在页边距不符、字体字号混用、落款位置偏差等问题，'
             '影响了公文的严肃性，亟需集中整治。',
             '二、拟采取措施',
             '（一）组织全员培训，重点讲解公文格式国家标准的具体要求。',
             '（二）建立发文前格式审核环节，未通过审核不得印发。',
             '三、请求事项',
             '妥否，请批示。'],
    '报告': ['按照上级部署，我单位于近期完成了公文格式规范化专项工作。现将有关情况报告如下。',
             '一、工作开展情况',
             '成立专项工作组，对近三年对外发文进行全面梳理，共核查公文一百二十份。',
             '二、发现的主要问题',
             '（一）页边距设置不规范，部分文件上下边距偏差超过五毫米。',
             '（二）正文行距不统一，影响每面行数。',
             '三、下一步打算',
             '建立常态化审核机制，将格式审核嵌入发文流程。'],
    '批复': ['你单位《关于申请开展公文格式专项整治的请示》收悉。经研究，现批复如下。',
             '一、同意你单位开展公文格式专项整治工作。',
             '二、整治工作要严格执行《党政机关公文格式》（GB/T 9704-2012），'
             '重点解决页边距、字体字号、行距、落款等易错环节。',
             '三、请于整治结束后一个月内将工作情况报我单位。'],
    '函': ['贵单位《关于商请协助开展公文格式培训的函》收悉。经研究，现复函如下。',
           '一、同意派员参加你单位组织的公文格式培训。',
           '二、我方参加人员为办公室两名同志，时间以贵单位安排为准。',
           '专此函复。'],
    '纪要': ['2025年6月1日，××同志主持召开公文格式规范化工作专题会议，'
             '研究部署公文格式整治工作。现将议定事项纪要如下。',
             '一、关于整治范围',
             '本次整治覆盖本单位全部对外发文，包括通知、报告、请示、批复、函等文种。',
             '二、关于时间安排',
             '自本纪要印发之日起至2025年8月底完成，分自查、整改、验收三个阶段推进。',
             '三、关于责任分工',
             '办公室牵头，各科室配合，每月通报进展。'],
}
DEFAULT_BODY = ['现将有关事项通知如下。',
                '一、总体要求',
                '各单位要高度重视，认真组织实施，确保各项要求落实到位。',
                '二、主要任务',
                '（一）梳理现有制度，查找薄弱环节。',
                '1.建立问题清单。',
                '2.逐项对账销号。',
                '三、组织保障',
                '加强统筹协调，明确专人负责。']


# ---------------------------------------------------------------- 构建

def add_right_tab(p, pos_twips=None):
    """在版心右边界加右对齐制表位，用于「印发机关…印发日期」同行两端对齐。

    版心宽 156mm ≈ 8845 twips；右空一字（14pt 字宽约 280 twips）留位。
    """
    if pos_twips is None:
        pos_twips = int(156 / 25.4 * 1440) - 280
    pPr = p._element.get_or_add_pPr()
    tabs = pPr.find(qn('w:tabs'))
    if tabs is None:
        tabs = OxmlElement('w:tabs')
        pPr.append(tabs)
    tab = OxmlElement('w:tab')
    tab.set(qn('w:val'), 'right')
    tab.set(qn('w:pos'), str(pos_twips))
    tabs.append(tab)


def add_par(doc, text='', ea=G.F_BODY, size=16, align=None, line_pt=G.LINE_PT,
            fl=0.0, left=0.0, right=0.0, bold=False, color='000000'):
    p = doc.add_paragraph()
    if text:
        r = p.add_run(text)
        set_run_font(r, ea=ea, size=size, bold=bold, color=color)
    set_para(p, align=align, line_pt=line_pt, fl=fl, left=left, right=right)
    return p


def add_red_line(doc):
    """红色分隔线（7.2.7：发文字号之下 4mm 处，与版心等宽）。"""
    p = doc.add_paragraph()
    set_para(p, align='left', line_pt=6.0)
    _border(p, 'bottom', 12)
    pPr = p._element.find(qn('w:pPr'))
    pBdr = pPr.find(qn('w:pBdr'))
    bottom = pBdr.find(qn('w:bottom'))
    bottom.set(qn('w:color'), 'FF0000')
    return p


def build(spec):
    """按 spec 字典生成文档，返回 Document。"""
    doc = Document()
    # 清掉模板自带空段
    for p in list(doc.paragraphs):
        p._element.getparent().remove(p._element)

    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin, sec.bottom_margin = Mm(G.PAGE_TOP), Mm(G.PAGE_BOTTOM)
    sec.left_margin, sec.right_margin = Mm(G.PAGE_LEFT), Mm(G.PAGE_RIGHT)
    sec.footer_distance = Mm(G.FOOTER_MM)
    sectPr = sec._sectPr
    grid = sectPr.find(qn('w:docGrid'))
    if grid is None:
        grid = OxmlElement('w:docGrid')
        sectPr.append(grid)
    grid.set(qn('w:type'), 'linesAndChars')
    grid.set(qn('w:linePitch'), str(int(round(G.LINE_PT * 20))))

    # --- 版头
    if spec.get('fenhao'):
        add_par(doc, spec['fenhao'], ea=G.F_H1, align='left')
    if spec.get('miji'):
        add_par(doc, spec['miji'], ea=G.F_H1, align='left')
    if spec.get('jinji'):
        add_par(doc, spec['jinji'], ea=G.F_H1, align='left')

    org = spec.get('org', '××市人民政府')
    # 发文机关标志：红色小标宋，上边缘至版心上边缘 35mm（7.2.4）
    # 空若干行以近似 35mm 位置
    for _ in range(2):
        add_par(doc, '', line_pt=G.LINE_PT)
    add_par(doc, org + '文件', ea=G.F_TITLE, size=30, align='center',
            line_pt=None, color='FF0000', bold=False)

    # 发文字号：发文机关标志下空二行（7.2.5）
    add_par(doc, '', line_pt=G.LINE_PT)
    add_par(doc, '', line_pt=G.LINE_PT)
    fwzh = spec.get('fwzh') or '%s〔%s〕1号' % (spec.get('daizi', '×政办发'),
                                               (spec.get('date') or '2025')[:4])
    if spec.get('type') in UPWARD and spec.get('signer'):
        # 上行文：发文字号居左空一字，签发人居右空一字，同一行
        p = doc.add_paragraph()
        r1 = p.add_run(fwzh)
        set_run_font(r1, ea=G.F_BODY, size=16)
        set_para(p, align='left', line_pt=G.LINE_PT, left=1)
        p2 = doc.add_paragraph()
        r2 = p2.add_run('签发人：%s' % spec['signer'])
        set_run_font(r2, ea=G.F_BODY, size=16)
        set_para(p2, align='right', line_pt=G.LINE_PT, right=1)
    else:
        add_par(doc, fwzh, ea=G.F_BODY, align='center')

    add_red_line(doc)

    # --- 主体
    # 标题：红色分隔线下空二行，2 号小标宋（7.3.1）
    add_par(doc, '', line_pt=G.LINE_PT)
    add_par(doc, '', line_pt=G.LINE_PT)
    title = spec.get('title', '关于××工作的通知')
    tp = doc.add_paragraph()
    tr = tp.add_run(title)
    set_run_font(tr, ea=G.F_TITLE, size=22)
    set_para(tp, align='center', line_pt=34.0, keep_next=True)

    # 主送机关：标题下空一行，居左顶格（7.3.2）
    add_par(doc, '', line_pt=G.LINE_PT)
    to = spec.get('to')
    if to:
        if not to.endswith('：'):
            to += '：'
        add_par(doc, to, align='left')

    # 正文（7.3.3）
    for line in spec.get('body', DEFAULT_BODY):
        if not line.strip():
            add_par(doc, '', line_pt=G.LINE_PT)
            continue
        lv, _ = G.serial_level(line)
        ea = {1: G.F_H1, 2: G.F_H2}.get(lv, G.F_BODY)
        add_par(doc, line, ea=ea, align='both', fl=2.0)

    # 附件说明（7.3.4）
    if spec.get('attach'):
        add_par(doc, '', line_pt=G.LINE_PT)
        add_par(doc, '附件：%s' % spec['attach'], align='both', fl=2.0)

    # 落款（7.3.5.1）：正文下空一行以上
    add_par(doc, '', line_pt=G.LINE_PT)
    add_par(doc, '', line_pt=G.LINE_PT)
    add_par(doc, spec.get('sign_org', org), align='right', right=4)
    date = spec.get('date') or '2025-06-01'
    y, m, d = [int(x) for x in date.replace('/', '-').split('-')]
    add_par(doc, '%d年%d月%d日' % (y, m, d), align='right', right=4)

    # 附注（7.3.6）
    if spec.get('note'):
        add_par(doc, '（%s）' % spec['note'], align='both', fl=2.0)

    # --- 版记（7.4）
    if spec.get('chaosong') or spec.get('yinfajiguan'):
        add_par(doc, '', line_pt=G.LINE_PT)
        cs = spec.get('chaosong')
        if cs:
            p = add_par(doc, '抄送：%s。' % cs, size=14, align='both',
                        left=1, right=1)
            _border(p, 'top', 12)
        yi = spec.get('yinfajiguan', org + '办公室')
        # 印发机关左空一字、印发日期右空一字：用制表位实现，不用全角空格堆砌
        p = doc.add_paragraph()
        r1 = p.add_run(yi)
        set_run_font(r1, ea=G.F_BODY, size=14)
        r2 = p.add_run('\t')
        set_run_font(r2, ea=G.F_BODY, size=14)
        r3 = p.add_run('%d年%d月%d日印发' % (y, m, d))
        set_run_font(r3, ea=G.F_BODY, size=14)
        set_para(p, align='both', line_pt=G.LINE_PT, left=1, right=1)
        add_right_tab(p)
        if not cs:
            _border(p, 'top', 12)
        _border(p, 'bottom', 12)

    # --- 页码（7.5）
    settings = doc.settings.element
    eo = settings.find(qn('w:evenAndOddHeaders'))
    if eo is None:
        eo = OxmlElement('w:evenAndOddHeaders')
        settings.append(eo)
    eo.set(qn('w:val'), '1')
    build_footer(sec.footer.paragraphs[0], 'right')
    try:
        build_footer(sec.even_page_footer.paragraphs[0], 'left')
    except Exception:
        pass

    return doc


def main():
    ap = argparse.ArgumentParser(description='生成 GB/T 9704-2012 标准版式公文')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--type')
    ap.add_argument('--title')
    ap.add_argument('--org')
    ap.add_argument('--to')
    ap.add_argument('--date')
    ap.add_argument('--body')
    ap.add_argument('--attach')
    ap.add_argument('--signer')
    ap.add_argument('--chaosong')
    ap.add_argument('--demo', action='store_true')
    ap.add_argument('-o', '--output')
    args = ap.parse_args()

    if args.list:
        print('《党政机关公文处理工作条例》第八条 15 种法定文种')
        print('─' * 74)
        print('%-10s %-10s %s' % ('文种', '行文方向', '适用范围'))
        for name, direction, use in TYPES:
            print('%-10s %-10s %s' % (name, direction, use))
        print('─' * 74)
        print('上行文（%s）自动标注签发人（7.2.6）' % '、'.join(sorted(UPWARD)))
        return 0

    if not args.type:
        print('请用 --type 指定文种，或 --list 查看全部文种')
        return 2
    if args.type not in TYPE_MAP:
        print('未知文种「%s」。可用：%s' % (args.type, '、'.join(t[0] for t in TYPES)))
        return 2

    body = DEFAULT_BODY
    if args.body and os.path.exists(args.body):
        with open(args.body, encoding='utf-8') as fh:
            body = [l.rstrip('\n') for l in fh]
    elif args.demo and args.type in DEMO_BODY:
        body = DEMO_BODY[args.type]

    org = args.org or '××市人民政府'
    spec = {
        'type': args.type, 'org': org,
        'title': args.title or '关于××工作的通知',
        'to': args.to or ('各县（市、区）人民政府，市政府各部门' if args.type != '函' else '××单位'),
        'date': args.date or '2025-06-01',
        'body': body,
        'attach': args.attach,
        'signer': args.signer,
        'chaosong': args.chaosong,
        'yinfajiguan': org + '办公室',
    }
    if args.type in UPWARD and not spec['signer']:
        spec['signer'] = '×××'
    if args.type in ('报告', '请示'):
        spec['note'] = '联系人：×××，电话：××××××××'

    doc = build(spec)
    out = args.output or ('%s_标准版式.docx' % args.type)
    doc.save(out)

    # 复检
    import check as CK
    F, _ = CK.run(out)
    errs = [f for f in F if f.level == 'error']
    warns = [f for f in F if f.level == 'warn']
    print('已生成：%s' % out)
    print('  文种：%s（%s）' % (args.type, TYPE_MAP[args.type][1]))
    print('  依据：GB/T 9704-2012')
    print('  复检：%s（硬伤 %d / 待核 %d）'
          % ('通过' if not errs else '有问题', len(errs), len(warns)))
    for f in errs[:5]:
        print('    硬伤 %s  %s' % (f.code, f.msg))
    for f in warns[:5]:
        print('    待核 %s  %s' % (f.code, f.msg))
    return 0


if __name__ == '__main__':
    sys.exit(main())
