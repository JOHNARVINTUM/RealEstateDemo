from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

output = Path(r"C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Resume_Polished.docx")
doc = Document()

section = doc.sections[0]
section.top_margin = Inches(0.52)
section.bottom_margin = Inches(0.50)
section.left_margin = Inches(0.62)
section.right_margin = Inches(0.62)

styles = doc.styles
normal = styles["Normal"]
normal.font.name = "Arial"
normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
normal.font.size = Pt(9)
normal.font.color.rgb = RGBColor(0, 0, 0)
normal.paragraph_format.space_after = Pt(0)
normal.paragraph_format.line_spacing = 1.0

for name in ("Resume Section", "Resume Role", "Resume Meta", "Resume Bullet"):
    if name not in styles:
        styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)

section_style = styles["Resume Section"]
section_style.base_style = normal
section_style.font.name = "Arial"
section_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
section_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
section_style.font.size = Pt(9.5)
section_style.font.bold = True
section_style.font.color.rgb = RGBColor(0, 0, 0)
section_style.paragraph_format.space_before = Pt(6)
section_style.paragraph_format.space_after = Pt(2)
section_style.paragraph_format.keep_with_next = True

role_style = styles["Resume Role"]
role_style.base_style = normal
role_style.font.name = "Arial"
role_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
role_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
role_style.font.size = Pt(9.3)
role_style.font.bold = True
role_style.paragraph_format.space_before = Pt(2)
role_style.paragraph_format.space_after = Pt(0)
role_style.paragraph_format.keep_with_next = True

meta_style = styles["Resume Meta"]
meta_style.base_style = normal
meta_style.font.name = "Arial"
meta_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
meta_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
meta_style.font.size = Pt(8.5)
meta_style.font.italic = True
meta_style.paragraph_format.space_after = Pt(1)
meta_style.paragraph_format.keep_with_next = True

bullet_style = styles["Resume Bullet"]
bullet_style.base_style = normal
bullet_style.font.name = "Arial"
bullet_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
bullet_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
bullet_style.font.size = Pt(8.8)
bullet_style.paragraph_format.left_indent = Inches(0.16)
bullet_style.paragraph_format.first_line_indent = Inches(-0.12)
bullet_style.paragraph_format.space_after = Pt(0.5)

def set_font(run, size=None, bold=None, italic=None):
    run.font.name = "Arial"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    run.font.color.rgb = RGBColor(0, 0, 0)

def p(text="", style=None, align=None):
    para = doc.add_paragraph(style=style)
    if align is not None:
        para.alignment = align
    if text:
        run = para.add_run(text)
        set_font(run)
    return para

def section_heading(text):
    para = p(style="Resume Section")
    run = para.add_run(text.upper())
    set_font(run, 9.5, bold=True)
    return para

def bullet(text):
    para = p(style="Resume Bullet")
    run = para.add_run("• ")
    set_font(run, 8.8, bold=False)
    run = para.add_run(text)
    set_font(run, 8.8)
    return para

# Header
name = p(align=WD_ALIGN_PARAGRAPH.CENTER)
name.paragraph_format.space_after = Pt(1)
run = name.add_run("JOHN ARVIN S. TUMBAGAHON")
set_font(run, 17, bold=True)

headline = p(align=WD_ALIGN_PARAGRAPH.CENTER)
headline.paragraph_format.space_after = Pt(1)
run = headline.add_run("Information Technology | Business Analytics")
set_font(run, 10, bold=True)

contact = p(align=WD_ALIGN_PARAGRAPH.CENTER)
contact.paragraph_format.space_after = Pt(4)
run = contact.add_run("Mandaluyong City | +63 921 942 9503 | jstumbagahon@fit.edu.ph | github.com/JOHNARVINTUM")
set_font(run, 8.7)

section_heading("Professional Summary")
summary = p()
summary.paragraph_format.space_after = Pt(1)
run = summary.add_run(
    "Entry-level IT and Business Analytics candidate with hands-on experience in application development, technical troubleshooting, "
    "networking, databases, web development, software testing, and deployment. Led a four-member team developing RealEstate360+ "
    "for Sta. Maria Realty Corporation, with additional client-facing freelance web experience."
)
set_font(run, 8.8)

section_heading("Technical Skills")
skills = [
    ("Programming", "Python, JavaScript, PHP, SQL, Java, C++, HTML, CSS"),
    ("Web and Frameworks", "Django, Laravel, WordPress"),
    ("Databases and Backend", "MySQL, PostgreSQL, Supabase"),
    ("Networking and Systems", "Cisco Packet Tracer, IP addressing, subnetting, VLANs, routing, DHCP, ACLs, Linux"),
    ("Development and Testing", "Git, GitHub, Visual Studio Code, Postman, manual testing, API testing, debugging, test cases"),
]
for label, value in skills:
    para = p()
    para.paragraph_format.space_after = Pt(0.5)
    run = para.add_run(f"{label}: ")
    set_font(run, 8.6, bold=True)
    run = para.add_run(value)
    set_font(run, 8.6)

section_heading("Experience")
p("Technical Advisor and Web Programmer | Draftmagazineph.com", style="Resume Role")
p("Team Freelance Project | September 2026 - October 2026", style="Resume Meta")
bullet("Developed a responsive WordPress website from Figma designs and advised on feature feasibility, including magazine and cover publishing behavior.")
bullet("Managed hosting, deployment, Namecheap domain configuration, and SEO work including Google Search Console, sitemaps, metadata, indexing, and page titles.")

p("Web Programmer | Parcinq.com", style="Resume Role")
p("Freelance Paid Client Project | July 2026", style="Resume Meta")
bullet("Developed a responsive WordPress website from Figma designs; gathered client requirements, incorporated feedback, and coordinated revisions.")
bullet("Managed hosting, deployment, domain configuration, and SEO work including Google Search Console, sitemaps, metadata, indexing, and keywords.")

section_heading("Capstone Project")
p("RealEstate360+ | Property Management System", style="Resume Role")
p("Project Leader, Four-Member Team | 2025 - Present | Sta. Maria Realty Corporation", style="Resume Meta")
bullet("Led development and deployment of a property management system that centralizes property records and operations; contributed to backend and frontend development, authentication, billing, dashboards, APIs, and database implementation.")
bullet("Trained and tested SARIMA, Random Forest, and NLP models on client-provided historical data using an 80/20 split for revenue forecasting, tenant classification, and maintenance-priority classification.")
bullet("Coordinated GitHub collaboration, task assignments, work reviews, documentation, client meetings, deadlines, data-integrity troubleshooting, Railway/Supabase deployment, and manual and API testing with Postman.")
awards = p()
awards.paragraph_format.space_after = Pt(1)
run = awards.add_run("Recognition: ")
set_font(run, 8.6, bold=True)
run = awards.add_run("Most Innovative; Runner-Up, Best Capstone; Runner-Up, Best Web Application; Runner-Up, Best Presenter")
set_font(run, 8.6)

section_heading("Education and Certifications")
education = p()
education.paragraph_format.space_after = Pt(0.5)
run = education.add_run("Far Eastern University Institute of Technology | ")
set_font(run, 8.6, bold=True)
run = education.add_run("BS Information Technology, Business Analytics | Expected 2027")
set_font(run, 8.6)

certs = p()
certs.paragraph_format.space_after = Pt(0.5)
run = certs.add_run("Certifications: ")
set_font(run, 8.6, bold=True)
run = certs.add_run("CCST Networking, Linux Essentials, HTML Essentials, Ethical Hacker, IT Customer Support Basics, PMI Project Management Ready")
set_font(run, 8.6)

honors = p()
run = honors.add_run("Honor: ")
set_font(run, 8.6, bold=True)
run = honors.add_run("FEU Tech Dean's Lister (Bronze), 2025")
set_font(run, 8.6)

doc.save(output)
print(output)
