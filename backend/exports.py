"""Document and structured requirements exporters (PDF, DOCX, CSV, JSON, Markdown)."""
import csv
import io
import json
import os
import time

from brief import build_structured_brief, format_brief_text


def _find_unicode_fonts():
    candidates = [
        (os.getenv("PDF_FONT", ""), os.getenv("PDF_FONT_BOLD", "")),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
        (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
        (r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf"),
    ]
    for regular, bold in candidates:
        if regular and os.path.exists(regular):
            return regular, bold if (bold and os.path.exists(bold)) else None
    return None, None


def _project_brief_bundle(project: dict) -> tuple[dict, str]:
    data = project.get("data") or {}
    items = data.get("items") or []
    structured = build_structured_brief(
        name=project.get("name", "Untitled Project"),
        project_type=data.get("project_type") or project.get("project_type") or "other",
        text=data.get("text", ""),
        items=items,
        overview=data.get("overview", "") or (data.get("brief", "") if not items else ""),
        objectives=data.get("objectives") or [],
        contradictions=data.get("contradictions") or [],
        pending_conflicts=(data.get("review") or {}).get("conflicts") or [],
        confidence=data.get("overall_confidence"),
        confidence_explanation=data.get("confidence_explanation", ""),
    )
    text = data.get("brief") or format_brief_text(structured)
    return structured, text


def export_pdf(project: dict) -> bytes:
    from fpdf import FPDF

    structured, _ = _project_brief_bundle(project)
    regular_font, bold_font = _find_unicode_fonts()

    class BriefPDF(FPDF):
        def footer(self):
            self.set_y(-13)
            self.set_font(self._body_font, size=8)
            self.set_text_color(110, 118, 129)
            self.cell(0, 8, f"reasonX AI Brief  •  Page {self.page_no()}", align="R")

    pdf = BriefPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf._body_font = "u" if regular_font else "helvetica"

    if regular_font:
        pdf.add_font("u", "", regular_font)
        if bold_font:
            pdf.add_font("u", "B", bold_font)
        else:
            pdf.add_font("u", "B", regular_font)

    def safe(s: str) -> str:
        if regular_font:
            return s
        return s.replace("₹", "Rs ").replace("—", "-").replace("•", "*").encode("latin-1", "replace").decode("latin-1")

    def mc(h: float, text_str: str) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, h, safe(text_str), new_x="LMARGIN", new_y="NEXT")

    pdf.add_page()
    pdf.set_font(pdf._body_font, "B", 18)
    pdf.set_text_color(27, 33, 48)
    mc(9, structured["title"])

    pdf.set_font(pdf._body_font, "", 10)
    pdf.set_text_color(80, 90, 105)
    meta_line = f"Project Type: {structured['project_type']}   |   Exported: {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}"
    if structured.get("confidence") is not None:
        meta_line += f"   |   Confidence: {int(round(structured['confidence'] * 100))}%"
    mc(6, meta_line)
    if structured.get("confidence_explanation"):
        pdf.set_font(pdf._body_font, "", 9)
        mc(5, structured["confidence_explanation"])
    pdf.ln(4)

    for sec in structured["sections"]:
        pdf.set_font(pdf._body_font, "B", 12)
        pdf.set_text_color(67, 56, 202)
        mc(7, sec["title"])
        pdf.set_font(pdf._body_font, "", 10)
        pdf.set_text_color(27, 33, 48)

        if "content" in sec:
            mc(5.5, sec["content"])
        elif "questions" in sec:
            qs = sec["questions"]
            if qs:
                for idx, q in enumerate(qs, 1):
                    mc(5.5, f"{idx}. [{q['impact']}] {q['question']} (re: {q['point']})")
            else:
                mc(5.5, sec["empty_note"])
        elif "contradictions" in sec:
            cs = sec["contradictions"]
            if cs:
                for idx, c in enumerate(cs, 1):
                    detail = c["description"]
                    if c.get("quote_a") or c.get("quote_b"):
                        detail += f' ("{c.get("quote_a") or "?"}" vs "{c.get("quote_b") or "?"}")'
                    mc(5.5, f"{idx}. {detail} — {c.get('question', '')}")
            else:
                mc(5.5, sec["empty_note"])
        else:
            items = sec.get("items") or []
            if items:
                for item in items:
                    if isinstance(item, str):
                        mc(5.5, f"• {item}")
                    else:
                        tag = (item.get("status") or "unclear").upper()
                        line = f"• [{tag}] {item.get('point', '')}"
                        if item.get("quote"):
                            line += f' ("{item["quote"]}")'
                        if item.get("notes"):
                            line += f" — Note: {item['notes']}"
                        mc(5.5, line)
            else:
                mc(5.5, sec["empty_note"])
        pdf.ln(3)

    return bytes(pdf.output())


def export_docx(project: dict) -> bytes:
    from docx import Document

    structured, _ = _project_brief_bundle(project)
    doc = Document()
    doc.add_heading(structured["title"], 0)
    meta = f"Project Type: {structured['project_type']}"
    if structured.get("confidence") is not None:
        meta += f" | Confidence: {int(round(structured['confidence'] * 100))}%"
    doc.add_paragraph(meta)
    if structured.get("confidence_explanation"):
        doc.add_paragraph(structured["confidence_explanation"])

    for sec in structured["sections"]:
        doc.add_heading(sec["title"], level=2)
        if "content" in sec:
            doc.add_paragraph(sec["content"])
        elif "questions" in sec:
            qs = sec["questions"]
            if qs:
                for idx, q in enumerate(qs, 1):
                    doc.add_paragraph(f"{idx}. [{q['impact']}] {q['question']} (re: {q['point']})")
            else:
                doc.add_paragraph(sec["empty_note"])
        elif "contradictions" in sec:
            cs = sec["contradictions"]
            if cs:
                for idx, c in enumerate(cs, 1):
                    detail = c["description"]
                    if c.get("quote_a") or c.get("quote_b"):
                        detail += f' ("{c.get("quote_a") or "?"}" vs "{c.get("quote_b") or "?"}")'
                    doc.add_paragraph(f"{idx}. {detail} — {c.get('question', '')}")
            else:
                doc.add_paragraph(sec["empty_note"])
        else:
            items = sec.get("items") or []
            if items:
                for item in items:
                    if isinstance(item, str):
                        doc.add_paragraph(item, style="List Bullet")
                    else:
                        tag = (item.get("status") or "unclear").upper()
                        line = f"[{tag}] {item.get('point', '')}"
                        if item.get("quote"):
                            line += f' — Quote: "{item["quote"]}"'
                        if item.get("notes"):
                            line += f" (Note: {item['notes']})"
                        doc.add_paragraph(line, style="List Bullet")
            else:
                doc.add_paragraph(sec["empty_note"])

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def export_csv(project: dict) -> bytes:
    data = project.get("data") or {}
    items = data.get("items") or []
    sources = data.get("sources") or []
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "Requirement", "Status", "Category", "Impact", "Origin",
        "Source Message", "Source Quote", "Confidence", "Question", "Notes", "Resolved",
    ])
    for i in items:
        src_idx = i.get("source", 0)
        src_label = "Original request" if src_idx == 0 else (f"Client reply #{src_idx}" if src_idx > 0 else "Manual")
        if 0 <= src_idx < len(sources):
            src_label += f" ({sources[src_idx][:60]})"
        writer.writerow([
            i.get("id", ""),
            i.get("point", ""),
            i.get("status", ""),
            i.get("category", "functional"),
            i.get("impact", ""),
            i.get("origin", ""),
            src_label,
            i.get("quote") or "",
            f"{int(round(i['confidence'] * 100))}%" if i.get("confidence") is not None else "",
            i.get("question") or "",
            i.get("notes") or i.get("note") or "",
            "Yes" if i.get("resolved") or i.get("status") in ("confirmed", "resolved") else "No",
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_json_bundle(project: dict) -> bytes:
    structured, brief_txt = _project_brief_bundle(project)
    payload = {
        "project_id": project.get("id"),
        "name": project.get("name"),
        "status": project.get("status"),
        "project_type": project.get("project_type"),
        "updated": project.get("updated"),
        "structured_brief": structured,
        "brief_text": brief_txt,
        "data": project.get("data"),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def export_markdown(project: dict) -> bytes:
    structured, brief_txt = _project_brief_bundle(project)
    return brief_txt.encode("utf-8")
