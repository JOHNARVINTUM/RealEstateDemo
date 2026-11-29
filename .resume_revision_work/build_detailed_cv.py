from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

doc=Document()
s=doc.sections[0]
s.top_margin=s.bottom_margin=Inches(.7)
s.left_margin=s.right_margin=Inches(.75)
normal=doc.styles['Normal']; normal.font.name='Arial'; normal.font.size=Pt(10.5)
normal.font.color.rgb=RGBColor(0,0,0)
normal.paragraph_format.space_after=Pt(3)
normal.paragraph_format.line_spacing=1.05

def p(text='', bold=False, italic=False, size=None, after=3):
    x=doc.add_paragraph(); x.paragraph_format.space_after=Pt(after)
    r=x.add_run(text); r.bold=bold; r.italic=italic
    if size: r.font.size=Pt(size)
    return x
def section(text):
    x=p(text.upper(),True,size=11,after=4); x.paragraph_format.space_before=Pt(9); x.paragraph_format.keep_with_next=True
    b=OxmlElement('w:pBdr'); q=OxmlElement('w:bottom')
    for k,v in [('val','single'),('sz','4'),('space','2'),('color','000000')]: q.set(qn('w:'+k),v)
    b.append(q); x._p.get_or_add_pPr().append(b)
def role(name,detail):
    x=p(name,True,after=1); x.paragraph_format.keep_with_next=True
    x=p(detail,italic=True,after=3); x.paragraph_format.keep_with_next=True
def bullet(text):
    x=p('•  '+text,after=2); x.paragraph_format.left_indent=Inches(.22); x.paragraph_format.first_line_indent=Inches(-.16)
def labeled(label,text):
    x=doc.add_paragraph(); x.paragraph_format.space_after=Pt(2); r=x.add_run(label+': '); r.bold=True; x.add_run(text)

x=p('JOHN ARVIN S. TUMBAGAHON',True,size=17,after=2); x.alignment=WD_ALIGN_PARAGRAPH.CENTER
x=p('Mandaluyong City | +63 921 942 9503 | jstumbagahon@fit.edu.ph',size=9.5,after=1); x.alignment=WD_ALIGN_PARAGRAPH.CENTER
x=p('GitHub: github.com/JOHNARVINTUM',size=9.5,after=3); x.alignment=WD_ALIGN_PARAGRAPH.CENTER
section('Professional profile')
p('Information Technology student specializing in Business Analytics with hands-on experience in application development, technical troubleshooting, networking, databases, web development, software testing, deployment, and project coordination. Led a four-member capstone team delivering a property management system for a real client, and completed client-facing freelance website projects. Interested in application support, systems support, quality assurance, networking, and business systems.')
section('Education')
role('Far Eastern University Institute of Technology','Bachelor of Science in Information Technology, specialization in Business Analytics | Expected 2027')
bullet("FEU Tech Dean's Lister (Bronze), 2025.")
section('Technical skills')
labeled('Programming and web','Python, JavaScript, PHP, SQL, Java, C++, HTML, CSS; Django, Laravel, WordPress.')
labeled('Databases and deployment','MySQL, PostgreSQL, Supabase, Railway; database design and data-integrity troubleshooting.')
labeled('Networking and systems','Cisco Packet Tracer, IP addressing, subnetting, VLANs, routing, DHCP, access control lists, switches and routers; Linux commands, permissions, files, directories, and package installation.')
labeled('Development and testing','Git, GitHub, Visual Studio Code, Postman, manual testing, API testing, debugging, test cases, use cases, and swimlane diagrams.')
labeled('Other tools','Figma, Google Colab, Microsoft Excel, Microsoft 365, Microsoft Power Apps, Resend.')
labeled('Project and client work','Task assignment, work review, feature planning, documentation, client communication, hosting, domain configuration, and search engine optimization.')
section('Capstone project')
role('RealEstate360+ | Property Management System','Project Leader, four-member team | 2025–Present | Client: Sta. Maria Realty Corporation | RealEstate360+.site')
bullet('Lead a four-member team developing and deploying a system intended to centralize property records and operations; assign tasks, review work, plan features, coordinate deadlines, and manage GitHub collaboration.')
bullet('Contribute to backend and frontend development, authentication, billing, payments, dashboards, APIs, and database implementation. Participate in database design and investigate data-integrity issues.')
bullet('Train and test models using client-provided historical data and an 80/20 training and testing split: SARIMA for three-month revenue forecasting and Random Forest for tenant classification. Apply NLP to maintenance issue categorization and priority classification.')
bullet('Carry out manual and API testing with Postman, debugging, test-case preparation, use-case and swimlane documentation, and Railway and Supabase deployment. Participate in client meetings, project documentation, paper reviews, and system presentations.')
bullet('Team recognition: Most Innovative; Runner-Up, Best Capstone; Runner-Up, Best Web Application. Individual recognition: Runner-Up, Best Presenter, 2026.')
section('Freelance experience')
role('Technical Advisor and Web Programmer | Draftmagazineph.com','Team Freelance Project | September–October 2026')
bullet('Developed a responsive WordPress website from Figma designs and advised on the feasibility and behavior of proposed features, including magazine and cover publishing.')
bullet('Managed hosting, deployment, Namecheap domain configuration, and SEO activities including Google Search Console, sitemap submission, metadata, indexing, keywords, and page titles and descriptions.')
role('Web Programmer | Parcinq.com','Freelance paid client project | July 2026')
bullet('Developed a responsive WordPress website from Figma designs; communicated with the client to gather requirements, incorporate feedback, and coordinate revisions.')
bullet('Managed website hosting, deployment, Namecheap domain configuration, and SEO activities including Google Search Console, sitemap submission, metadata, indexing, keywords, and page titles and descriptions.')
section('Certifications')
bullet('Cisco Certified Support Technician (CCST) Networking — Cisco Networking Academy, 2025.')
bullet('Linux Essentials — Cisco Networking Academy, 2025.')
bullet('PMI Project Management Ready — Project Management Institute, 2026.')
bullet('HTML Essentials — Cisco, 2026.')
bullet('Ethical Hacker — Cisco, 2026.')
bullet('IT Customer Support Basics — Cisco Networking Academy, 2026.')
bullet('Prompt Like an Engineer — Cisco, 2026.')
section('Selected seminars and training')
bullet('Microsoft Power Platform for Beginners — Apps, Automate & BI, Koenig Solutions, September 2026.')
bullet('AWS Discovery Day — Generative AI Essentials for Business and Technical Decision Makers, Koenig Solutions, September 2026.')
bullet('Accenture CMP Roadshow, FEU Institute of Technology, October 2026.')
bullet('TICaP v21.0: To the Future and Beyond, FEU Institute of Technology, October 2026.')
section('Leadership and organizational experience')
role('FEU AITS (Alliance of Information Technology)','Junior Officer, Documentation | 2024–2025')
role('Future Forward: Exploring Emerging Technologies and Their Impact on Society','Committee Officer (Documentation)')
role('TICaP v21.0','Documentation Officer | 2026')

# Add the earlier school immediately after the university and its honor.
paragraphs=doc.paragraphs
anchor=next(x for x in paragraphs if "FEU Tech Dean's Lister" in x.text)
school=p('San Felipe Neri Catholic School',True,after=1)
school.paragraph_format.keep_with_next=True
detail=p('2011–2022 | Graduated with Honors | Best Research Paper',italic=True,after=3)
anchor._p.addnext(school._p)
school._p.addnext(detail._p)

doc.save(r'C:\Users\John Arvin\Downloads\RealEstateDemo\John_Arvin_Tumbagahon_Detailed_CV_Updated.docx')
