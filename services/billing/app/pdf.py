"""Minimal dependency-free PDF writer for itemised invoices."""
from __future__ import annotations

from pathlib import Path


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_invoice_pdf(path: Path, invoice_id: str, patient_id: str, lines: list[dict], total: float) -> Path:
    rows = [
        "CityCare Multi-Specialty Hospital (fictional) - Itemised Invoice",
        f"Invoice: {invoice_id}    Patient: {patient_id}",
        "SYNTHETIC DATA - TRAINING ONLY",
        "",
        f"{'Description':<44}{'Qty':>6}{'Rate':>10}{'Amount':>12}",
    ]
    for line in lines:
        rows.append(f"{line['description'][:43]:<44}{line['quantity']:>6g}{line['unit_price']:>10.2f}"
                    f"{line['amount']:>12.2f}")
    rows += ["", f"{'TOTAL (INR)':<60}{total:>12.2f}"]
    text_ops = ["BT", "/F1 9 Tf", "11 TL", "40 800 Td"]
    for row in rows:
        text_ops.append(f"({_escape(row)}) Tj T*")
    text_ops.append("ET")
    stream = "\n".join(text_ops).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path
