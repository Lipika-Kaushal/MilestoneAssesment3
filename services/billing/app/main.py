"""Billing and Insurance service: charges collected from events, itemised
invoices with a stored PDF, payments, claim pre-check and a mock insurer
(BIL-1, BIL-2, AG-6)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import Depends, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Float, Integer, String, or_
from sqlalchemy.orm import Mapped, mapped_column

from common.app_factory import create_app
from common.auth import ensure_patient_scope, require_role
from common.config import data_dir
from common.db import ServiceDB, audit, make_base, row_dict, utcnow
from common.errors import AppError, not_found
from common.events import publish_event
from common.telemetry import inc
from data import synthetic

from . import blob
from .pdf import write_invoice_pdf

SERVICE = "billing-service"
Base = make_base()


class Account(Base):
    __tablename__ = "accounts"
    patient_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Charge(Base):
    __tablename__ = "charges"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    encounter_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    admission_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(64))  # event id or manual
    kind: Mapped[str] = mapped_column(String(16))  # consultation, lab, medicine, bed
    code: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(128))
    quantity: Mapped[float] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float)
    amount: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open, invoiced, void
    invoice_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Invoice(Base):
    __tablename__ = "invoices"
    invoice_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(16), index=True)
    type: Mapped[str] = mapped_column(String(8))  # opd, ipd
    encounter_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    admission_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    lines: Mapped[list] = mapped_column(JSON)
    subtotal: Mapped[float] = mapped_column(Float)
    discount: Mapped[float] = mapped_column(Float, default=0.0)
    total: Mapped[float] = mapped_column(Float)
    paid: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="issued")
    pdf_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Payment(Base):
    __tablename__ = "payments"
    payment_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(16), index=True)
    amount: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(16))
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(String(16), index=True)
    insurer: Mapped[str] = mapped_column(String(32))
    documents: Mapped[list] = mapped_column(JSON)
    diagnosis_codes: Mapped[list] = mapped_column(JSON)
    findings: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="prechecked")  # prechecked, submitted, accepted, rejected
    insurer_reference: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


db = ServiceDB("billing", Base)


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def _add_charge(s, event, kind, code, description, qty, unit_price, **links):
    # Idempotent per (event, code): a redelivered event cannot add the charge twice.
    source = f"{event['event_id']}:{code}"
    if s.query(Charge).filter_by(source=source).first() is not None:
        return
    s.add(Charge(patient_id=event["data"]["patient_id"], source=source, kind=kind, code=code, description=description,
                 quantity=qty, unit_price=unit_price, amount=round(qty * unit_price, 2), **links))


def on_registered(event, s):
    pid = event["data"]["patient_id"]
    if s.get(Account, pid) is None:
        s.add(Account(patient_id=pid))


def on_encounter_closed(event, s):
    d = event["data"]
    fee = synthetic.CONSULTATION_FEES.get(d["department"], 500)
    _add_charge(s, event, "consultation", f"CONS-{d['department']}",
                f"Consultation - {synthetic.DEPARTMENTS.get(d['department'], d['department'])}", 1, fee,
                encounter_id=d["encounter_id"], admission_id=d.get("admission_id"))


def on_lab_result(event, s):
    d = event["data"]
    for code in d.get("tests", []):
        name, *_rest, price = synthetic.LAB_TESTS[code]
        _add_charge(s, event, "lab", f"LAB-{code}", f"Lab test - {name}", 1, price, encounter_id=d.get("encounter_id"))


def on_dispensed(event, s):
    d = event["data"]
    for item in d["items"]:
        name = synthetic.DRUGS[item["drug_code"]][0]
        _add_charge(s, event, "medicine", f"MED-{item['drug_code']}", name, item["quantity"], item["unit_price"],
                    encounter_id=d.get("encounter_id"))


def on_discharged(event, s):
    d = event["data"]
    ward_name, _beds, rate = synthetic.WARDS[d["ward"]]
    _add_charge(s, event, "bed", f"BED-{d['ward']}", f"Bed charges - {ward_name}", max(1, d.get("days", 1)), rate,
                admission_id=d["admission_id"], encounter_id=d.get("encounter_id"))


def on_admission_cancelled(event, s):
    """Saga compensation: void open charges for a cancelled admission."""
    for c in s.query(Charge).filter_by(admission_id=event["data"]["admission_id"], status="open"):
        c.status = "void"


app = create_app(SERVICE, db, title="Billing and Insurance Service", handlers={
    "PatientRegistered": on_registered, "EncounterClosed": on_encounter_closed, "LabResultReady": on_lab_result,
    "MedicationDispensed": on_dispensed, "PatientDischarged": on_discharged,
    "AdmissionCancelled": on_admission_cancelled})


class InvoiceIn(BaseModel):
    patient_id: str = Field(pattern=r"^P-\d{4,6}$")
    encounter_id: str | None = None
    admission_id: str | None = None


class PaymentIn(BaseModel):
    invoice_id: str
    amount: float = Field(gt=0)
    method: str = Field(pattern="^(cash|card|upi|insurance)$")


class PrecheckIn(BaseModel):
    invoice_id: str
    insurer: str = Field(default="MockCare Insurance", max_length=32)
    documents: list[str] = Field(default_factory=list, max_length=20)
    diagnosis_codes: list[str] = Field(default_factory=list, max_length=10)
    pre_authorisation: str | None = Field(default=None, max_length=32)


ICD10 = re.compile(r"^[A-TV-Z][0-9][0-9AB](\.[0-9A-Z]{1,4})?$")
KNOWN_CODES = ({f"CONS-{d}" for d in synthetic.DEPARTMENTS} | {f"LAB-{t}" for t in synthetic.LAB_TESTS}
               | {f"MED-{m}" for m in synthetic.DRUGS} | {f"BED-{w}" for w in synthetic.WARDS})


def claim_findings(invoice: Invoice, body: PrecheckIn) -> list[dict]:
    """Rule-based claim pre-check (unit tested). Returns missing items and coding issues."""
    required = {"invoice", "id_proof", "insurance_card"}
    kinds = {line["kind"] for line in invoice.lines}
    if invoice.type == "ipd":
        required |= {"discharge_summary", "admission_note"}
    if "lab" in kinds:
        required.add("lab_reports")
    if "medicine" in kinds:
        required.add("prescription")
    findings = [{"type": "missing_document", "item": d, "rule": "TARIFF-CLAIM-01"}
                for d in sorted(required - set(body.documents))]
    if invoice.type == "ipd" and not body.pre_authorisation:
        findings.append({"type": "missing_document", "item": "pre_authorisation", "rule": "TARIFF-CLAIM-02"})
    if not body.diagnosis_codes:
        findings.append({"type": "coding", "item": "diagnosis_code", "issue": "No diagnosis code supplied",
                         "rule": "TARIFF-CLAIM-03"})
    for code in body.diagnosis_codes:
        if not ICD10.match(code):
            findings.append({"type": "coding", "item": code, "issue": "Not a valid ICD-10 format",
                             "rule": "TARIFF-CLAIM-03"})
    for line in invoice.lines:
        if line["code"] not in KNOWN_CODES:
            findings.append({"type": "coding", "item": line["code"], "issue": "Unknown tariff code",
                             "rule": "TARIFF-CLAIM-04"})
        if line["amount"] <= 0:
            findings.append({"type": "coding", "item": line["code"], "issue": "Non-positive amount",
                             "rule": "TARIFF-CLAIM-05"})
    if invoice.total > 200000:
        findings.append({"type": "policy", "item": "total", "issue": "Above the auto-approval limit",
                         "rule": "TARIFF-CLAIM-06"})
    return findings


def _invoice(s, invoice_id: str) -> Invoice:
    inv = s.get(Invoice, invoice_id)
    if inv is None:
        raise not_found("Invoice")
    return inv


@app.post("/v1/invoices", status_code=201, tags=["invoices"])
def generate_invoice(body: InvoiceIn, request: Request, user=Depends(require_role("billing_officer"))):
    with db.session() as s:
        q = s.query(Charge).filter_by(patient_id=body.patient_id, status="open")
        if body.admission_id:
            match = [Charge.admission_id == body.admission_id]
            if body.encounter_id:
                match.append(Charge.encounter_id == body.encounter_id)
            q = q.filter(or_(*match))
        elif body.encounter_id:
            q = q.filter(Charge.encounter_id == body.encounter_id)
        charges = q.order_by(Charge.id).all()
        if not charges:
            raise AppError("VALIDATION_ERROR", "No open charges to invoice")
        inv_type = "ipd" if body.admission_id or any(c.kind == "bed" for c in charges) else "opd"
        lines = [{"code": c.code, "kind": c.kind, "description": c.description, "quantity": c.quantity,
                  "unit_price": c.unit_price, "amount": c.amount} for c in charges]
        subtotal = round(sum(line["amount"] for line in lines), 2)
        inv = Invoice(invoice_id=_id("INV"), patient_id=body.patient_id, type=inv_type, encounter_id=body.encounter_id,
                      admission_id=body.admission_id, lines=lines, subtotal=subtotal, total=subtotal)
        for c in charges:
            c.status, c.invoice_id = "invoiced", inv.invoice_id
        pdf_dir = Path(data_dir()) / "invoices"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        local_pdf = write_invoice_pdf(pdf_dir / f"{inv.invoice_id}.pdf", inv.invoice_id, body.patient_id,
                                      lines, inv.total)
        inv.pdf_path = blob.upload(f"{inv.invoice_id}.pdf", Path(local_pdf).read_bytes()) or str(local_pdf)
        s.add(inv)
        audit(s, Base, user, "create", "invoice", inv.invoice_id, patient_id=body.patient_id, request=request)
        publish_event(s, Base, "InvoiceGenerated", {"invoice_id": inv.invoice_id, "patient_id": body.patient_id,
                                                    "amount": inv.total, "type": inv_type},
                      patient_id=body.patient_id)
        result = row_dict(inv, exclude=("pdf_path",))
    inc("sh.invoices.generated", type=inv_type)
    return result


@app.get("/v1/invoices", tags=["invoices"])
def list_invoices(request: Request, patient_id: str | None = None,
                  user=Depends(require_role("billing_officer", "patient", "administrator"))):
    if user.role == "patient":
        patient_id = user.patient_id
    with db.session() as s:
        q = s.query(Invoice)
        if patient_id:
            q = q.filter_by(patient_id=patient_id)
        return [row_dict(i, exclude=("pdf_path", "lines")) for i in q.order_by(Invoice.created_at.desc())]


@app.get("/v1/invoices/{invoice_id}", tags=["invoices"])
def get_invoice(invoice_id: str, request: Request,
                user=Depends(require_role("billing_officer", "patient", "administrator"))):
    with db.session() as s:
        inv = _invoice(s, invoice_id)
        ensure_patient_scope(user, inv.patient_id, request)
        audit(s, Base, user, "read", "invoice", invoice_id, patient_id=inv.patient_id, request=request)
        return row_dict(inv, exclude=("pdf_path",)) | {"source": f"invoice:{invoice_id}"}


@app.get("/v1/invoices/{invoice_id}/pdf", tags=["invoices"])
def invoice_pdf(invoice_id: str, request: Request, user=Depends(require_role("billing_officer", "patient"))):
    with db.session() as s:
        inv = _invoice(s, invoice_id)
        ensure_patient_scope(user, inv.patient_id, request)
        path = inv.pdf_path
    if path.startswith("https://"):
        return Response(blob.download(path), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{invoice_id}.pdf"'})
    return FileResponse(path, media_type="application/pdf", filename=f"{invoice_id}.pdf")


@app.get("/v1/charges", tags=["charges"])
def charges(patient_id: str, status: str | None = None, user=Depends(require_role("billing_officer"))):
    with db.session() as s:
        q = s.query(Charge).filter_by(patient_id=patient_id)
        if status:
            q = q.filter_by(status=status)
        return [row_dict(c) for c in q.order_by(Charge.id)]


@app.post("/v1/payments", status_code=201, tags=["payments"])
def pay(body: PaymentIn, request: Request, user=Depends(require_role("billing_officer"))):
    with db.session() as s:
        inv = _invoice(s, body.invoice_id)
        outstanding = round(inv.total - inv.paid, 2)
        if body.amount > outstanding + 0.001:
            raise AppError("VALIDATION_ERROR", "Payment exceeds the outstanding amount",
                           details={"outstanding": outstanding})
        p = Payment(payment_id=_id("PAY"), invoice_id=inv.invoice_id, amount=body.amount, method=body.method)
        s.add(p)
        inv.paid = round(inv.paid + body.amount, 2)
        inv.status = "paid" if inv.paid >= inv.total else "part_paid"
        audit(s, Base, user, "create", "payment", p.payment_id, patient_id=inv.patient_id, request=request)
        publish_event(s, Base, "PaymentReceived", {"invoice_id": inv.invoice_id, "patient_id": inv.patient_id,
                                                   "amount": body.amount}, patient_id=inv.patient_id)
        return row_dict(p) | {"invoice_status": inv.status}


@app.post("/v1/claims/precheck", tags=["claims"])
def precheck(body: PrecheckIn, request: Request, user=Depends(require_role("billing_officer"))):
    with db.session() as s:
        inv = _invoice(s, body.invoice_id)
        findings = claim_findings(inv, body)
        claim = Claim(claim_id=_id("CLM"), invoice_id=inv.invoice_id, insurer=body.insurer, documents=body.documents,
                      diagnosis_codes=body.diagnosis_codes, findings=findings)
        s.add(claim)
        audit(s, Base, user, "precheck", "claim", claim.claim_id, patient_id=inv.patient_id, request=request)
        return {"claim_id": claim.claim_id, "invoice_id": inv.invoice_id, "ready": not findings,
                "findings": findings, "source": "tariff-and-claim-rules"}


@app.get("/v1/claims/{claim_id}", tags=["claims"])
def get_claim(claim_id: str, user=Depends(require_role("billing_officer"))):
    with db.session() as s:
        c = s.get(Claim, claim_id)
        if c is None:
            raise not_found("Claim")
        return row_dict(c)


@app.post("/v1/claims/{claim_id}/submit", tags=["claims"])
def submit_claim(claim_id: str, request: Request, user=Depends(require_role("billing_officer", allow_service=False))):
    """L2: only the billing officer submits, after reviewing the pre-check."""
    with db.session() as s:
        c = s.get(Claim, claim_id)
        if c is None:
            raise not_found("Claim")
        if c.findings:
            raise AppError("VALIDATION_ERROR", "Resolve the pre-check findings before submission",
                           details={"findings": len(c.findings)})
        inv = _invoice(s, c.invoice_id)
        decision = mock_insurer_decision(inv.total)
        c.status, c.insurer_reference = decision["status"], decision["reference"]
        audit(s, Base, user, "submit", "claim", claim_id, patient_id=inv.patient_id, request=request)
        return row_dict(c)


def mock_insurer_decision(amount: float) -> dict:
    return {"status": "accepted" if amount <= 200000 else "rejected", "reference": "MI-" + uuid.uuid4().hex[:6].upper()}


@app.post("/v1/insurer/claims", tags=["mock-insurer"])
def mock_insurer(payload: dict, user=Depends(require_role("billing_officer"))):
    """Mock insurer endpoint (no real insurer connection)."""
    return mock_insurer_decision(float(payload.get("amount", 0)))
