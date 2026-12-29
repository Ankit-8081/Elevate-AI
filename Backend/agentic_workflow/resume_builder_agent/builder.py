from langgraph.graph import StateGraph, START, END
from typing import List, Dict, TypedDict, Annotated
from operator import add
from langchain_groq import ChatGroq
import os
import re
import html
from string import Template
from dotenv import load_dotenv

load_dotenv()

llm = ChatGroq(
    model="openai/gpt-oss-120b",
    api_key=os.getenv("GROQ_API_KEY"),
    temperature=0
)

SYSTEM_PROMPT = """You are an expert resume writer. Turn the user's data into the body of a one-page, ATS-friendly resume.

Return only the HTML that goes inside <body>: no <html>, <head>, <style> or <script>, no code fences, no explanations.
The page already has a stylesheet. Use exactly this structure and these class names, and add no styling of your own
(only if the user's instruction asks for a visual change, use a small inline style).

<h1>FULL NAME IN CAPITALS</h1>
<p class="contact">phone • <a href="mailto:EMAIL">EMAIL</a> • <a href="https://...">linkedin.com/in/...</a> • <a href="https://...">github.com/...</a></p>

<h2>Summary</h2>   (only if the user wrote a summary)
<p>...</p>

<h2>Education</h2>
<div class="row"><span><b>Institution</b></span><span>City, Country</span></div>
<div class="row"><span><i>Degree (CGPA: 9.0 / 10.0)</i></span><span>Aug 2024 – May 2028</span></div>
(Scores: CGPA is out of 10, GPA out of 5, percentages are written like 84%.)

<h2>Experience</h2>
<div class="row"><span><b>Role</b></span><span>Dates</span></div>
<div class="row"><span><i>Company</i></span><span>Location</span></div>
<ul><li>What was done, with <b>key numbers</b> in bold.</li></ul>

<h2>Projects</h2>
<div class="row"><span><b>Name</b> | <i>Technologies</i></span><span><a href="https://...">GitHub</a></span></div>
<ul><li>...</li></ul>

<h2>Technical Skills</h2>
<p><b>Category:</b> skill, skill</p>

<h2>Achievements &amp; Certifications</h2>
<ul><li><b>Label:</b> ...</li></ul>

Rules:
Use only facts from the user's data. Never invent employers, numbers, links, dates or locations.
Leave out any section, line or link that has no data. Put spoken languages under Achievements & Certifications.
Keep it to one A4 page: at most three short bullets for each experience or project."""

# The default resume style. The server adds it, so every resume looks the same.
PAGE = """<!DOCTYPE html><html lang="en">
<head>
<meta charset="utf-8">
<title>$title</title>
<style>
  @page { size: A4; margin: 21mm 23.4mm 20mm; }
  body { font: 9.1pt/1.25 "Times New Roman", Tinos, "Liberation Serif", serif; color: #111827; background: #fff; max-width: 163mm; margin: 0 auto; }
  h1 { text-align: center; font-size: 13.9pt; line-height: 1.2; margin: 0; }
  .contact { text-align: center; }
  h2 { font-size: 9.6pt; text-transform: uppercase; border-bottom: 0.75pt solid #111827; margin: 5pt 0 2.7pt; }
  p { margin: 0; }
  a { color: #1d4ed8; text-decoration: none; }
  .row { display: flex; justify-content: space-between; gap: 10px; break-after: avoid; }
  .row > span:last-child { white-space: nowrap; }
  .row + .row { margin-top: 0.5pt; }
  ul { margin: 1.5pt 0 4pt; padding-left: 13pt; }
  li { margin-bottom: 1.2pt; }
  .dl-btn { position: fixed; right: 24px; bottom: 24px; background: #111827; color: #fff; border: 0; border-radius: 2px; padding: 10px 20px; font: 12px "Times New Roman", serif; cursor: pointer; }
  @media print { .dl-btn { display: none; } }
</style>
</head>
<body>
<button class="dl-btn" onclick="window.print()">Download PDF</button>
$body
</body>
</html>"""


def as_page(reply: str, name: str) -> str:
    """Put the model's reply into the default style, even if it sent a whole page or code fences."""
    body = re.sub(r"^```(?:html)?\s*|\s*```$", "", reply.strip())
    found = re.search(r"<body[^>]*>(.*)</body>", body, re.S | re.I)
    body = found.group(1) if found else body
    body = re.sub(r"<(style|script|button)\b.*?</\1>", "", body, flags=re.S | re.I)
    title = html.escape(f"{name} - Resume" if name else "Resume")
    return Template(PAGE).substitute(title=title, body=body.strip())


class ResumeState(TypedDict):
    messages: Annotated[List[dict], add]
    user_input: Dict


def generate_html_code(state: ResumeState):
    messages = state["messages"]
    user_data = state["user_input"]
    messages = messages + [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Generate a resume using this data:\n{user_data}"
        }
    ]
    response = llm.invoke(messages)
    return {
        "messages": [
            {"role": "assistant", "content": response.content}
        ]
    }
def build_graph():
    builder = StateGraph(ResumeState)
    builder.add_node("generate_html_code", generate_html_code)
    builder.add_edge(START, "generate_html_code")
    builder.add_edge("generate_html_code", END)
    return builder.compile()