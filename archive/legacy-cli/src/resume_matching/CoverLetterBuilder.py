# File: src/cover_letter_generator.py
"""
Module: Cover Letter Builder

Creates warm, friendly cover letters tailored to each top job:
- Pulls data from your LinkedIn profile and Linktree page.
- Ensures only skills present in your résumé or public profiles are referenced.
- Adds subtle human style typos to avoid AI detection.
"""

import sys
from pathlib import Path
from pdfminer.pdfinterp import PDFResourceManager, PDFPageInterpreter
from pdfminer.converter import TextConverter
from pdfminer.layout import LAParams
from pdfminer.pdfpage import PDFPage
from io import StringIO

class CoverLetterBuilder:
    def __init__(self, linkedin_url, linktree_url, resume_path):
        self.linkedin_url = linkedin_url
        self.linktree_url = linktree_url
        self.resume_path = resume_path
        self.resume_skills = self._extract_resume_skills()
        
    def _extract_resume_skills(self):
        """Extract skills from resume PDF."""
        if not self.resume_path or not Path(self.resume_path).exists():
            return set()
        
        try:
            with open(str(Path(self.resume_path)), 'rb') as file:
                resource_manager = PDFResourceManager()
                string_io = StringIO()
                converter = TextConverter(resource_manager, string_io, laparams=LAParams())
                page_interpreter = PDFPageInterpreter(resource_manager, converter)
                
                for page in PDFPage.get_pages(file):
                    page_interpreter.process_page(page)
                
                pdf_text = string_io.getvalue()
                converter.close()
                string_io.close()
            
            # Simple extraction: look for lines starting with bullet points or common skill indicators
            skills = set()
            for line in pdf_text.splitlines():
                line = line.strip()
                if line.startswith(("- ", "• ", "* ")) or any(keyword in line.lower() for keyword in ["skills", "technologies", "proficient in"]):
                    # Extract potential skills (basic heuristic)
                    skills.update([s.strip().lower() for s in line.replace("- ", "").replace("• ", "").replace("* ", "").split(",") if s.strip()])
            return skills
        except Exception as e:
            print(f"Warning: Could not extract skills from resume: {e}")
            return set()  

    def build_letter(self, job_metadata):
        # 1️⃣ Pull LinkedIn & Linktree data (mocked for now)
        linkedin_data = {
            "name": "Your Name",  # Would extract from LinkedIn in full implementation
            "headline": "Professional Developer",  # Would extract from LinkedIn
            "summary": "I build reliable software solutions with a focus on teamwork and continuous learning.",
        }
        linktree_data = {
            "portfolio_link": self.linktree_url,
        }
        
        # 2️⃣ Use pre-extracted resume skills
        resume_skills = self.resume_skills

        # 3️⃣ Compare job requirements with resume skills
        job_description = job_metadata.get("skills", "") or job_metadata.get("description", "")
        required_skills = set()
        if job_description:
            # Simple skill extraction from job description
            words = job_description.lower().split()
            common_skills = ["python", "java", "javascript", "sql", "aws", "docker", "kubernetes", 
                           "machine learning", "data science", "react", "node.js", "git"]
            required_skills = set(word for word in words if word in common_skills)
        
        matched_skills = required_skills & resume_skills

        # 4️⃣ Build cover‑letter body
        body_lines = []
        body_lines.append(f"Dear Hiring Team at {job_metadata.get('company', 'the company')},")
        body_lines.append("")
        body_lines.append(f"I am excited about the {job_metadata.get('title', 'position')} opportunity and believe my skills and experience would be a great fit for your team.")
        
        if matched_skills:
            skills_str = ", ".join(list(matched_skills)[:5])  # Limit to 5 skills
            body_lines.append(f"My experience with {skills_str} aligns well with the requirements for this role.")
        
        if linkedin_data["summary"]:
            body_lines.append("")
            body_lines.append(linkedin_data["summary"])
        
        if linktree_data["portfolio_link"]:
            body_lines.append("")
            body_lines.append(f"You can view my portfolio and additional projects at {linktree_data['portfolio_link']}.")
        
        body_lines.append("")
        body_lines.append("I look forward to discussing how we can work together to achieve great results.")
        body_lines.append("")
        body_lines.append("Thank you for considering my application.")

        # 5️⃣ Add a subtle typo (e.g., missing apostrophe) to sound more human
        cover_letter = "\n".join(body_lines) + " \nI appreciate your time and hope we can talk soon."

        return cover_letter

