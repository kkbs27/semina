import os
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate


@lru_cache(maxsize=1)
def korean_fonts() -> tuple[str, str]:
    directory = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    regular, bold = directory / "malgun.ttf", directory / "malgunbd.ttf"
    if regular.exists() and bold.exists():
        pdfmetrics.registerFont(TTFont("CallMalgun", str(regular)))
        pdfmetrics.registerFont(TTFont("CallMalgunBold", str(bold)))
        return "CallMalgun", "CallMalgunBold"
    pdfmetrics.registerFont(UnicodeCIDFont("HYSMyeongJo-Medium"))
    return "HYSMyeongJo-Medium", "HYSMyeongJo-Medium"


def make_record_pdf(
    basic: list[tuple[str, str]],
    evidence: list[tuple[str, str]],
    turns: list[dict],
    asked: list[str],
    notes: str,
    recommendations: list[str],
) -> bytes:
    regular, bold = korean_fonts()
    body = ParagraphStyle("CallBody", fontName=regular, fontSize=10, leading=15, spaceAfter=4, wordWrap="CJK")
    title = ParagraphStyle("CallTitle", parent=body, fontName=bold, fontSize=22, leading=30, spaceAfter=13)
    section = ParagraphStyle(
        "CallSection", parent=body, fontName=bold, fontSize=13, leading=18,
        spaceBefore=9, keepWithNext=True, textColor=colors.HexColor("#006357"),
    )
    story = [Paragraph("카드사 조사 상담 기록", title)]

    def block(heading: str, lines: list[str]) -> None:
        story.append(Paragraph(heading, section))
        for line in lines or ["기록 없음"]:
            story.append(Paragraph(escape(line).replace("\n", "<br/>"), body))

    block("상담 기본정보", [f"{label} · {value or '기록 없음'}" for label, value in basic])
    block("사전 조사", [f"{label}\n{value or '기록 없음'}" for label, value in evidence])
    block("회원 발화", [f"{turn['time']} · {turn['text']}" for turn in turns])
    block("진행한 질문", [f"{index}. {item}" for index, item in enumerate(asked, 1)])
    block("최근 AI 제안", [f"{index}. {item}" for index, item in enumerate(recommendations, 1)])
    block("확인한 사실 및 처리 근거", [notes] if notes.strip() else [])
    output = BytesIO()
    doc = SimpleDocTemplate(
        output, title="카드사 조사 상담 기록", pagesize=A4,
        leftMargin=43, rightMargin=43, topMargin=43, bottomMargin=42,
    )
    doc.build(story)
    return output.getvalue()
