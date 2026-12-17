#!/usr/bin/env python3
"""Tiny sample files for the documents tests: a PDF with text, a PDF with one blank page, a Word file.
Written by hand (no libraries), so the tests need nothing installed."""
import io
import zipfile


def tiny_pdf(text=None):
    """A one-page PDF; with text, its page says it in Helvetica; without, the page is blank."""
    stream = "BT /F1 18 Tf 20 100 Td (%s) Tj ET" % text if text else ""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            "<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs):
        offs.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (i + 1, o)).encode()
    x = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    out += "".join("%010d 00000 n \n" % o for o in offs).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)).encode()
    return out


def tiny_docx(text):
    w = "http://schemas.openxmlformats.org/"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="%spackage/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>' % w)
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="%spackage/2006/relationships"><Relationship '
                   'Id="r1" Type="%sofficeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>' % (w, w))
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%swordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:body></w:document>' % (w, text))
    return b.getvalue()
