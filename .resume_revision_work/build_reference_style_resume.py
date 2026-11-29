from pathlib import Path
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

output = Path(r"C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Resume_One_Page.docx")
doc = Document()
section = doc.sections[0]
section.top_margin = Inches(0.46)
section.bottom_margin = Inches(0.46)
section.left_margin = Inches(0.62)
section.right_margin = Inches(0.62)

styles = doc.styles
normal = styles["Normal"]
normal.font.name = "Arial"
normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
normal.font.size = Pt(8.7)
normal.font.color.rgb = RGBColor(0, 0, 0)
normal.paragraph_format.space_after = Pt(0)
normal.paragraph_format.line_spacing = 1.0

for style_name in ("Ref Section", "Ref Role", "Ref Meta", "Ref Bullet"):
    if style_name not in styles:
        styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)

def style_font(style, size, bold=False, italic=False):
    style.base_style = normal
    style.font.name = "Arial"
    style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = italic
    style.font.color.rgb = RGBColor(0, 0, 0)

style_font(styles["Ref Section"], 9.8, bold=True)
styles["Ref Section"].paragraph_format.space_before = Pt(5)
styles["Ref Section"].paragraph_format.space_after = Pt(2)
styles["Ref Section"].paragraph_format.keep_with_next = True

style_font(styles["Ref Role"], 9.0, bold=True)
styles["Ref Role"].paragraph_format.space_before = Pt(2)
styles["Ref Role"].paragraph_format.space_after = Pt(0)
styles["Ref Role"].paragraph_format.keep_with_next = True

style_font(styles["Ref Meta"], 8.5, italic=True)
styles["Ref Meta"].paragraph_format.space_after = Pt(0.5)
styles["Ref Meta"].paragraph_format.keep_with_next = True

style_font(styles["Ref Bullet"], 8.7)
styles["Ref Bullet"].paragraph_format.left_indent = Inches(0.14)
styles["Ref Bullet"].paragraph_format.first_line_indent = Inches(-0.11)
styles["Ref Bullet"].paragraph_format.space_after = Pt(0.25)

def set_run(run, size=None, bold=None, italic=None):
    run.font.name = "Arial"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.color.rgb = RGBColor(0, 0, 0)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic

def add_bottom_border(paragraph, color="B7B7B7"):
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "4")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), color)
    pBdr.append(bottom)
    pPr.append(pBdr)

def para(text="", style=None, alignment=None):
    p = doc.add_paragraph(style=style)
    if alignment is not None:
        p.alignment = alignment
    if text:
        r = p.add_run(text)
        set_run(r)
    return p

def section_heading(text):
    p = para(style="Ref Section")
    r = p.add_run(text.upper())
    set_run(r, 9.8, bold=True)
    add_bottom_border(p, "000000")
    return p

def role(text):
    p = para(style="Ref Role")
    r = p.add_run(text)
    set_run(r, 9.0, bold=True)
    return p

def meta(text):
    p = para(style="Ref Meta")
    r = p.add_run(text)
    set_run(r, 8.5, italic=True)
    return p

def bullet(text):
    p = para(style="Ref Bullet")
    r = p.add_run("• ")
    set_run(r, 8.7)
    r = p.add_run(text)
    set_run(r, 8.7)
    return p

# Header based on the supplied reference: centered identity, contact line, then compact sections.
p = para(alignment=WD_ALIGN_PARAGRAPH.CENTER)
p.paragraph_format.space_after = Pt(1)
r = p.add_run("JOHN ARVIN S. TUMBAGAHON")
set_run(r, 17, bold=True)

p = para(alignment=WD_ALIGN_PARAGRAPH.CENTER)
p.paragraph_format.space_after = Pt(4)
r = p.add_run("Mandaluyong City, Philippines | +63 921 942 9503 | jstumbagahon@fit.edu.ph | github.com/JOHNARVINTUM")
set_run(r, 8.8)

section_heading("Professional Summary")
p = para()
p.paragraph_format.space_after = Pt(1)
r = p.add_run(
    "Information Technology student specializing in Business Analytics with hands-on experience in application development, "
    "technical troubleshooting, web development, databases, software testing, networking, and deployment. Led a four-member team "
    "developing RealEstate360+ for Sta. Maria Realty Corporation and completed client-facing freelance web projects."
)
set_run(r, 8.7)

section_heading("Technical Skills")
skills = [
    ("Programming", "Python, JavaScript, PHP, SQL, Java, C++, HTML, CSS"),
    ("Web and Backend", "Django, Laravel, WordPress, MySQL, PostgreSQL, Supabase, Railway"),
    ("Networking and Systems", "Cisco Packet Tracer, IP addressing, subnetting, VLANs, routing, DHCP, ACLs, Linux"),
    ("Development and Testing", "Git, GitHub, Visual Studio Code, Postman, manual testing, API testing, debugging, test cases"),
]
for label, value in skills:
    p = para()
    p.paragraph_format.space_after = Pt(0.25)
    r = p.add_run(f"{label}: ")
    set_run(r, 8.55, bold=True)
    r = p.add_run(value)
    set_run(r, 8.55)

section_heading("Project Experience")
role("REALESTATE360+ - Property Management System | Project Leader")
meta("2025 - Present | Four-Member Team | Client: Sta. Maria Realty Corporation")
bullet("Lead development and deployment of a property management system that centralizes property records and operations; contributed to backend and frontend development, authentication, billing, dashboards, APIs, and database implementation.")
bullet("Trained and tested SARIMA, Random Forest, and NLP models on client-provided historical data using an 80/20 split for revenue forecasting, tenant classification, and maintenance-priority classification.")
bullet("Coordinated task assignments, GitHub collaboration, work reviews, documentation, client meetings, data-integrity troubleshooting, Railway/Supabase deployment, and manual and API testing with Postman.")
bullet("Recognition: Most Innovative; Runner-Up, Best Capstone; Runner-Up, Best Web Application. Individual: Runner-Up, Best Presenter.")

role("DRAFTMAGAZINEPH.COM | Technical Advisor and Web Programmer")
meta("Team Freelance Project | September 2026 - October 2026")
bullet("Developed a responsive WordPress website from Figma designs and advised on feature feasibility, including magazine and cover publishing behavior.")
bullet("Managed hosting, deployment, Namecheap domain configuration, and SEO work including Google Search Console, sitemaps, metadata, indexing, and page titles.")

role("PARCINQ.COM | Web Programmer")
meta("Freelance Paid Client Project | July 2026")
bullet("Developed a responsive WordPress website from Figma designs; gathered client requirements, incorporated feedback, coordinated revisions, and managed hosting, deployment, domains, and SEO.")

section_heading("Education")
p = para()
r = p.add_run("Bachelor of Science in Information Technology, Specialization in Business Analytics | ")
set_run(r, 8.6, bold=True)
r = p.add_run("Far Eastern University Institute of Technology | Expected 2027")
set_run(r, 8.6)

section_heading("Certifications and Honors")
p = para()
p.paragraph_format.space_after = Pt(0.25)
r = p.add_run("Certifications: ")
set_run(r, 8.55, bold=True)
r = p.add_run("CCST Networking, Linux Essentials, HTML Essentials, Ethical Hacker, IT Customer Support Basics, PMI Project Management Ready")
set_run(r, 8.55)
p = para()
r = p.add_run("Honor: ")
set_run(r, 8.55, bold=True)
r = p.add_run("FEU Tech Dean's Lister (Bronze), 2025")
set_run(r, 8.55)

# Follow the reference's education-first order, with skills at the end.
body = doc._body._element
paras = list(doc.paragraphs)
indices = {p.text: i for i, p in enumerate(paras) if p.style.name == "Ref Section"}
groups = {}
ordered_names = ["PROFESSIONAL SUMMARY", "TECHNICAL SKILLS", "PROJECT EXPERIENCE", "EDUCATION", "CERTIFICATIONS AND HONORS"]
for i, title in enumerate(ordered_names):
    start = indices[title]
    end = indices[ordered_names[i + 1]] if i + 1 < len(ordered_names) else len(paras)
    groups[title] = [p._element for p in paras[start:end]]
for group in groups.values():
    for element in group:
        body.remove(element)
sect = body.sectPr
for title in ["EDUCATION", "PROJECT EXPERIENCE", "CERTIFICATIONS AND HONORS", "TECHNICAL SKILLS"]:
    for element in groups[title]:
        sect.addprevious(element)

# Increase the compact draft's type sizes and spacing for the available page area.
for paragraph in doc.paragraphs:
    if paragraph.style.name == "Ref Section":
        paragraph.paragraph_format.space_before = Pt(7)
    elif paragraph.style.name == "Ref Bullet":
        paragraph.paragraph_format.space_after = Pt(1.5)
    for run in paragraph.runs:
        if run.font.size and run.font.size.pt < 10:
            run.font.size = Pt(10)

doc.save(output)
print(output)
