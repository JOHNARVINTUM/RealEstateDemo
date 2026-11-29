from pathlib import Path
from shutil import copy2
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

reference = Path(r"C:\Users\John Arvin\Downloads\EMAIL APPLICATION LETTER (sample).docx")
output = Path(r"C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Internship_Application_Letter.docx")
copy2(reference, output)
doc = Document(output)

# Start with the sample's page system, styles, and package, replacing only its instructional body.
doc._body.clear_content()

def add_paragraph(text="", bold=False, size=11, alignment=None, after=Pt(6)):
    p = doc.add_paragraph()
    if alignment is not None:
        p.alignment = alignment
    p.paragraph_format.space_after = after
    run = p.add_run(text)
    run.bold = bold
    run.font.name = "Verdana"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Verdana")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Verdana")
    run.font.size = Pt(size)
    return p

add_paragraph("E MAIL APPLICATION LETTER", bold=True, size=12, after=Pt(10))
add_paragraph("EMAIL SUBJECT", bold=True, size=10, after=Pt(0))
add_paragraph("FEU Tech - John Arvin Tumbagahon - Internship Application - BSIT Business Analytics", size=10, after=Pt(12))

add_paragraph("TO: [Industry Partner Email Address]", size=10, after=Pt(0))
add_paragraph("CC: sc_ialap@feutech.edu.ph", size=10, after=Pt(12))

add_paragraph("Dear Hiring Manager,", after=Pt(10))

add_paragraph(
    "Greetings from Green and Gold.",
    after=Pt(10),
)
add_paragraph(
    "I am John Arvin Tumbagahon, a fourth-year student at FEU Institute of Technology, "
    "taking up Bachelor of Science in Information Technology with a specialization in Business Analytics. "
    "I am writing to apply for an internship opportunity in your company as part of my undergraduate requirements.",
    alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
    after=Pt(10),
)
add_paragraph(
    "I can contribute hands-on experience in application development, technical troubleshooting, networking, "
    "databases, web development, and project coordination. As project leader of a four-member capstone team, "
    "I helped develop and deploy a property management system for Sta. Maria Realty Corporation. I also have "
    "experience with testing, GitHub collaboration, WordPress development, hosting, domain configuration, and SEO.",
    alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
    after=Pt(10),
)
add_paragraph(
    "Attached is my resume for your reference. I would welcome the opportunity to discuss how my skills and "
    "willingness to learn can support your team. My GitHub profile is available at github.com/JOHNARVINTUM.",
    alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
    after=Pt(12),
)
add_paragraph("Thank you for your time and consideration.", after=Pt(16))
add_paragraph("Sincerely,", after=Pt(18))
add_paragraph("John Arvin Tumbagahon", bold=True, after=Pt(0))
add_paragraph("BS Information Technology - Business Analytics", size=10, after=Pt(0))
add_paragraph("FEU Institute of Technology", size=10, after=Pt(0))
add_paragraph("GitHub: github.com/JOHNARVINTUM", size=10, after=Pt(0))

doc.save(output)
print(output)
