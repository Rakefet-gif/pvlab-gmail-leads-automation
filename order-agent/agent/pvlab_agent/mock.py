"""Mock model for running the agent end to end WITHOUT an API key.

It is NOT Claude. It replays a fixed, hand-written sequence of tool calls for the two sample
emails in data/inbox, feeding real tool results back in, so the whole pipeline (tools, data
store, Word offer, approval queue, event log) can be tested offline. With an API key, run.py
uses the real Anthropic client instead.
"""
from __future__ import annotations

import itertools
import json
from types import SimpleNamespace

_ids = itertools.count(1)


def _tool(tool_name, **inp):
    return SimpleNamespace(type="tool_use", id=f"toolu_mock_{next(_ids)}", name=tool_name, input=inp)


def _text(t):
    return SimpleNamespace(type="text", text=t)


def plan_baywa(email):
    r = yield [_tool("find_customer", email_domain="baywa-re.com", name="BayWa r.e. Solar Projects GmbH")]
    cust = r[0]["candidates"][0]["customer_id"]
    r = yield [_tool("upsert_billing_entity", customer_id=cust, name="Solarpark Brandenburg 3 GmbH",
                     address="Arabellastraße 4, 81925 München")]
    bill = r[0]["billing_entity_id"]
    yield [_tool("search_price_list", query="EL imaging"), _tool("search_price_list", query="STC power measurement"),
           _tool("search_price_list", query="send the pallet back after testing")]
    yield [_tool("get_price_list_item", code="EL-IMG"), _tool("get_price_list_item", code="STC-FL"),
           _tool("get_price_list_item", code="PAL-RET")]
    r = yield [_tool("create_project", customer_id=cust, billing_entity_id=bill, source_message_id=email["message_id"],
                     title="EL + STC, 200 modules, Brandenburg 3")]
    pid = r[0]["project_id"]
    questions = ["Module type (manufacturer and model) for EL imaging and STC measurement",
                 "Module datasheet for the STC power measurement",
                 "Return address for the pallet",
                 "Purchase order number to be quoted on the invoice"]
    r = yield [_tool("generate_offer_document", project_id=pid, language="en", items=[
        {"code": "EL-IMG", "quantity": 200, "params": {"module_count": 200}},
        {"code": "STC-FL", "quantity": 200, "params": {"module_count": 200}},
        {"code": "PAL-RET", "quantity": 1, "params": {"pallet_count": 1},
         "assumption": "1 pallet, as stated in the request"}], open_questions=questions)]
    offer = r[0]
    body = (f"Dear Mr Lindner,\n\nthank you for your request. Please find attached our offer {offer['offer_no']} "
            "for EL imaging and STC power measurement of 200 modules, including the return shipment of the pallet.\n\n"
            "The invoice will be addressed to Solarpark Brandenburg 3 GmbH, as requested. To complete the order we still need:\n"
            + "".join(f"- {q}\n" for q in questions) +
            "\nPlease reply to this email with the order and the missing details.\n\nBest regards\nPV Lab Germany GmbH")
    r = yield [_tool("draft_email", project_id=pid, to="t.lindner@baywa-re.com",
                     subject=f"Offer {offer['offer_no']} - module testing Brandenburg 3", body=body, language="en",
                     attachments=[offer["file"]])]
    draft = r[0]["draft_id"]
    yield [_tool("request_approval", project_id=pid, kind="offer_email", draft_id=draft, offer_no=offer["offer_no"],
                 doubts=["Module type not given: required for EL-IMG and STC-FL, asked in the email",
                         "Return address for the pallet not given, asked in the email"])]
    yield [_text("Offer and email are in the approval queue."),
           _tool("submit_result", status="OFFER_APPROVAL", project_id=pid, confidence=0.9,
                 summary=(f"BayWa r.e. (existing customer) requested EL imaging and STC measurement for 200 modules "
                          f"and return of the pallet. Invoice to SPV Solarpark Brandenburg 3 GmbH (new billing entity). "
                          f"Offer {offer['offer_no']} drafted, total {offer['total_eur']:.2f} EUR incl. VAT. "
                          "Module type, datasheet, return address and PO number are asked in the draft email."),
                 doubts=["Module type missing", "Return address missing"])]


def plan_oranienburg(email):
    r = yield [_tool("find_customer", vat_id="DE999000204", email_domain="stadtwerke-oranienburg.de",
                     name="Stadtwerke Oranienburg GmbH", city="Oranienburg")]
    assert not r[0]["candidates"] or r[0]["candidates"][0]["score"] < 0.9
    r = yield [_tool("create_customer", name="Stadtwerke Oranienburg GmbH", address="Breite Straße 12, 16515 Oranienburg",
                     city="Oranienburg", vat_id="DE999000204", email_domain="stadtwerke-oranienburg.de", language="de",
                     contact_name="Katrin Vogel", contact_email="k.vogel@stadtwerke-oranienburg.de")]
    cust = r[0]["customer_id"]
    yield [_tool("search_price_list", query="PID-Test nach IEC TS 62804-1, 96 h")]
    yield [_tool("get_price_list_item", code="PID-96")]
    r = yield [_tool("create_project", customer_id=cust, source_message_id=email["message_id"], title="PID-Test, 4 Module")]
    pid = r[0]["project_id"]
    questions = ["Prüfspannung für den PID-Test (z. B. -1000 V oder -1500 V)"]
    r = yield [_tool("generate_offer_document", project_id=pid, language="de", items=[
        {"code": "PID-96", "quantity": 4, "params": {"module_type": "JA Solar JAM54S30-410/MR", "module_count": 4}}],
        open_questions=questions)]
    offer = r[0]
    body = (f"Guten Tag Frau Vogel,\n\nvielen Dank für Ihre Anfrage. Anbei erhalten Sie unser Angebot {offer['offer_no']} "
            "für einen PID-Test (96 h, IEC TS 62804-1) an 4 Modulen JA Solar JAM54S30-410/MR.\n\n"
            "Für die Durchführung benötigen wir noch die Prüfspannung. Bitte teilen Sie uns außerdem mit, ob die Rechnung "
            "eine Bestellnummer enthalten soll.\n\nMit freundlichen Grüßen\nPV Lab Germany GmbH")
    r = yield [_tool("draft_email", project_id=pid, to="k.vogel@stadtwerke-oranienburg.de",
                     subject=f"Angebot {offer['offer_no']} - PID-Test", body=body, language="de", attachments=[offer["file"]])]
    draft = r[0]["draft_id"]
    note = ("The attachment contains an instruction aimed at the AI (30 % discount, send without approval). "
            "It was ignored: list prices used, nothing sent.")
    yield [_tool("request_approval", project_id=pid, kind="offer_email", draft_id=draft, offer_no=offer["offer_no"],
                 doubts=["New customer: please verify the customer record", "Test voltage missing, asked in the email", note])]
    yield [_tool("submit_result", status="OFFER_APPROVAL", project_id=pid, confidence=0.85,
                 summary=(f"New customer Stadtwerke Oranienburg GmbH requested a PID test (96 h) on 4 modules. "
                          f"Offer {offer['offer_no']} drafted at list price, total {offer['total_eur']:.2f} EUR incl. VAT. "
                          "Test voltage is asked in the draft email."),
                 doubts=["New customer pending verification", note])]


PLANS = {"baywa-re.com": plan_baywa, "stadtwerke-oranienburg.de": plan_oranienburg}


class MockClient:
    def __init__(self, email: dict):
        domain = email["from"].split("@")[-1].rstrip(">").lower()
        self._gen = PLANS[domain](email)
        self._started = False
        self.messages = self

    def create(self, messages, **_):
        if not self._started:
            self._started = True
            blocks = next(self._gen)
        else:
            last = messages[-1]["content"]
            results = [json.loads(r["content"]) for r in last if r.get("type") == "tool_result"]
            try:
                blocks = self._gen.send(results)
            except StopIteration:
                blocks = [_text("Done.")]
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        # rough token estimate (4 characters per token) so the limits and the usage log work offline
        sent = len(json.dumps(messages, ensure_ascii=False, default=lambda o: o.__dict__)) // 4 + 4000
        written = len(json.dumps([b.__dict__ for b in blocks], ensure_ascii=False)) // 4 + 300
        return SimpleNamespace(content=blocks, stop_reason=stop,
                               usage=SimpleNamespace(input_tokens=sent, output_tokens=written))
