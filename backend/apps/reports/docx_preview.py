"""Bounded, passive Word preview without scripts, links or remote resources."""

from base64 import b64encode
from html import escape
from io import BytesIO
from pathlib import PurePosixPath
from xml.dom import Node
from xml.dom.minidom import Element
from zipfile import ZipFile

from .word_review import PART, WORD, _check, _text, _xml

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def preview_html(content: bytes, title: str) -> str:
    with ZipFile(BytesIO(content)) as archive:
        _check(archive)
        document = _xml(archive.read(PART))
        relationships = {}
        if "word/_rels/document.xml.rels" in archive.namelist():
            rels = _xml(archive.read("word/_rels/document.xml.rels")).documentElement.childNodes
            for rel in rels:
                if (
                    rel.nodeType == Node.ELEMENT_NODE
                    and rel.getAttribute("TargetMode") != "External"
                ):
                    relationships[rel.getAttribute("Id")] = rel.getAttribute("Target")
        image_bytes = 0

        def render(element: Element) -> str:
            nonlocal image_bytes
            if element.namespaceURI == WORD:
                name = element.localName
                if name == "t":
                    return escape(
                        "".join(n.data for n in element.childNodes if n.nodeType == Node.TEXT_NODE)
                    )
                if name in {"br", "cr"}:
                    return "<br>"
                if name == "tab":
                    return "&#8195;"
                if name in {"pPr", "rPr", "sectPr", "instrText", "del"}:
                    return ""
            if element.localName == "blip":
                rel_id = element.getAttributeNS(
                    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
                    "embed",
                )
                target = relationships.get(rel_id, "")
                path = PurePosixPath("word") / target
                media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
                mime = media.get(path.suffix.lower())
                if mime and ".." not in path.parts and str(path) in archive.namelist():
                    size = archive.getinfo(str(path)).file_size
                    if size <= 4 * 1024 * 1024 and image_bytes + size <= 12 * 1024 * 1024:
                        image_bytes += size
                        data = b64encode(archive.read(str(path))).decode("ascii")
                        return f'<img alt="文档图片" src="data:{mime};base64,{data}">'
                return ""
            children = "".join(
                render(n) for n in element.childNodes if n.nodeType == Node.ELEMENT_NODE
            )
            tag = {"p": "p", "tbl": "table", "tr": "tr", "tc": "td"}.get(element.localName)
            if tag and element.namespaceURI == WORD:
                return f"<{tag}>{children or '<br>'}</{tag}>"
            if element.namespaceURI == WORD and element.localName == "r":
                if element.getElementsByTagNameNS(WORD, "b"):
                    children = f"<strong>{children}</strong>"
                if element.getElementsByTagNameNS(WORD, "i"):
                    children = f"<em>{children}</em>"
            return children

        body = document.getElementsByTagNameNS(WORD, "body")[0]
        rendered = render(body)
        comments = ""
        if "word/comments.xml" in archive.namelist():
            rows = _xml(archive.read("word/comments.xml")).getElementsByTagNameNS(WORD, "comment")
            comments = (
                "<h2>文档批注</h2><ol>"
                + "".join(f"<li>{escape(_text(row))}</li>" for row in rows)
                + "</ol>"
                if rows
                else ""
            )
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>"
        "*{box-sizing:border-box}body{margin:0;background:#f4f2ee;color:#27231f;"
        "font:16px/1.8 system-ui,sans-serif}main{max-width:960px;margin:32px auto;"
        "padding:40px;background:white}h1{font-size:22px;overflow-wrap:anywhere}"
        "p{white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;"
        "width:100%;table-layout:fixed}td{border:1px solid #ccc;padding:8px;"
        "overflow-wrap:anywhere}img{max-width:100%;height:auto}"
        "@media(max-width:600px){main{margin:0;padding:20px}}"
        "</style><main>"
        f"<h1>{escape(title)}</h1>{rendered}{comments}</main></html>"
    )
