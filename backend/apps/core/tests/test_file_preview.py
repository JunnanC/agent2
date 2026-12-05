from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.core.files import FileDownloadView


class FilePreviewTests(TestCase):
    def test_merged_word_table_preserves_columns_and_vertical_spans(self):
        from zipfile import ZipFile

        from apps.reports.docx_preview import preview_html
        from apps.reports.word_review import WORD

        content = BytesIO()
        with ZipFile(content, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", f'''<w:document xmlns:w="{WORD}">
              <w:body><w:tbl><w:tblGrid><w:gridCol w:w="1000"/>
                <w:gridCol w:w="3000"/><w:gridCol w:w="4000"/></w:tblGrid>
                <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/>
                  <w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>宽正文</w:t>
                  </w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>第三列</w:t></w:r></w:p>
                </w:tc></w:tr><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/>
                  <w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p><w:r>
                  <w:t>第二行</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>''')
        html = preview_html(content.getvalue(), "合并表格")
        assert '<td colspan="2" rowspan="2">' in html
        assert html.count("<td ") == 3
        assert 'width:12.500%' in html and 'width:37.500%' in html
        assert 'width:50.000%' in html and "宽正文" in html

    def response(self, media_type, preview):
        request = APIRequestFactory().get("/files/token", {"preview": "1"} if preview else {})
        request = FileDownloadView().initialize_request(request)
        request.user = SimpleNamespace(public_id="student")
        request.portal = "USER"
        asset = SimpleNamespace(
            media_type=media_type,
            bucket="b",
            object_key="k",
            object_version="",
            original_name="report.pdf",
        )
        with (
            patch(
                "apps.core.files.get_download_target", return_value=(SimpleNamespace(pk=1), asset)
            ),
            patch("apps.core.files.consume_download_grant") as consume,
            patch("apps.core.files.object_storage") as storage,
        ):
            storage.return_value.open_object.return_value = SimpleNamespace(
                body=BytesIO(b"report"), content_length=6
            )
            response = FileDownloadView().get(request, "token")
            called = consume.called
        return response, called

    def test_pdf_preview_is_inline_and_download_is_attachment(self):
        for preview, disposition in ((True, "inline"), (False, "attachment")):
            response, consumed = self.response("application/pdf", preview)
            assert response["Content-Disposition"].startswith(disposition)
            assert response["Content-Security-Policy"].startswith("sandbox")
            assert response["Cache-Control"] == "private, no-store"
            assert consumed
            assert b"".join(response.streaming_content) == b"report"
            response.close()

    def test_active_content_cannot_preview_and_does_not_consume_grant(self):
        response, consumed = self.response("text/html", True)
        assert response.status_code == 415
        assert not consumed

    def test_docx_preview_is_passive_html_and_download_keeps_original(self):
        from apps.experiments.tests.test_direct_experiment import word_file
        from apps.reports.docx_preview import DOCX

        with patch("apps.reports.word_review.asset_bytes", return_value=word_file()):
            response, consumed = self.response(DOCX, True)
        assert response.status_code == 200 and consumed
        assert b"Report evidence" in response.content
        assert response["Content-Type"].startswith("text/html")
        assert "default-src 'none'" in response["Content-Security-Policy"]
        response, consumed = self.response(DOCX, False)
        assert consumed and response["Content-Disposition"].startswith("attachment")
        response.close()

    def test_corrupt_word_does_not_consume_preview_grant(self):
        from apps.reports.docx_preview import DOCX

        with patch("apps.reports.word_review.asset_bytes", return_value=b"broken"):
            response, consumed = self.response(DOCX, True)
        assert response.status_code == 422 and not consumed

    def test_word_text_and_title_are_escaped(self):
        from zipfile import ZipFile

        from apps.experiments.tests.test_direct_experiment import word_file
        from apps.reports.docx_preview import preview_html

        output = BytesIO()
        with ZipFile(BytesIO(word_file())) as source, ZipFile(output, "w") as target:
            for name in source.namelist():
                target.writestr(
                    name,
                    source.read(name).replace(
                        b"Report evidence",
                        b"&lt;script&gt;alert(1)&lt;/script&gt;",
                    ),
                )
        html = preview_html(output.getvalue(), '<img src=x onerror="alert(1)">')
        assert "<script>" not in html and "<img src=x" not in html
        assert "&lt;script&gt;" in html and "&lt;img src=x" in html
