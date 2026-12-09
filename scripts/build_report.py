"""Gera edição técnica em PDF/DOCX; dependências: reportlab, Pillow, python-docx."""
import argparse
import os
import re
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as Figure, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/gabrielllbob/desafio-sprint07-reparo-em-fluxo'
SUMMARY = ('Este relatório descreve o Reparo em Fluxo, protótipo de apoio a uma rede varejista fictícia. '
 'O sistema integra Angular, ASP.NET Core e FastAPI, consulta um catálogo versionado em SQLite FTS5 '
 'e usa Qwen2.5 quantizado em ONNX por meio da API local. O gateway registra perguntas, respostas e '
 'eventos, encaminha casos para manutenção ou revisão e evita duplicatas em reenvios com a mesma chave. '
 'Foram verificados a ingestão incremental, a consulta com modelo real e 18 testes no navegador com um '
 'gerador de teste. No ensaio separado de 23 perguntas com ONNX, 16 de 16 fontes aplicáveis foram as '
 'esperadas, mas somente 9 de 16 respostas incluíram todos os fatos previstos. Os resultados demonstram '
 'a integração acadêmica, não validação em nuvem nem confiabilidade para decisões operacionais.')
KEYWORDS = 'Palavras-chave: integração por API; automação; rastreabilidade; recuperação textual; inteligência artificial.'
SUBJECT = 'Desafio Sprint 07 — Integração de Sistemas e Automação com IA'


def load(revision):
    base = REPO + '/blob/' + revision + '/'
    blocks = []
    figs = tabs = 0
    for raw in (ROOT/'docs/RELATORIO.md').read_text(encoding='utf8').splitlines():
        s = raw.strip().replace('`', '')
        if not s:
            continue
        if s.startswith('# '):
            title = s[2:]
        elif s.startswith('## '):
            blocks.append(('h', s[3:]))
        elif s.startswith('@figure|'):
            _, p, label, source = s.split('|')
            figs += 1
            blocks.append(('f', ROOT/p, f'Figura {figs} – {label}', 'Fonte: ' + source))
        elif s.startswith('@table|'):
            _, label, *rows = s.split('|')
            tabs += 1
            cells = [r.split(';') for r in rows]
            if len({len(r) for r in cells}) != 1:
                raise ValueError(f'Número de colunas inconsistente: {label}')
            blocks.append(('t', f'Quadro {tabs} – {label}', cells))
        elif s.startswith('@link|'):
            _, label, p = s.split('|')
            url = REPO if p == '.' else REPO + '/tree/' + revision if p == '@' else base + p
            if p not in ('.', '@'):
                assert (ROOT/p).is_file(), p
            blocks.append(('a', label, url))
        else:
            blocks.append(('p', s))
    return title, blocks


def grayscale(path):
    b = BytesIO()
    with Image.open(path) as im:
        rgba = im.convert('RGBA')
        bg = Image.new('RGBA', rgba.size, 'white')
        bg.alpha_composite(rgba)
        picture = ImageOps.grayscale(bg.convert('RGB'))
        picture.thumbnail((1900, 1900))
        picture.save(b, format='PNG')
    b.seek(0)
    return b


class SectionHeading(Paragraph):
    def __init__(self, label, style, bookmark):
        super().__init__(escape(label), style)
        self.bookmark = bookmark


class Report(SimpleDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, SectionHeading):
            name = flowable.bookmark
            label = flowable.getPlainText()
            self.canv.bookmarkPage(name)
            self.canv.addOutlineEntry(label, name, 0, False)
            self.notify('TOCEntry', (0, label, self.page-1, name))


def pdf(path, title, author, blocks):
    fonts = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
    for name, f in [('Times', 'times.ttf'), ('TimesB', 'timesbd.ttf'), ('TimesI', 'timesi.ttf')]:
        pdfmetrics.registerFont(TTFont(name, str(fonts/f)))
    def style(name, **kw):
        return ParagraphStyle(name, fontName='Times', fontSize=12, leading=14, textColor=colors.black, **kw)
    b = style('body', alignment=TA_JUSTIFY, firstLineIndent=1.25*cm, spaceAfter=8, allowWidows=0, allowOrphans=0)
    plain = style('plain', spaceAfter=7)
    head = style('head', spaceAfter=12, keepWithNext=True)
    head.fontName = 'TimesB'
    center = style('center', alignment=TA_CENTER, spaceAfter=10)
    big = style('title', alignment=TA_CENTER, spaceAfter=15)
    big.fontName, big.fontSize, big.leading = 'TimesB', 16, 20
    small = ParagraphStyle('small', parent=plain, fontSize=10, leading=12, spaceAfter=5)
    cell = ParagraphStyle('cell', parent=plain, fontSize=10, leading=12, spaceAfter=0)
    cellhead = ParagraphStyle('cellhead', parent=cell, fontName='TimesB')
    sp = lambda text, st=b: Paragraph(escape(text), st)
    d = Report(str(path), pagesize=A4, topMargin=3*cm, leftMargin=3*cm, rightMargin=2*cm, bottomMargin=2*cm, title=title, author=author, subject=SUBJECT)
    toc = TableOfContents(); toc.levelStyles = [plain]
    story = [sp(author, center), Spacer(1, 7*cm), sp(title, big), sp(SUBJECT, center), Spacer(1, 5*cm), sp('2026', center), PageBreak(), sp(author, center), Spacer(1, 4*cm), sp(title, big), Spacer(1, 2*cm), sp('Relatório técnico apresentado como entrega individual do Desafio Sprint 07.', b), Spacer(1, 4*cm), sp('2026', center), PageBreak(), sp('RESUMO', big), sp(SUMMARY), sp(KEYWORDS, plain), PageBreak(), sp('SUMÁRIO', big), toc]
    refs = False
    for i, (kind, *args) in enumerate(blocks):
        if kind == 'h':
            story.append(PageBreak())
            refs = args[0] == 'REFERÊNCIAS'
            p = SectionHeading(args[0], ParagraphStyle('refs', parent=head, alignment=TA_CENTER) if refs else head, f'sec{i}')
            story.append(p)
        elif kind == 'p':
            text = args[0]
            if refs and 'https://' in text:
                k = re.search(r'https://[^ ]+(?=\. Acesso)', text)
                if k:
                    u = escape(k[0]); story.append(Paragraph(escape(text[:k.start()]) + f'<link href="{u}">{u}</link>' + escape(text[k.end():]), plain)); continue
            story.append(sp(text, plain if refs else b))
        elif kind == 'a':
            story.append(Paragraph(f'<link href="{escape(args[1])}"><u>{escape(args[0])}</u></link>', plain))
        elif kind == 'f':
            bu = grayscale(args[0]); im = Figure(bu)
            ratio = min((d.width-13)/im.imageWidth, (14*cm)/im.imageHeight, 1)
            im.drawWidth, im.drawHeight = im.imageWidth*ratio, im.imageHeight*ratio
            story.append(KeepTogether([sp(args[1],small), im, Spacer(1,4), sp(args[2],small), Spacer(1,6)]))
        elif kind == 't':
            label, rows = args
            width = d.width-13
            fracs = [.30,.70] if len(rows[0])==2 else [.29,.27,.44]
            data = [[sp(x,cellhead if j == 0 else cell) for x in row] for j,row in enumerate(rows)]
            t = Table(data, colWidths=[width*x for x in fracs], repeatRows=1, hAlign='LEFT')
            t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LINEABOVE',(0,0),(-1,0),.6,colors.black),('LINEBELOW',(0,0),(-1,0),.5,colors.black),('LINEBELOW',(0,-1),(-1,-1),.6,colors.black)]))
            story.append(KeepTogether([sp(label,small),t,Spacer(1,4),sp('Fonte: elaboração própria.',small),Spacer(1,6)]))
    def number(c, doc):
        if doc.page >= 5:
            c.setFont('Times',10)
            c.drawRightString(A4[0]-2*cm,A4[1]-2*cm,str(doc.page-1))
    d.multiBuild(story, onFirstPage=number, onLaterPages=number)


def word(path, title, author, blocks):
    d=Document(); d.core_properties.title=title; d.core_properties.author=author; d.core_properties.subject=SUBJECT
    section=d.sections[0]; section.page_width=Cm(21); section.page_height=Cm(29.7)
    section.top_margin=section.left_margin=Cm(3); section.bottom_margin=section.right_margin=Cm(2)
    normal=d.styles['Normal']; normal.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.first_line_indent=Cm(1.25)
    normal.paragraph_format.line_spacing=1.0
    for name in ('Normal','Heading 1','Title','Caption'):
        f=d.styles[name].font; f.name='Times New Roman'; f.size=Pt(10 if name=='Caption' else 12); f.color.rgb=RGBColor(0,0,0)
    def center(text, style=None):
        p=d.add_paragraph(text,style=style); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.first_line_indent=Cm(0); return p
    def field(p, instruction):
        el=OxmlElement('w:fldSimple'); el.set(qn('w:instr'),instruction); p._p.append(el)
    for i in range(2):
        center(author); p=center(title,'Title'); p.paragraph_format.space_before=Cm(5)
        center(SUBJECT if i==0 else 'Relatório técnico apresentado como entrega individual.'); center('2026').paragraph_format.space_before=Cm(5); d.add_page_break()
    center('RESUMO','Title'); d.add_paragraph(SUMMARY); d.add_paragraph(KEYWORDS); d.add_page_break()
    center('SUMÁRIO','Title'); field(d.add_paragraph(),'TOC \\o "1-1" \\h \\z \\u')
    refs=False
    for kind,*a in blocks:
        if kind == 'h':
            d.add_page_break(); p=d.add_heading(a[0],1); refs=a[0]=='REFERÊNCIAS'; p.alignment=WD_ALIGN_PARAGRAPH.CENTER if refs else WD_ALIGN_PARAGRAPH.LEFT
        elif kind=='p':
            p=d.add_paragraph(a[0]);
            if refs:
                p.alignment=WD_ALIGN_PARAGRAPH.LEFT; p.paragraph_format.first_line_indent=Cm(0)
        elif kind=='a':
            p=d.add_paragraph(); p.paragraph_format.first_line_indent=Cm(0); h=OxmlElement('w:hyperlink'); h.set(qn('r:id'),p.part.relate_to(a[1],RELATIONSHIP_TYPE.HYPERLINK,is_external=True)); run=OxmlElement('w:r'); txt=OxmlElement('w:t'); txt.text=a[0]; run.append(txt); h.append(run); p._p.append(h)
        elif kind=='f':
            p=d.add_paragraph(a[1],'Caption'); p.paragraph_format.keep_with_next=True
            bu=grayscale(a[0]); wh=Image.open(bu).size; bu.seek(0)
            pp=center(''); pp.paragraph_format.keep_with_next=True; pp.add_run().add_picture(bu,width=Cm(min(15.5,14*wh[0]/wh[1]))); d.add_paragraph(a[2],'Caption')
        elif kind=='t':
            d.add_paragraph(a[0],'Caption').paragraph_format.keep_with_next=True; t=d.add_table(rows=0,cols=len(a[1][0])); t.style='Table Grid'
            for j,row in enumerate(a[1]):
                rr=t.add_row()
                for c,x in zip(rr.cells,row):
                    p=c.paragraphs[0]; p.paragraph_format.first_line_indent=Cm(0); r=p.add_run(x); r.font.size=Pt(10); r.bold=(j==0)
            d.add_paragraph('Fonte: elaboração própria.','Caption')
    d.save(path)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--revision',required=True); ap.add_argument('--author',required=True); ap.add_argument('--output-dir',type=Path,required=True); ap.add_argument('--basename',default='documentacao_tecnica'); a=ap.parse_args()
    if not re.fullmatch('[0-9a-f]{40}',a.revision) or not re.fullmatch('[a-z0-9_]+',a.basename):
        ap.error('Informe SHA completo e basename simples')
    a.output_dir.mkdir(parents=True,exist_ok=True); title,blocks=load(a.revision)
    for fmt, fn in [('pdf',pdf),('docx',word)]:
        fn(a.output_dir/(a.basename+'.'+fmt),title,a.author,blocks)
