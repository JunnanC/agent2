"""Bounded extraction of teacher supplied question documents."""

import zipfile
from io import BytesIO
from xml.etree import ElementTree

from django.core.files.uploadedfile import UploadedFile
from rest_framework.exceptions import ValidationError


def question_source(uploaded: UploadedFile) -> str:
    if uploaded.size > 5 * 1024 * 1024:
        raise ValidationError({"file": "题目文件不能超过 5 MB"})
    content = uploaded.read()
    try:
        if uploaded.name.lower().endswith(".txt"):
            text = content.decode("utf-8-sig")
        elif uploaded.name.lower().endswith(".docx"):
            with zipfile.ZipFile(BytesIO(content)) as archive:
                entry = archive.getinfo("word/document.xml")
                if entry.file_size > 5 * 1024 * 1024:
                    raise ValueError("too large")
                doc = ElementTree.fromstring(archive.read(entry))
                ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                text = "\n".join("".join(p.itertext()) for p in doc.findall(".//w:p", ns))
        else:
            raise ValueError("unsupported")
    except (ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValidationError({"file": "请上传有效的 Word（.docx）或 UTF-8 文本文件"}) from exc
    if not text.strip() or len(text) > 50000:
        raise ValidationError({"file": "题目文件须包含文本，且不超过 50000 字"})
    return text
