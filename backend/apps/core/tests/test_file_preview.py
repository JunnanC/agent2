from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.core.files import FileDownloadView


class FilePreviewTests(TestCase):
    def test_valid_png_with_bad_zip_crc_is_recovered_using_png_chunk_checksums(self):
        import struct
        import zlib
        from base64 import b64encode
        from zipfile import ZIP_DEFLATED, ZipFile

        from apps.reports.docx_preview import preview_html
        from apps.reports.word_review import WORD, annotated_docx

        def chunk(kind, value):
            return (
                struct.pack(">I", len(value))
                + kind
                + value
                + struct.pack(">I", zlib.crc32(kind + value))
            )

        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
            + chunk(b"IEND", b"")
        )
        output = BytesIO()
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr(
                "word/document.xml",
                f'''<w:document xmlns:w="{WORD}"
              xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
              xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body>
              <w:p><w:r><w:t>完整截图</w:t><a:blip r:embed="png"/></w:r></w:p>
              </w:body></w:document>''',
            )
            archive.writestr(
                "word/_rels/document.xml.rels",
                """<Relationships>
              <Relationship Id="png" Target="media/image2.png"/></Relationships>""",
            )
            archive.writestr("word/media/image2.png", png)
        content = bytearray(output.getvalue())
        central = content.index(b"word/media/image2.png", content.index(b"PK\x01\x02")) - 46
        crc = struct.unpack_from("<I", content, central + 16)[0]
        struct.pack_into("<I", content, central + 16, crc ^ 1)
        html = preview_html(bytes(content), "CRC metadata")
        assert "记录异常，已恢复显示" in html
        assert b64encode(png).decode("ascii") in html
        assert "此处图片损坏" not in html
        reviewed = annotated_docx(
            bytes(content),
            entries=[{"paragraph": 1, "text": "截图已核对"}],
            signer="张老师",
            date="2026-12-05",
            score="90",
            feedback="完成实验",
        )
        with ZipFile(BytesIO(reviewed)) as archive:
            assert archive.testzip() is None
        assert "完整截图" in preview_html(reviewed, "已批阅")

    def test_bad_crc_in_one_embedded_image_does_not_break_the_whole_word_preview(self):
        from zipfile import ZIP_STORED, ZipFile

        from apps.reports.docx_preview import preview_html
        from apps.reports.word_review import WORD, document_paragraphs

        output = BytesIO()
        payload = b"unique-image-content-to-corrupt"
        with ZipFile(output, "w", compression=ZIP_STORED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr(
                "word/document.xml",
                f'''<w:document xmlns:w="{WORD}"
              xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
              xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body>
              <w:p><w:r><w:t>损坏图片前的正文</w:t><a:blip r:embed="bad"/></w:r></w:p>
              <w:p><w:r><w:t>损坏图片后的正文</w:t><a:blip r:embed="good"/></w:r></w:p>
              </w:body></w:document>''',
            )
            archive.writestr(
                "word/_rels/document.xml.rels",
                """<Relationships>
              <Relationship Id="bad" Target="media/image2.png"/>
              <Relationship Id="good" Target="media/image1.png"/></Relationships>""",
            )
            archive.writestr("word/media/image2.png", payload)
            archive.writestr("word/media/image1.png", b"\x89PNG\r\n\x1a\n")
        data = output.getvalue().replace(payload, b"X" + payload[1:], 1)
        html = preview_html(data, "CRC regression")
        assert 'role="note"' in html and "1 张图片损坏" in html
        assert "损坏图片前的正文" in html and "损坏图片后的正文" in html
        assert html.count("data:image/png;base64,") == 1
        assert len(document_paragraphs(data)) == 2

    def test_strict_word_with_images_and_formatting_can_be_read_and_previewed(self):
        from zipfile import ZipFile

        from apps.reports.docx_preview import preview_html
        from apps.reports.word_review import document_paragraphs, valid_docx

        content = BytesIO()
        with ZipFile(content, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr(
                "word/document.xml",
                """<w:document
              xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main"
              xmlns:r="http://purl.oclc.org/ooxml/officeDocument/relationships"
              xmlns:a="http://purl.oclc.org/ooxml/drawingml/main"><w:body><w:p>
              <w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t>Strict 实验报告</w:t>
              <a:blip r:embed="img1"/></w:r></w:p></w:body></w:document>""",
            )
            archive.writestr(
                "word/_rels/document.xml.rels",
                """<Relationships>
              <Relationship Id="img1" Target="/word/media/screen.png"/>
              <Relationship Id="external" Target="https://example.invalid/tracker"
                TargetMode="External"/>
              </Relationships>""",
            )
            archive.writestr("word/media/screen.png", b"\x89PNG\r\n\x1a\n")
        data = content.getvalue()
        assert valid_docx(BytesIO(data))
        rows = document_paragraphs(data)
        assert rows[0]["text"] == "Strict 实验报告"
        assert rows[0]["sizes_pt"] == ["12"]
        html = preview_html(data, "Strict")
        assert "data:image/png;base64," in html and "Strict 实验报告" in html
        assert "example.invalid" not in html

    def test_word_asset_reads_short_stream_chunks_and_checks_the_digest(self):
        import hashlib

        from apps.reports.word_review import asset_bytes

        data = b"a whole Word file"

        class ShortStream(BytesIO):
            def read(self, size=-1):
                return super().read(min(size, 3))

        asset = SimpleNamespace(
            bucket="b",
            object_key="k",
            object_version="",
            size_bytes=len(data),
            digest_sha256=hashlib.sha256(data).hexdigest(),
        )
        with patch("apps.reports.word_review.object_storage") as storage:
            stream = ShortStream(data)
            storage.return_value.open_object.return_value = SimpleNamespace(body=stream)
            assert asset_bytes(asset) == data
            assert stream.closed
            storage.return_value.open_object.return_value = SimpleNamespace(
                body=ShortStream(b"bad")
            )
            with self.assertRaises(ValueError):
                asset_bytes(asset)

    def test_merged_word_table_preserves_columns_and_vertical_spans(self):
        from zipfile import ZipFile

        from apps.reports.docx_preview import preview_html
        from apps.reports.word_review import WORD

        content = BytesIO()
        with ZipFile(content, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr(
                "word/document.xml",
                f'''<w:document xmlns:w="{WORD}">
              <w:body><w:tbl><w:tblGrid><w:gridCol w:w="1000"/>
                <w:gridCol w:w="3000"/><w:gridCol w:w="4000"/></w:tblGrid>
                <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/>
                  <w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>宽正文</w:t>
                  </w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>第三列</w:t></w:r></w:p>
                </w:tc></w:tr><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/>
                  <w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p><w:r>
                  <w:t>第二行</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>''',
            )
        html = preview_html(content.getvalue(), "合并表格")
        assert '<td colspan="2" rowspan="2">' in html
        assert html.count("<td ") == 3
        assert "width:12.500%" in html and "width:37.500%" in html
        assert "width:50.000%" in html and "宽正文" in html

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
