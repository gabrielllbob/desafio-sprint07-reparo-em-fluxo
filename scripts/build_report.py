"""Gera o relatório técnico (PDF e DOCX) a partir de docs/relatorio/conteudo.md.

Padrão adotado: relatório técnico (ABNT NBR 10719) com citações (NBR 10520), referências (NBR 6023),
sumário (NBR 6027), numeração progressiva (NBR 6024) e apresentação gráfica da NBR 14724.
Dependências: reportlab, Pillow, python-docx.

Uso:
  python scripts/build_report.py --revision <sha40> --author "Nome" --output-dir .local/entrega \
      --basename seunomecompleto_desafiosprint07 [--instituicao X --cidade Y --curso Z --professor W]

Sintaxe do conteúdo (uma linha por bloco):
  # 1 TÍTULO / ## 1.1 Título / ### 1.1.1 Título      seções primária, secundária e terciária
  texto livre                                         parágrafo (aceita **negrito**, `código`, [rótulo](url))
  > citação longa                                     citação com mais de três linhas (recuo de 4 cm, fonte 10)
  @meta|chave|valor                                   resumo, palavras, abstract, keywords
  @figure|caminho|Título|Fonte                        figura (convertida a tons de cinza)
  @table|quadro ou tabela|Título|Fonte|cab;cab|lin;lin  quadro (com grade) ou tabela (sem bordas laterais)
  @cases                                              tabela dos casos da avaliação, lida do JSON
  @ref|texto da referência (use **negrito**)|url      referência bibliográfica (ordem alfabética a cargo do autor)
  @appendix|A|Título                                  apêndice
  @link|rótulo|caminho no repositório                 atalho clicável para um arquivo na revisão fixada
  @pagebreak
"""
import argparse
import datetime as dt
import json
import os
import re
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage, ImageOps
from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/gabrielllbob/desafio-sprint07-reparo-em-fluxo'
SPRINT = 'DESAFIO SPRINT 07 – INTEGRAÇÃO DE SISTEMAS E AUTOMAÇÃO COM IA'
TITLE = 'Reparo em Fluxo: integração por API, pipeline de conhecimento e automação de atendimentos com inteligência artificial'
NATURE = ('Relatório técnico individual apresentado como atividade do Desafio Sprint 07 – Integração de Sistemas '
          'e Automação com IA.')
MONTHS = ['jan.', 'fev.', 'mar.', 'abr.', 'maio', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.']
EVAL_JSON = ROOT / 'ai/eval/results/onnx-qwen2.5-0.5b.json'


# ------------------------------------------------------------------ leitura do conteúdo
def parse(text, revision):
    base = f'{REPO}/blob/{revision}/'
    meta, blocks = {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('<!--'):
            continue
        m = re.match(r'@meta\|(\w+)\|(.*)$', line)
        if m:
            meta[m[1]] = m[2]
            continue
        if line.startswith('### '):
            blocks.append(('h3', line[4:]))
        elif line.startswith('## '):
            blocks.append(('h2', line[3:]))
        elif line.startswith('# '):
            blocks.append(('h1', line[2:]))
        elif line.startswith('> '):
            blocks.append(('quote', line[2:]))
        elif line.startswith('@figure|'):
            _, p, title, source = line.split('|')
            path = ROOT / p
            if not path.is_file():
                raise FileNotFoundError(p)
            blocks.append(('fig', (path, title, source)))
        elif line.startswith('@table|'):
            _, kind, title, source, *rows = line.split('|')
            cells = [r.split(';') for r in rows]
            if kind not in ('quadro', 'tabela') or len({len(r) for r in cells}) != 1:
                raise ValueError('tabela inválida: ' + title)
            blocks.append(('table', (kind, title, source, cells)))
        elif line == '@cases':
            blocks.append(('table', cases_table()))
        elif line.startswith('@ref|'):
            _, ref, url = line.split('|')
            blocks.append(('ref', (ref, url)))
        elif line.startswith('@appendix|'):
            _, letter, title = line.split('|')
            blocks.append(('h1', f'APÊNDICE {letter} – {title.upper()}'))
        elif line.startswith('@link|'):
            _, label, p = line.split('|')
            if p in ('.', '@'):
                url = REPO if p == '.' else f'{REPO}/tree/{revision}'
            else:
                if not (ROOT / p).exists():
                    raise FileNotFoundError(p)
                url = base + p
            blocks.append(('link', (label, url)))
        elif line == '@pagebreak':
            blocks.append(('pagebreak', None))
        else:
            blocks.append(('p', line))
    return meta, blocks


def cases_table():
    d = json.loads(EVAL_JSON.read_text(encoding='utf-8'))
    rows = [['Caso', 'Ativo', 'Esperado', 'Estado correto', 'Fatos', 'Fonte', 'Latência']]
    for it in d['items']:
        m, e = it['metrics'], it['expect']
        abst = e.get('abstain')
        expected = 'abstenção' if abst else ('resposta' if abst is False else 'não aplicável')
        state = 'sim' if m.get('abstain_ok') and m.get('needs_review_ok') else 'não'
        facts = f"{m['facts_hit']}/{m['facts_total']}" if m.get('facts_total') else '–'
        source = ('sim' if m.get('source_ok') else 'não') if abst is False else '–'
        lat = f"{it['latency_s']:.1f} s".replace('.', ',') if it['latency_s'] >= 1 else '< 1 s'
        rows.append([it['id'], it['asset'], expected, state, facts, source, lat])
    return ('tabela', 'Resultado de cada caso da avaliação local (Qwen2.5 0,5B, ONNX, CPU)',
            'ai/eval/results/onnx-qwen2.5-0.5b.json, gerado em ' + d['generated_at'][:10], rows)


def gray(path):
    out = BytesIO()
    with PILImage.open(path) as im:
        rgba = im.convert('RGBA')
        bg = PILImage.new('RGBA', rgba.size, 'white')
        bg.alpha_composite(rgba)
        g = ImageOps.grayscale(bg.convert('RGB'))
        g.thumbnail((2200, 2200))
        g.save(out, format='PNG', optimize=True)
    out.seek(0)
    return out


def tagged(text):
    """Converte a marcação simples em XML do ReportLab (negrito, código, links)."""
    s = escape(text)
    s = re.sub(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', lambda m: f'<link href="{m[2]}"><u>{m[1]}</u></link>', s)
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'`([^`]+)`', r'<font name="Courier" size="10.5">\1</font>', s)
    return s


def plain(text):
    return re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text).replace('**', '').replace('`', '')


def column_fractions(rows):
    weights = []
    for i in range(len(rows[0])):
        longest = max(len(r[i]) for r in rows)
        weights.append(max(6.0, min(longest, 70) ** 0.7))
    total = sum(weights)
    return [w / total for w in weights]


# ------------------------------------------------------------------ PDF
class Ledger(TableOfContents):
    """Lista de ilustrações ou de quadros/tabelas: reaproveita o mecanismo do sumário."""
    def __init__(self, kind, **kw):
        super().__init__(**kw)
        self.kind = kind

    def notify(self, kind, stuff):
        if kind == self.kind:
            self.addEntry(*stuff)


def make_pdf(out, blocks, meta, revision, author, ident, access):
    fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    for suffix, fname in [('', 'times.ttf'), ('-Bold', 'timesbd.ttf'), ('-Italic', 'timesi.ttf'), ('-BoldItalic', 'timesbi.ttf')]:
        pdfmetrics.registerFont(TTFont('TNR' + suffix, str(fonts / fname)))
    pdfmetrics.registerFontFamily('TNR', normal='TNR', bold='TNR-Bold', italic='TNR-Italic', boldItalic='TNR-BoldItalic')
    W, H = A4
    left, top, right, bottom = 3 * cm, 3 * cm, 2 * cm, 2 * cm
    width = W - left - right

    def style(name, **kw):
        a = dict(fontName='TNR', fontSize=12, leading=14, spaceAfter=6)
        a.update(kw)
        return ParagraphStyle(name, **a)

    body = style('body', alignment=TA_JUSTIFY, firstLineIndent=1.25 * cm, allowOrphans=0, allowWidows=0)
    h1 = style('h1', fontName='TNR-Bold', spaceBefore=0, spaceAfter=12, keepWithNext=True)
    h2 = style('h2', fontName='TNR-Bold', spaceBefore=10, spaceAfter=8, keepWithNext=True)
    h3 = style('h3', fontName='TNR-BoldItalic', spaceBefore=6, spaceAfter=6, keepWithNext=True)
    centered = style('center', alignment=TA_CENTER)
    unnum = style('unnum', alignment=TA_CENTER, fontName='TNR-Bold', spaceAfter=16, keepWithNext=True)
    ref = style('ref', spaceAfter=12, splitLongWords=True, leading=12, allowOrphans=0, allowWidows=0)
    quote = style('quote', fontSize=10, leading=12, leftIndent=4 * cm, alignment=TA_JUSTIFY)
    cap = style('cap', fontSize=10, leading=12, keepWithNext=True, spaceAfter=4)
    note = style('note', fontSize=10, leading=12, spaceBefore=4, spaceAfter=10)
    cell = style('cell', fontSize=10, leading=12, spaceAfter=0)
    natural = style('nature', leftIndent=width / 2, alignment=TA_JUSTIFY)
    codeline = style('codeline', leftIndent=1.25 * cm, fontSize=11, leading=13, spaceAfter=4)
    link_style = style('linkline', alignment=TA_JUSTIFY, leftIndent=1.25 * cm, spaceAfter=4, fontSize=11, leading=13)
    toc = TableOfContents(dotsMinLevel=0)
    toc.levelStyles = [style('t1', fontName='TNR-Bold', leading=16, rightIndent=22),
                       style('t2', leftIndent=16, rightIndent=22, leading=14, spaceAfter=2),
                       style('t3', leftIndent=32, rightIndent=22, leading=14, spaceAfter=2)]
    lof = Ledger('LOFFig', dotsMinLevel=0)
    lot = Ledger('LOFTab', dotsMinLevel=0)
    for ledger in (lof, lot):
        ledger.levelStyles = [style('lg', leftIndent=0, rightIndent=22, leading=14, spaceAfter=4)]

    class Anchored(Paragraph):
        def drawOn(self, canvas, x, y, _sW=0):
            self.abs_top = min(H - top, y + self.height + 8)
            return super().drawOn(canvas, x, y, _sW)

    class Report(BaseDocTemplate):
        def afterFlowable(self, f):
            if hasattr(f, 'toc_entry'):
                level, label, key = f.toc_entry
                self.canv.bookmarkHorizontalAbsolute(key, getattr(f, 'abs_top', H - top))
                self.canv.addOutlineEntry(label, key, level)
                self.notify('TOCEntry', (level, escape(label), self.page - 1, key))
            if hasattr(f, 'ledger_entry'):
                kind, label, key = f.ledger_entry
                self.canv.bookmarkPage(key)
                self.notify(kind, (0, escape(label), self.page - 1, key))

    def front(c, d):
        if c.getPageNumber() in (1, 2):
            c.setFont('TNR', 12)
            if ident['cidade']:
                c.drawCentredString(left + width / 2, bottom + 16, ident['cidade'])
            c.drawCentredString(left + width / 2, bottom, str(access['year']))

    def main(c, d):
        c.setFont('TNR', 10)
        c.drawRightString(W - right, H - 2 * cm, str(c.getPageNumber() - 1))

    story = []
    head = ident['instituicao'] or SPRINT
    story += [Paragraph(escape(head), centered), Paragraph(escape(author.upper()), centered), Spacer(1, 6.4 * cm),
              Paragraph('<b>' + escape(TITLE.upper()) + '</b>', centered), PageBreak()]
    story += [Paragraph(escape(head), centered)]
    if ident['instituicao']:
        story += [Paragraph(escape(SPRINT), centered)]
    story += [Spacer(1, 4.6 * cm), Paragraph('<b>' + escape(TITLE.upper()) + '</b>', centered), Spacer(1, 0.6 * cm),
              Paragraph(escape(author.upper()), centered), Spacer(1, 0.5 * cm), Paragraph(escape(NATURE), natural)]
    if ident['curso']:
        story += [Paragraph('Curso: ' + escape(ident['curso']) + '.', natural)]
    if ident['professor']:
        story += [Paragraph('Orientação: ' + escape(ident['professor']) + '.', natural)]
    story += [Paragraph('Versão do protótipo: 1.0.0.', natural), PageBreak()]
    story += [Paragraph('RESUMO', unnum), Paragraph(tagged(meta['resumo']), body),
              Paragraph('<b>Palavras-chave:</b> ' + escape(meta['palavras']), body), PageBreak()]
    story += [Paragraph('ABSTRACT', unnum), Paragraph(tagged(meta['abstract']), body),
              Paragraph('<b>Keywords:</b> ' + escape(meta['keywords']), body), PageBreak()]
    story += [Paragraph('LISTA DE ILUSTRAÇÕES', unnum), lof, PageBreak()]
    story += [Paragraph('LISTA DE QUADROS E TABELAS', unnum), lot, PageBreak()]
    story += [Paragraph('SUMÁRIO', unnum), toc, NextPageTemplate('main'), PageBreak()]

    counters = {'fig': 0, 'quadro': 0, 'tabela': 0}
    n = 0
    for kind, val in blocks:
        n += 1
        if kind in ('h1', 'h2', 'h3'):
            special = val in ('REFERÊNCIAS',) or val.startswith('APÊNDICE')
            if kind == 'h1' and not val.startswith('1 '):
                story.append(PageBreak())
            label = plain(val)
            p = Anchored(escape(label), unnum if (special and kind == 'h1') else {'h1': h1, 'h2': h2, 'h3': h3}[kind])
            p.toc_entry = {'h1': 0, 'h2': 1, 'h3': 2}[kind], label, f'sec-{n}'
            story.append(p)
        elif kind == 'p':
            story.append(Paragraph(tagged(val), codeline if val.startswith('`') else body))
        elif kind == 'quote':
            story.append(Paragraph(tagged(val), quote))
        elif kind == 'pagebreak':
            story.append(PageBreak())
        elif kind == 'link':
            label, url = val
            story.append(Paragraph(f'{escape(label)}: <link href="{escape(url, quote=True)}"><u>{escape(url)}</u></link>', link_style))
        elif kind == 'fig':
            path, title, source = val
            counters['fig'] += 1
            label = f"Figura {counters['fig']} – {title}"
            with PILImage.open(path) as im:
                w, h = im.size
            limit = 255 if 'screenshots' in str(path) else 330
            ratio = min(width / w, limit / h)
            offset = (width - w * ratio) / 2
            c1 = Anchored(escape(label), style('fc', fontSize=10, leading=12, keepWithNext=True, spaceAfter=4, leftIndent=offset, rightIndent=offset))
            c1.ledger_entry = 'LOFFig', label, f'fig-{n}'
            c2 = Paragraph('Fonte: ' + escape(source), style('fn', fontSize=10, leading=12, spaceBefore=4, spaceAfter=10, leftIndent=offset, rightIndent=offset))
            story.append(KeepTogether([c1, Image(gray(path), width=w * ratio, height=h * ratio), c2]))
        elif kind == 'table':
            tkind, title, source, rows = val
            counters[tkind] += 1
            label = f"{'Quadro' if tkind == 'quadro' else 'Tabela'} {counters[tkind]} – {title}"
            grid = [[Paragraph(('<b>' + escape(v) + '</b>') if i == 0 else tagged(v), cell) for v in row] for i, row in enumerate(rows)]
            tb = Table(grid, colWidths=[f * width for f in column_fractions(rows)], repeatRows=1, hAlign='LEFT')
            sty = [('LINEABOVE', (0, 0), (-1, 0), .65, colors.black), ('LINEBELOW', (0, 0), (-1, 0), .55, colors.black),
                   ('LINEBELOW', (0, -1), (-1, -1), .65, colors.black), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                   ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]
            if tkind == 'quadro':
                sty.append(('GRID', (0, 0), (-1, -1), .35, colors.black))
            tb.setStyle(TableStyle(sty))
            c1 = Anchored(escape(label), cap)
            c1.ledger_entry = 'LOFTab', label, f'tab-{n}'
            c2 = Paragraph('Fonte: ' + escape(source), note)
            if len(rows) <= 14:
                story.append(KeepTogether([c1, tb, c2]))
            else:
                story += [c1, tb, c2]
        elif kind == 'ref':
            text, url = val
            tail = f' Disponível em: <link href="{escape(url, quote=True)}"><u>{escape(url)}</u></link>. Acesso em: {access["text"]}.' if url else ''
            story.append(KeepTogether([Paragraph(tagged(text) + tail, ref)]))
    story += [PageBreak(), Paragraph('FORMULÁRIO DE IDENTIFICAÇÃO', unnum)]
    for key, value in id_fields(author, ident, access, meta, revision):
        story.append(Paragraph('<b>' + escape(key) + ':</b> ' + tagged(value), ref))

    doc = Report(str(out), pagesize=A4, title=TITLE, author=author, subject=SPRINT)
    frame = lambda: Frame(left, bottom, width, H - top - bottom, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate('front', [frame()], onPage=front), PageTemplate('main', [frame()], onPage=main)])
    doc.multiBuild(story)


def id_fields(author, ident, access, meta, revision):
    rows = [('Título', TITLE), ('Autor', author), ('Projeto', SPRINT), ('Tipo de documento', 'Relatório técnico de atividade individual'),
            ('Ano', str(access['year'])), ('Versão do protótipo', '1.0.0'), ('Idioma', 'Português'),
            ('Código-fonte e evidências', f'{REPO}/tree/{revision}'),
            ('Disponibilidade', 'Edição individual para entrega no AVA; código-fonte e evidências públicos no GitHub.'),
            ('Palavras-chave', meta['palavras'])]
    for key, label in (('cidade', 'Cidade'), ('instituicao', 'Instituição'), ('curso', 'Curso'), ('professor', 'Orientação')):
        if ident[key]:
            rows.insert(5, (label, ident[key]))
    return rows


# ------------------------------------------------------------------ DOCX
def word_link(par, label, url):
    h = OxmlElement('w:hyperlink')
    h.set(qn('r:id'), par.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    r = OxmlElement('w:r')
    t = OxmlElement('w:t')
    t.text = label
    t.set(qn('xml:space'), 'preserve')
    u = OxmlElement('w:rPr')
    un = OxmlElement('w:u')
    un.set(qn('w:val'), 'single')
    u.append(un)
    r.append(u)
    r.append(t)
    h.append(r)
    par._p.append(h)


def runs(par, text, size=None):
    for chunk in re.split(r'(\[[^\]]+\]\(https?://[^)\s]+\)|\*\*.+?\*\*|`[^`]+`)', text):
        if not chunk:
            continue
        m = re.fullmatch(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', chunk)
        if m:
            word_link(par, m[1], m[2])
            continue
        r = par.add_run(chunk[2:-2] if chunk.startswith('**') else chunk[1:-1] if chunk.startswith('`') else chunk)
        r.bold = chunk.startswith('**') or None
        if chunk.startswith('`'):
            r.font.name = 'Courier New'
            r.font.size = Pt(10.5)
        elif size:
            r.font.size = Pt(size)


def make_word(out, blocks, meta, revision, author, ident, access):
    d = Document()
    d.core_properties.author, d.core_properties.title, d.core_properties.subject = author, TITLE, SPRINT
    for key in ['Normal', 'Title', 'Heading 1', 'Heading 2', 'Heading 3', 'Caption']:
        s = d.styles[key]
        s.font.name = 'Times New Roman'
        s.font.size = Pt(10 if key == 'Caption' else 12)
        s.font.color.rgb = RGBColor(0, 0, 0)
        s.paragraph_format.space_after = Pt(6)
        s.paragraph_format.line_spacing = 1
        if key.startswith('Heading'):
            s.paragraph_format.space_before = Pt(10)
            s.font.bold = True
    d.styles['Heading 3'].font.italic = True
    nf = d.styles['Normal'].paragraph_format
    nf.first_line_indent, nf.alignment, nf.widow_control = Cm(1.25), WD_ALIGN_PARAGRAPH.JUSTIFY, True
    sec = d.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin, sec.top_margin, sec.right_margin, sec.bottom_margin = Cm(3), Cm(3), Cm(2), Cm(2)
    center, left = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT

    def para(text='', indent=0, align=None, bold=False, style=None):
        p = d.add_paragraph(style=style)
        p.paragraph_format.first_line_indent = Cm(indent)
        if align is not None:
            p.alignment = align
        if text:
            p.add_run(text).bold = bold or None
        return p

    def field(p, code):
        x = OxmlElement('w:fldSimple')
        x.set(qn('w:instr'), code)
        p._p.append(x)

    head = ident['instituicao'] or SPRINT
    para(head, align=center)
    para(author.upper(), align=center)
    para(TITLE.upper(), align=center, bold=True).paragraph_format.space_before = Cm(6)
    d.add_page_break()
    para(head, align=center)
    para(TITLE.upper(), align=center, bold=True).paragraph_format.space_before = Cm(5)
    para(author.upper(), align=center)
    para(NATURE).paragraph_format.left_indent = Cm(8)
    d.add_page_break()
    para('RESUMO', align=center, bold=True)
    runs(para(indent=1.25), meta['resumo'])
    runs(para(indent=1.25), '**Palavras-chave:** ' + meta['palavras'])
    d.add_page_break()
    para('ABSTRACT', align=center, bold=True)
    runs(para(indent=1.25), meta['abstract'])
    runs(para(indent=1.25), '**Keywords:** ' + meta['keywords'])
    d.add_page_break()
    para('SUMÁRIO', align=center, bold=True)
    field(para(align=left), r'TOC \o "1-3" \h \z')
    s = d.add_section(WD_SECTION_START.NEW_PAGE)
    s.header.is_linked_to_previous = False
    pg = OxmlElement('w:pgNumType')
    pg.set(qn('w:start'), '4')
    s._sectPr.append(pg)
    hp = s.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    field(hp, 'PAGE')
    counters = {'fig': 0, 'quadro': 0, 'tabela': 0}
    for kind, val in blocks:
        if kind in ('h1', 'h2', 'h3'):
            special = val in ('REFERÊNCIAS',) or val.startswith('APÊNDICE')
            p = para(plain(val), align=center if special and kind == 'h1' else left, bold=True, style=f'Heading {kind[1]}')
            p.paragraph_format.page_break_before = kind == 'h1' and not val.startswith('1 ')
        elif kind == 'p':
            runs(para(), val)
        elif kind == 'quote':
            p = para()
            p.paragraph_format.left_indent = Cm(4)
            runs(p, val, 10)
        elif kind == 'pagebreak':
            d.add_page_break()
        elif kind == 'link':
            p = para(val[0] + ': ', align=left)
            word_link(p, val[1], val[1])
        elif kind == 'fig':
            path, title, source = val
            counters['fig'] += 1
            with PILImage.open(path) as im:
                w, h = im.size
            pw = min(15.5, 12.5 * w / h)
            p = para(f"Figura {counters['fig']} – {title}", align=left, style='Caption')
            p.paragraph_format.keep_with_next = True
            p = para(align=center)
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(gray(path), width=Cm(pw))._inline.docPr.set('descr', title)
            para('Fonte: ' + source, align=left, style='Caption')
        elif kind == 'table':
            tkind, title, source, rows = val
            counters[tkind] += 1
            para(f"{'Quadro' if tkind == 'quadro' else 'Tabela'} {counters[tkind]} – {title}", align=left, style='Caption').paragraph_format.keep_with_next = True
            t = d.add_table(rows=0, cols=len(rows[0]))
            t.style = 'Table Grid' if tkind == 'quadro' else 'Normal Table'
            for i, row in enumerate(rows):
                r = t.add_row()
                r._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
                if i == 0:
                    r._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
                for c, v in zip(r.cells, row):
                    p = c.paragraphs[0]
                    p.alignment = left
                    p.paragraph_format.first_line_indent = Cm(0)
                    runs(p, ('**' + v + '**') if i == 0 else v, 10)
            para('Fonte: ' + source, align=left, style='Caption')
        elif kind == 'ref':
            text, url = val
            p = para(align=left)
            p.paragraph_format.space_after = Pt(12)
            runs(p, text)
            if url:
                p.add_run(' Disponível em: ')
                word_link(p, url, url)
                p.add_run(f'. Acesso em: {access["text"]}.')
    d.add_page_break()
    para('FORMULÁRIO DE IDENTIFICAÇÃO', align=center, bold=True)
    for k, v in id_fields(author, ident, access, meta, revision):
        p = para(align=left)
        p.add_run(k + ': ').bold = True
        runs(p, v)
    d.save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--revision', required=True)
    ap.add_argument('--author', required=True)
    ap.add_argument('--output-dir', type=Path, required=True)
    ap.add_argument('--basename', required=True)
    ap.add_argument('--content', type=Path, default=ROOT / 'docs/relatorio/conteudo.md')
    ap.add_argument('--instituicao', default='')
    ap.add_argument('--cidade', default='')
    ap.add_argument('--curso', default='')
    ap.add_argument('--professor', default='')
    ap.add_argument('--date', default='')
    a = ap.parse_args()
    if not re.fullmatch('[0-9a-f]{40}', a.revision) or not re.fullmatch('[a-z0-9_]+', a.basename):
        ap.error('Informe o SHA completo e um basename simples')
    now = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    access = {'year': now.year, 'text': f'{now.day} {MONTHS[now.month - 1]} {now.year}'}
    ident = {k: getattr(a, k) for k in ('instituicao', 'cidade', 'curso', 'professor')}
    meta, blocks = parse(a.content.read_text(encoding='utf-8').replace('{REV}', a.revision).replace('{REPO}', REPO), a.revision)
    a.output_dir.mkdir(parents=True, exist_ok=True)
    make_pdf(a.output_dir / (a.basename + '.pdf'), blocks, meta, a.revision, a.author, ident, access)
    make_word(a.output_dir / (a.basename + '.docx'), blocks, meta, a.revision, a.author, ident, access)
    print(a.output_dir / (a.basename + '.pdf'))


if __name__ == '__main__':
    main()
