"""Bounded, passive Word preview without scripts, links or remote resources."""

from base64 import b64encode
from html import escape
from io import BytesIO
from pathlib import PurePosixPath
from typing import Any
from xml.dom import Node
from xml.dom.minidom import Element
from zipfile import ZipFile

from .word_review import PART, WORD, _check, _child, _property, _text, _xml

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _children(element: Element, name: str) -> list[Element]:
    return [node for node in element.childNodes
            if node.nodeType == Node.ELEMENT_NODE
            and node.namespaceURI == WORD and node.localName == name]


def _number(value: str, default: int = 0, maximum: int = 32000) -> int:
    try:
        return max(0, min(int(value), maximum))
    except ValueError:
        return default


def preview_html(content: bytes, title: str) -> str:
    with ZipFile(BytesIO(content)) as archive:
        _check(archive)
        document = _xml(archive.read(PART))
        relationships = {}
        if "word/_rels/document.xml.rels" in archive.namelist():
            root = _xml(archive.read("word/_rels/document.xml.rels")).documentElement
            if root is None:
                raise ValueError("Missing document relationships")
            for rel in root.childNodes:
                if (
                    isinstance(rel, Element)
                    and rel.getAttribute("TargetMode") != "External"
                ):
                    relationships[rel.getAttribute("Id")] = rel.getAttribute("Target")
        image_bytes = 0

        def render_table(table: Element) -> str:
            grid = _child(table, "tblGrid")
            widths = [_number(col.getAttributeNS(WORD, "w")) for col in
                      _children(grid, "gridCol")] if grid else []
            total = sum(widths)
            columns = "<colgroup>" + "".join(
                f'<col style="width:{width / total * 100:.3f}%">' for width in widths
            ) + "</colgroup>" if total else ""
            rows: list[list[dict[str, Any]]] = []
            active: dict[int, dict[str, Any]] = {}
            for tr in _children(table, "tr"):
                cells = []
                continued = {}
                column = _number(_property(_child(tr, "trPr"), "gridBefore"), maximum=100)
                if column:
                    cells.append({"html": "", "span": column, "rows": 1})
                for tc in _children(tr, "tc"):
                    props = _child(tc, "tcPr")
                    span = max(1, _number(_property(props, "gridSpan"), 1, 100))
                    merge = _child(props, "vMerge") if props else None
                    previous = active.get(column)
                    if merge is not None and merge.getAttributeNS(WORD, "val") != "restart" \
                            and previous and previous["span"] == span:
                        previous["rows"] += 1
                        continued[column] = previous
                    else:
                        cell = {"html": "".join(render(node) for node in tc.childNodes
                                if node.nodeType == Node.ELEMENT_NODE), "span": span, "rows": 1}
                        cells.append(cell)
                        if merge is not None:
                            continued[column] = cell
                    column += span
                rows.append(cells)
                active = continued
            html = "".join("<tr>" + "".join(
                f'<td colspan="{cell["span"]}" rowspan="{cell["rows"]}">'
                f'{cell["html"] or "<br>"}</td>' for cell in row
            ) + "</tr>" for row in rows)
            return f"<table>{columns}<tbody>{html}</tbody></table>"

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
                if name in {"pPr", "rPr", "sectPr", "instrText", "del", "tcPr", "trPr",
                            "tblPr", "tblGrid"}:
                    return ""
                if name == "tbl":
                    return render_table(element)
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
                styles = []
                props = _child(element, "pPr")
                align = _property(props, "jc")
                if align in {"left", "right", "center", "both"}:
                    styles.append(f'text-align:{"justify" if align == "both" else align}')
                before = _number(_property(props, "spacing", "before"), maximum=1440)
                after = _number(_property(props, "spacing", "after"), maximum=1440)
                if before:
                    styles.append(f"margin-top:{before / 20:g}pt")
                if after:
                    styles.append(f"margin-bottom:{after / 20:g}pt")
                first = _number(_property(props, "ind", "firstLine"), maximum=1440)
                if first:
                    styles.append(f"text-indent:{first / 20:g}pt")
                style = f' style="{";".join(styles)}"' if styles else ""
                return f"<{tag}{style}>{children or '<br>'}</{tag}>"
            if element.namespaceURI == WORD and element.localName == "r":
                props = _child(element, "rPr")
                if (props and _child(props, "b")
                        and _property(props, "b") not in {"0", "false", "off"}):
                    children = f"<strong>{children}</strong>"
                if (props and _child(props, "i")
                        and _property(props, "i") not in {"0", "false", "off"}):
                    children = f"<em>{children}</em>"
                size = _number(_property(props, "sz"), maximum=144)
                if size >= 12:
                    children = f'<span style="font-size:{size / 2:g}pt">{children}</span>'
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
        "p{white-space:pre-wrap;overflow-wrap:anywhere;margin:0 0 8pt;min-height:1em}"
        "table{border-collapse:collapse;"
        "width:100%;table-layout:fixed}td{border:1px solid #ccc;padding:8px;"
        "overflow-wrap:anywhere;vertical-align:top}td p:last-child{margin-bottom:0}"
        "img{max-width:100%;height:auto}"
        "@media(max-width:600px){main{margin:0;padding:20px}}"
        "</style><main>"
        f"<h1>{escape(title)}</h1>{rendered}{comments}</main></html>"
    )
