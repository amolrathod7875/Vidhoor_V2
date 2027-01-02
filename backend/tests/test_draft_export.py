from io import BytesIO

from docx import Document
from pypdf import PdfReader


def test_exports_preserve_missing_field_markers_and_full_disclaimer():
    from services.draft_exporter import render_draft_docx_bytes, render_draft_pdf_bytes

    content = "Application for **[CLIENT NAME]** at [COURT ADDRESS]."
    disclaimer = "Review the fields. " + "Synthetic reminder. " * 15 + "Final verification required."
    pdf = PdfReader(BytesIO(render_draft_pdf_bytes("Synthetic draft", content, disclaimer)))
    pdf_text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
    docx = Document(BytesIO(render_draft_docx_bytes("Synthetic draft", content, disclaimer)))
    docx_text = "\n".join(paragraph.text for paragraph in docx.paragraphs)
    for text in (pdf_text, docx_text):
        assert "[CLIENT NAME]" in text
        assert "[COURT ADDRESS]" in text
        assert "Final verification required." in text


def test_multilingual_export_preserves_docx_and_refuses_lossy_pdf(app_client, sqlite_repo):
    body = "नमुना अर्ज [नाव]"
    sqlite_repo.save_user_draft("synthetic-alice", "draft-export", None, "custom", "Synthetic", body)
    headers = {"Authorization": "Bearer alice-token"}
    path = "/api/drafts/draft-export/export"
    pdf = app_client.get(path + "?format=pdf", headers=headers)
    assert pdf.status_code == 422
    assert "DOCX" in pdf.json()["detail"]
    docx = app_client.get(path + "?format=docx", headers=headers)
    assert docx.status_code == 200
    assert docx.headers["Cache-Control"] == "no-store"
    document = Document(BytesIO(docx.content))
    assert body in [item.text for item in document.paragraphs]
