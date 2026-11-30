"""Tools of the PV Lab Order Agent: JSON schemas for the model + Python implementations.

Design rules (AGENT_CONFIG.md, section 6):
- Every tool validates its input and returns JSON. Errors come back as {"error": ...}
  so the model can correct itself instead of the run crashing.
- No tool sends anything outside the company. draft_email only stores a draft;
  sending happens after a human approves it (Architecture.md, section 3).
- Prices and totals are calculated in code (docs.compute_lines), never by the model.
"""
from __future__ import annotations

import difflib
import re
from datetime import date
from pathlib import Path

from .docs import compute_lines, write_offer_docx
from .store import Store

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "find_customer",
        "description": "Search the customer list. Give at least one of vat_id, email_domain or name. "
                       "Returns candidates with a match score from 0 to 1, best first.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vat_id": {"type": "string", "description": "VAT ID (USt-IdNr.), e.g. DE123456789"},
                "email_domain": {"type": "string", "description": "Domain of the sender's email, e.g. baywa-re.com"},
                "name": {"type": "string", "description": "Company name as written in the request"},
                "city": {"type": "string"},
            },
        },
    },
    {
        "name": "create_customer",
        "description": "Create a new customer. It is created with status 'pending_verification' "
                       "and a human verifies it once. Only call this after find_customer found no match.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "address": {"type": "string"},
                "city": {"type": "string"},
                "vat_id": {"type": "string"},
                "email_domain": {"type": "string"},
                "language": {"type": "string", "enum": ["de", "en"]},
                "contact_name": {"type": "string"},
                "contact_email": {"type": "string"},
            },
            "required": ["name", "email_domain", "language"],
        },
    },
    {
        "name": "upsert_billing_entity",
        "description": "Register the company the invoice must be addressed to (e.g. an SPV / project company) "
                       "for a customer. Returns the existing entity if one with the same name exists.",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "name": {"type": "string"},
                "address": {"type": "string"},
                "vat_id": {"type": "string"},
            },
            "required": ["customer_id", "name"],
        },
    },
    {
        "name": "search_price_list",
        "description": "Find price-list items for a requested service described in free text "
                       "(any language). Returns candidates with a match score from 0 to 1.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "The service as the customer described it"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_price_list_item",
        "description": "Get one price-list item: name, unit, unit price, required parameters and price-list version.",
        "input_schema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "create_project",
        "description": "Open a new project for the request and return its project number (PVL-YYYY-NNNN).",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "billing_entity_id": {"type": "string", "description": "Omit if the customer itself is billed"},
                "source_message_id": {"type": "string"},
                "title": {"type": "string", "description": "Short project title, e.g. 'EL + STC, 200 modules, Brandenburg 3'"},
            },
            "required": ["customer_id", "source_message_id", "title"],
        },
    },
    {
        "name": "generate_offer_document",
        "description": "Create the offer as a Word file from the price list. Prices, VAT and totals are "
                       "calculated by this tool. Only price-list codes are accepted.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "language": {"type": "string", "enum": ["de", "en"]},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "code": {"type": "string"},
                            "quantity": {"type": "number", "exclusiveMinimum": 0},
                            "params": {"type": "object", "description": "Known required parameters, e.g. {\"module_type\": \"...\"}"},
                            "assumption": {"type": "string", "description": "Set when the quantity or a parameter was assumed"},
                        },
                        "required": ["code", "quantity"],
                    },
                    "minItems": 1,
                },
                "open_questions": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["project_id", "language", "items"],
        },
    },
    {
        "name": "draft_email",
        "description": "Store a draft email (it is NOT sent). The project number is added to the subject "
                       "automatically so the customer's reply can be matched to the project.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "language": {"type": "string", "enum": ["de", "en"]},
                "attachments": {"type": "array", "items": {"type": "string"}, "description": "File names from generate_offer_document"},
            },
            "required": ["project_id", "to", "subject", "body", "language"],
        },
    },
    {
        "name": "request_approval",
        "description": "Put a draft in the human approval queue, with every doubt and assumption listed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["offer_email"]},
                "draft_id": {"type": "string"},
                "offer_no": {"type": "string"},
                "doubts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["project_id", "kind", "draft_id", "offer_no", "doubts"],
        },
    },
    {
        "name": "submit_result",
        "description": "Finish the run. Call exactly once, as the last step.",
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["OFFER_APPROVAL", "NEEDS_HUMAN", "NOT_A_REQUEST"]},
                "project_id": {"type": "string"},
                "summary": {"type": "string", "description": "3-5 factual sentences for the project record"},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "unmatched_requests": {"type": "array", "items": {"type": "string"}},
                "doubts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["status", "summary", "confidence"],
        },
    },
]


class Tools:
    def __init__(self, store: Store, company: dict, thresholds: dict):
        self.store = store
        self.company = company
        self.thresholds = thresholds
        self.result: dict | None = None

    # dispatch -----------------------------------------------------------------
    def call(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            return {"error": f"unknown tool {name}"}
        try:
            out = fn(**args)
        except TypeError as e:
            out = {"error": f"bad arguments: {e}"}
        except (KeyError, ValueError) as e:
            out = {"error": str(e)}
        self.store.log(args.get("project_id"), f"tool:{name}", {"input": args, "output": out})
        return out

    # customers ------------------------------------------------------------------
    def t_find_customer(self, vat_id: str = "", email_domain: str = "", name: str = "", city: str = "") -> dict:
        if not (vat_id or email_domain or name):
            return {"error": "give at least one of vat_id, email_domain, name"}
        norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
        cands = []
        for c in self.store.all("customers"):
            score, why = 0.0, ""
            if vat_id and norm(c.get("vat_id")) == norm(vat_id):
                score, why = 1.0, "vat_id"
            elif email_domain and c.get("domain", "").lower() == email_domain.lower().lstrip("@"):
                score, why = 0.95, "email_domain"
            elif name:
                r = difflib.SequenceMatcher(None, norm(c["name"]), norm(name)).ratio()
                if city and norm(city) == norm(c.get("city")):
                    r = min(1.0, r + 0.05)
                score, why = round(r * 0.9, 2), "name"
            if score >= 0.5:
                cands.append({"customer_id": c["id"], "name": c["name"], "score": score, "matched_on": why,
                              "status": c.get("status"), "language": c.get("language"),
                              "invoicing_rules": c.get("invoicing_rules", "")})
        cands.sort(key=lambda x: -x["score"])
        return {"candidates": cands[:5], "threshold": self.thresholds["customer_match_min"]}

    def t_create_customer(self, name: str, email_domain: str, language: str, address: str = "", city: str = "",
                          vat_id: str = "", contact_name: str = "", contact_email: str = "") -> dict:
        existing = self.t_find_customer(vat_id=vat_id, email_domain=email_domain, name=name)["candidates"]
        if existing and existing[0]["score"] >= self.thresholds["customer_match_min"]:
            return {"error": f"customer already exists: {existing[0]['customer_id']} ({existing[0]['name']})"}
        row = {"id": self.store.next_id("customers", "CUST-"), "name": name, "vat_id": vat_id,
               "domain": email_domain.lstrip("@").lower(), "address": address, "city": city,
               "language": language, "invoicing_rules": "", "status": "pending_verification",
               "contacts": [{"name": contact_name, "email": contact_email}] if contact_email else []}
        self.store.insert("customers", row)
        return {"customer_id": row["id"], "status": row["status"]}

    def t_upsert_billing_entity(self, customer_id: str, name: str, address: str = "", vat_id: str = "") -> dict:
        if not self.store.get("customers", customer_id):
            return {"error": f"customer {customer_id} not found"}
        for b in self.store.all("billing_entities"):
            if b["customer_id"] == customer_id and b["name"].lower() == name.lower():
                return {"billing_entity_id": b["id"], "created": False}
        row = {"id": self.store.next_id("billing_entities", "BILL-"), "customer_id": customer_id,
               "name": name, "address": address, "vat_id": vat_id}
        self.store.insert("billing_entities", row)
        return {"billing_entity_id": row["id"], "created": True}

    # price list -----------------------------------------------------------------
    def t_search_price_list(self, query: str) -> dict:
        q = query.lower()
        words = set(re.findall(r"[a-zäöüß0-9-]+", q))
        out = []
        for p in self.store.price_list():
            hits = [k for k in p["keywords"] if (k in words if len(k) <= 3 else k in q)]
            name_ratio = max(difflib.SequenceMatcher(None, q, p["name_en"].lower()).ratio(),
                             difflib.SequenceMatcher(None, q, p["name_de"].lower()).ratio())
            score = min(1.0, 0.55 * bool(hits) + 0.15 * len(hits) + 0.4 * name_ratio)
            if score >= 0.3:
                out.append({"code": p["code"], "name_en": p["name_en"], "score": round(score, 2), "keyword_hits": hits})
        out.sort(key=lambda x: -x["score"])
        return {"candidates": out[:3], "threshold": self.thresholds["measurement_match_min"]}

    def t_get_price_list_item(self, code: str) -> dict:
        for p in self.store.price_list():
            if p["code"] == code:
                return {k: p[k] for k in ("code", "name_en", "name_de", "unit", "unit_price_eur", "required_params", "version")}
        return {"error": f"no price-list item with code {code}"}

    # project & offer --------------------------------------------------------------
    def t_create_project(self, customer_id: str, source_message_id: str, title: str, billing_entity_id: str = "") -> dict:
        if not self.store.get("customers", customer_id):
            return {"error": f"customer {customer_id} not found"}
        if billing_entity_id and not self.store.get("billing_entities", billing_entity_id):
            return {"error": f"billing entity {billing_entity_id} not found"}
        for p in self.store.all("projects"):
            if p["source_message_id"] == source_message_id:
                return {"project_id": p["id"], "created": False, "note": "a project for this email already exists"}
        year = date.today().year
        pid = f"PVL-{year}-{len(self.store.all('projects')) + 1:04d}"
        self.store.insert("projects", {"id": pid, "customer_id": customer_id, "billing_entity_id": billing_entity_id or None,
                                       "source_message_id": source_message_id, "title": title,
                                       "status": "REQUEST_RECEIVED", "created": date.today().isoformat(), "summary": ""})
        return {"project_id": pid, "created": True}

    def t_generate_offer_document(self, project_id: str, language: str, items: list[dict],
                                  open_questions: list[str] | None = None) -> dict:
        project = self.store.get("projects", project_id)
        if not project:
            return {"error": f"project {project_id} not found"}
        index = {p["code"]: p for p in self.store.price_list()}
        unknown = [it["code"] for it in items if it["code"] not in index]
        if unknown:
            return {"error": f"codes not in the price list: {unknown}. Only price-list items may be offered."}
        if any(float(it["quantity"]) <= 0 for it in items):
            return {"error": "every quantity must be > 0"}
        customer = self.store.get("customers", project["customer_id"])
        billing = self.store.get("billing_entities", project["billing_entity_id"]) if project["billing_entity_id"] else None
        offers = [o for o in self.store.all("offers") if o["project_id"] == project_id]
        offer_no = f"ANG-{project_id[4:]}-v{len(offers) + 1}"
        calc = compute_lines(items, index, self.company["vat_rate"])
        offer = {"id": offer_no, "offer_no": offer_no, "project_id": project_id, "project_no": project_id,
                 "date": date.today().isoformat(), "language": language,
                 "price_list_version": sorted({index[i["code"]]["version"] for i in items})[-1],
                 "calc": calc, "open_questions": open_questions or []}
        fname = f"Offer_{project_id}_v{len(offers) + 1}.docx"
        write_offer_docx(self.store.out_dir / fname, offer, customer, billing, self.company, language)
        offer["file"] = fname
        self.store.insert("offers", offer)
        self.store.update("projects", project_id, {"status": "OFFER_DRAFT"})
        return {"offer_no": offer_no, "file": fname, "net_eur": calc["net"], "vat_eur": calc["vat"],
                "total_eur": calc["gross"], "lines": [{k: l[k] for k in ("pos", "code", "quantity", "unit_price", "total")} for l in calc["lines"]]}

    # email & approval ---------------------------------------------------------------
    def t_draft_email(self, project_id: str, to: str, subject: str, body: str, language: str,
                      attachments: list[str] | None = None) -> dict:
        if not self.store.get("projects", project_id):
            return {"error": f"project {project_id} not found"}
        tag = f"[{project_id}]"
        if tag not in subject:
            subject = f"{subject} {tag}"
        did = self.store.next_id("drafts", "DRF-")
        self.store.insert("drafts", {"id": did, "project_id": project_id, "to": to, "subject": subject,
                                     "body": body, "language": language, "attachments": attachments or [],
                                     "status": "draft"})
        return {"draft_id": did, "subject": subject, "sent": False}

    def t_request_approval(self, project_id: str, kind: str, draft_id: str, offer_no: str, doubts: list[str]) -> dict:
        if not self.store.get("drafts", draft_id):
            return {"error": f"draft {draft_id} not found"}
        aid = self.store.next_id("approvals", "APR-")
        self.store.insert("approvals", {"id": aid, "project_id": project_id, "kind": kind, "draft_id": draft_id,
                                        "offer_no": offer_no, "doubts": doubts, "decision": "pending"})
        self.store.update("projects", project_id, {"status": "OFFER_APPROVAL"})
        return {"approval_id": aid, "decision": "pending"}

    def t_submit_result(self, status: str, summary: str, confidence: float, project_id: str = "",
                        unmatched_requests: list[str] | None = None, doubts: list[str] | None = None) -> dict:
        if project_id and self.store.get("projects", project_id):
            self.store.update("projects", project_id, {"summary": summary, "status": status})
        self.result = {"status": status, "project_id": project_id or None, "summary": summary,
                       "confidence": confidence, "unmatched_requests": unmatched_requests or [], "doubts": doubts or []}
        return {"ok": True}
