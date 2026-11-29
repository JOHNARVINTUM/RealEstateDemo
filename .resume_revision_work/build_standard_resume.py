from pathlib import Path
from shutil import copy2
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt

source = Path(r"C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Resume.docx")
output = Path(r"C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Resume_Updated.docx")
copy2(source, output)
doc = Document(output)

def replace_paragraph(index, text):
    p = doc.paragraphs[index]
    p.clear()
    run = p.add_run(text)
    # Preserve the resume's consistent Arial styling while retaining the original paragraph layout.
    run.font.name = "Arial"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    if index == 0:
        run.font.bold = True
        run.font.size = Pt(16)
    elif p.style.name == "Heading 1":
        run.font.bold = True
        run.font.size = Pt(10)
    elif index in (14, 18, 23, 30):
        run.font.bold = True
        run.font.size = Pt(10)
    else:
        run.font.size = Pt(9)

replacements = {
    1: "BS Information Technology | Business Analytics",
    2: "Mandaluyong City | +63 921 942 9503 | jstumbagahon@fit.edu.ph | GitHub: github.com/JOHNARVINTUM",
    4: (
        "Entry-level IT and Business Analytics candidate with hands-on experience in application development, "
        "technical troubleshooting, networking, databases, web development, software testing, and deployment. "
        "Led a four-member capstone team developing and deploying RealEstate360+ for Sta. Maria Realty Corporation. "
        "Brings client-facing freelance web experience, GitHub collaboration, SQL database work, and strong interest "
        "in application support, systems support, QA, networking, and business systems roles."
    ),
    11: "Tools: Railway, Resend, Figma, Google Colab, Microsoft Excel, Microsoft 365, Microsoft Power Apps",
    16: (
        "Developed a responsive WordPress website from Figma designs and advised the team on feature feasibility, "
        "including magazine and cover publishing behavior."
    ),
    17: (
        "Managed hosting, deployment, Namecheap domain configuration, and SEO work including Google Search Console, "
        "sitemaps, metadata, indexing, keywords, and page titles and descriptions."
    ),
    20: (
        "Developed a responsive WordPress website from Figma designs; gathered requirements directly from the client, "
        "incorporated feedback, and coordinated revisions."
    ),
    21: (
        "Managed hosting, deployment, Namecheap domain configuration, and SEO work including Google Search Console, "
        "sitemaps, metadata, indexing, keywords, and page titles and descriptions."
    ),
    24: "Project Leader, 4-Member Team | 2025 - Present | Sta. Maria Realty Corporation | RealEstate360+.site",
    26: (
        "Lead a four-member team building and deploying a property management system that centralizes property records "
        "and operations; contribute to backend and frontend development, authentication, billing, payments, dashboards, APIs, and database implementation."
    ),
    27: (
        "Trained and tested models on client-provided historical data using an 80/20 split: SARIMA for three-month revenue forecasting, "
        "Random Forest for tenant classification, and NLP for maintenance issue categorization and priority classification."
    ),
    28: (
        "Coordinate task assignments, GitHub collaboration, work reviews, feature planning, documentation, client meetings, and deadlines; "
        "contribute to data-integrity troubleshooting, Railway/Supabase deployment, manual and API testing with Postman, debugging, test cases, and process documentation."
    ),
    31: "Bachelor of Science in Information Technology, Specialization in Business Analytics | Expected 2027",
    33: "Cisco Certifications: CCST Networking (2025) | Linux Essentials (2025) | HTML Essentials (2026)",
    34: "Cisco Certifications: Ethical Hacker (2026) | IT Customer Support Basics (2026)",
    35: "PMI Project Management Ready - Project Management Institute | 2026",
    36: (
        "Honors: 2026 - RealEstate360+: Most Innovative; Runner-Up, Best Capstone; Runner-Up, Best Web Application. "
        "Individual: Runner-Up, Best Presenter. FEU Tech Dean's Lister (Bronze), 2025."
    ),
}

for index, value in replacements.items():
    replace_paragraph(index, value)

doc.save(output)
print(output)
