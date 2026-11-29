from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

source = Document(r'C:\Users\John Arvin\Downloads\John_Arvin_Tumbagahon_Resume_Updated.docx')
out = Document()
s = out.sections[0]
s.top_margin = s.bottom_margin = Inches(.45)
s.left_margin = s.right_margin = Inches(.62)
normal = out.styles['Normal']
normal.font.name = 'Arial'
normal.font.size = Pt(8.5)
normal.font.color.rgb = RGBColor(0,0,0)
normal.paragraph_format.space_after = Pt(0)
normal.paragraph_format.line_spacing = 1.0

def add(text, bold=False, italic=False, size=8.5, after=0, before=0):
    p=out.add_paragraph()
    p.paragraph_format.space_before=Pt(before)
    p.paragraph_format.space_after=Pt(after)
    r=p.add_run(text); r.bold=bold; r.italic=italic; r.font.name='Arial'; r.font.size=Pt(size)
    return p

def heading(text):
    p=add(text, bold=True, size=9.5, before=4, after=2)
    p.paragraph_format.keep_with_next=True
    borders=OxmlElement('w:pBdr'); line=OxmlElement('w:bottom')
    for k,v in [('val','single'),('sz','4'),('space','2'),('color','000000')]: line.set(qn('w:'+k),v)
    borders.append(line); p._p.get_or_add_pPr().append(borders)

def bullet(text):
    p=add('•  '+text, size=8.5, after=.5)
    p.paragraph_format.left_indent=Inches(.22); p.paragraph_format.first_line_indent=Inches(-.15)

ps=source.paragraphs
p=add(ps[0].text,bold=True,size=15,after=1); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
p=add(ps[2].text,size=8.5,after=2); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
for i in range(3,len(ps)):
    text=ps[i].text
    if ps[i].style.name=='Heading 1': heading(text)
    elif ps[i].style.name=='List Bullet': bullet(text)
    elif i in (14,18,23,30):
        p=add(text,bold=True,size=8.8,before=2); p.paragraph_format.keep_with_next=True
    elif i in (15,19,24,31):
        p=add(text,italic=True,size=8.5,after=1); p.paragraph_format.keep_with_next=True
    else: add(text, size=8.5, after=.5)
out.save(r'C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Resume_Final.docx')
