"""Offer document generation (Word).

Prices and totals are computed here from the price list, never by the model.
The real PV Lab offer is a Word file with an embedded Excel table; this version
writes a native Word table with the same columns. See AGENT_CONFIG.md, section 9.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt


UNIT_DE = {"per module": "pro Modul", "per pallet": "pro Palette", "per day": "pro Tag", "per project": "pauschal"}


def eur(x: float) -> str:
    s = f"{x:,.2f}"  # 1,234.56
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"  # German format 1.234,56 €


def compute_lines(items: list[dict], price_index: dict[str, dict], vat_rate: float) -> dict:
    lines, net = [], 0.0
    for pos, it in enumerate(items, start=1):
        p = price_index[it["code"]]
        qty = float(it["quantity"])
        total = round(qty * p["unit_price_eur"], 2)
        net += total
        lines.append({
            "pos": pos, "code": p["code"], "name_en": p["name_en"], "name_de": p["name_de"],
            "unit": p["unit"], "quantity": qty, "unit_price": p["unit_price_eur"], "total": total,
            "params": it.get("params", {}), "assumption": it.get("assumption", ""),
        })
    net = round(net, 2)
    vat = round(net * vat_rate, 2)
    return {"lines": lines, "net": net, "vat": vat, "gross": round(net + vat, 2)}


def write_offer_docx(path: Path, offer: dict, customer: dict, billing: dict | None,
                     company: dict, language: str) -> None:
    de = language == "de"
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(10.5)

    doc.add_paragraph(company["name"] + "\nOrder Agent draft (requires approval)").runs[0].bold = True
    doc.add_heading(("Angebot " if de else "Offer ") + offer["offer_no"], level=1)

    today = date.fromisoformat(offer["date"])
    valid = today + timedelta(days=company["offer_valid_days"])
    meta = doc.add_table(rows=0, cols=2)
    for k, v in [
        ("Datum" if de else "Date", today.strftime("%d.%m.%Y")),
        ("Gültig bis" if de else "Valid until", valid.strftime("%d.%m.%Y")),
        ("Projekt" if de else "Project", offer["project_no"]),
        ("Kunde" if de else "Customer", f"{customer['name']}\n{customer.get('address', '')}"),
        ("Rechnungsempfänger" if de else "Invoice to",
         f"{billing['name']}\n{billing.get('address', '')}" if billing else
         f"{customer['name']}\n{customer.get('address', '')}"),
        ("Preisliste" if de else "Price list", offer["price_list_version"]),
    ]:
        row = meta.add_row().cells
        row[0].text, row[1].text = k, v

    doc.add_paragraph()
    heads = (["Pos.", "Code", "Leistung", "Menge", "Einheit", "Einzelpreis", "Gesamt"] if de else
             ["Pos.", "Code", "Service", "Qty", "Unit", "Unit price", "Total"])
    t = doc.add_table(rows=1, cols=len(heads))
    t.style = "Table Grid"
    for c, h in zip(t.rows[0].cells, heads):
        c.text = h
        c.paragraphs[0].runs[0].bold = True
    for ln in offer["calc"]["lines"]:
        name = ln["name_de"] if de else ln["name_en"]
        if ln["assumption"]:
            name += f"\n({ln['assumption']})"
        cells = t.add_row().cells
        unit = UNIT_DE.get(ln["unit"], ln["unit"]) if de else ln["unit"]
        vals = [str(ln["pos"]), ln["code"], name, f"{ln['quantity']:g}", unit, eur(ln["unit_price"]), eur(ln["total"])]
        for i, (c, v) in enumerate(zip(cells, vals)):
            c.text = v
            if i >= 3:
                c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for label, val in [("Netto" if de else "Net", offer["calc"]["net"]),
                       (f"MwSt. {company['vat_rate']:.0%}" if de else f"VAT {company['vat_rate']:.0%}", offer["calc"]["vat"]),
                       ("Gesamt" if de else "Total", offer["calc"]["gross"])]:
        cells = t.add_row().cells
        cells[5].text, cells[6].text = label, eur(val)
        for c in (cells[5], cells[6]):
            c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
            c.paragraphs[0].runs[0].bold = True

    widths = [Cm(w) for w in (1.2, 1.7, 3.9, 1.4, 2.0, 2.3, 2.7)]
    t.autofit = False
    for col, w in zip(t.columns, widths):
        col.width = w
        for c in col.cells:
            c.width = w
            for par in c.paragraphs:
                for run_ in par.runs:
                    run_.font.size = Pt(9.5)

    if offer.get("open_questions"):
        doc.add_heading("Offene Punkte" if de else "Open points", level=2)
        for q in offer["open_questions"]:
            doc.add_paragraph(q, style="List Bullet")

    doc.save(path)
