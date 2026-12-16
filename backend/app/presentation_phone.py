"""Short-lived links for recording a demo buyer's response from a phone."""

from hashlib import sha256
import hmac
import os
import re
from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Path
from fastapi.responses import HTMLResponse, JSONResponse

from backend.app.presentation_card import qr_image
from backend.app.presentation_link import PAGE_HEADERS, TOKEN_PATTERN, presentation_origin
from merchant_integration_routes import owner_write
from operators import Operator
import service
from presentation_routes import OrderNumber, Presentation, _can_send, _order, linked_order_id, presentation, presentation_settings
from records import audit, connect, select_orders, write
from storage import update_state


router = APIRouter(prefix="/presentation", include_in_schema=False)
PhoneToken = Annotated[str, Path(pattern=TOKEN_PATTERN)]
TTL_SECONDS = 300
PHONE_SOURCE = "presentation_phone"


def _signature(config, order_id, expires):
    payload = f"phone-link/v1:{config.tenant}:{config.shop}:{config.phone}:{order_id}:{expires}"
    return hmac.new(config.key.encode(), payload.encode(), sha256).hexdigest()


def _verify_token(config, token):
    if not re.fullmatch(TOKEN_PATTERN, token):
        raise HTTPException(404, "Phone link not found")
    order_id, expires, supplied = token.split(".")
    if not hmac.compare_digest(_signature(config, order_id, expires), supplied):
        raise HTTPException(404, "Phone link not found")
    if time() >= int(expires):
        raise HTTPException(410, "This phone link has expired")
    return order_id


def _screen(external_id, title, detail, *, choices=False, status_code=200):
    form = '''<form method="post">
  <button name="choice" value="confirm">Confirm order</button>
  <button name="choice" value="cancel">Cancel order</button>
</form>''' if choices else ""
    return HTMLResponse(f'''<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | COD-Guard</title>
<style>
:root {{ color-scheme: light; font-family: 'Segoe UI', system-ui, sans-serif;
  background: #edf4f2; color: #162f2d; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; min-height: 100svh; display: grid; grid-template-columns: minmax(0, 1fr);
  place-items: center; padding: 20px; }}
main {{ width: min(100%, 430px); background: #fcfffd; border: 1px solid #b6ccc5;
  border-radius: 20px; overflow: hidden; box-shadow: 0 12px 30px #12382e16; }}
header {{ padding: 17px 24px; color: #f4fff9; background: #143e38; font-weight: 750; }}
article {{ padding: 25px 24px 28px; }}
dl {{ margin: 0 0 25px; padding-bottom: 17px; border-bottom: 1px dashed #8bad9f;
  display: flex; align-items: baseline; flex-wrap: wrap; gap: .4rem 1rem; }}
dt {{ color: #3d5c56; }} dd {{ margin: 0; font-weight: 750; overflow-wrap: anywhere; }}
h1 {{ font: 700 clamp(2rem, 7vw, 2.75rem)/1.04 Georgia, serif; margin: 0; }}
p {{ margin: 1rem 0 0; color: #3d5c56; line-height: 1.5; }}
form {{ display: grid; gap: 10px; margin-top: 27px; }}
button {{ min-height: 53px; border: 1px solid #0c594d; border-radius: 10px;
  background: #0c594d; color: white; font: inherit; font-weight: 700; cursor: pointer; }}
button[value="cancel"] {{ background: #fcfffd; color: #162f2d; border-color: #8bad9f; }}
button:focus-visible {{ outline: 3px solid #935416; outline-offset: 3px; }}
</style>
<main>
  <header>COD-Guard</header>
  <article>
    <dl><dt>Classroom test order</dt><dd>#{external_id}</dd></dl>
    <h1>{title}</h1>
    <p>{detail}</p>
    {form}
  </article>
</main>
</html>''', headers=PAGE_HEADERS, status_code=status_code)


def _issue(external_id, config):
    if not _can_send(config, *_order(config, external_id)):
        raise HTTPException(409, "Use an open and unreviewed COD checkout with the presentation phone")
    expires = int(time()) + TTL_SECONDS
    signature = _signature(config, external_id, expires)
    return {"mode": "classroom_phone_link", "expires_in_seconds": TTL_SECONDS,
            "path": f"/presentation/verify/{external_id}.{expires}.{signature}"}


@router.post("/orders/{external_id}/phone")
def issue(external_id: OrderNumber, config: Presentation = Depends(presentation)):
    return JSONResponse(_issue(external_id, config), headers={"Cache-Control": "no-store"})


def portal_phone_available(order, assessment, operator):
    if operator.role != "owner" or not (origin := os.environ.get("COD_GUARD_PRESENTATION_PHONE_ORIGIN")):
        return False
    external_id = order.get("source_order_id")
    if order["data_source"] != "SHOPIFY" or not external_id:
        return False
    try:
        presentation_origin(origin, allow_lan=True)
        config = presentation_settings()
        if operator.tenant_id != config.tenant or not _can_send(config, order, assessment):
            return False
        with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
            return linked_order_id(db, config, external_id) == order["order_id"]
    except (HTTPException, ValueError):
        return False


@router.post("/portal/orders/{external_id}/phone")
def portal_issue(external_id: OrderNumber, operator: Operator = Depends(owner_write)):
    config = presentation_settings()
    if operator.tenant_id != config.tenant:
        raise HTTPException(404, "Classroom phone verification is unavailable for this store")
    try:
        origin = presentation_origin(os.environ.get("COD_GUARD_PRESENTATION_PHONE_ORIGIN", ""), allow_lan=True)
    except ValueError:
        raise HTTPException(503, "Configure the classroom phone relay first") from None
    issued = _issue(external_id, config)
    phone_url = origin + issued["path"]
    return JSONResponse({"phone_url": phone_url, "qr_png": qr_image(phone_url),
                         "expires_in_seconds": issued["expires_in_seconds"]},
                        headers={"Cache-Control": "no-store"})


@router.get("/verify/{token}", response_class=HTMLResponse)
def show(token: PhoneToken):
    config = presentation_settings()
    external_id = _verify_token(config, token)
    if not _can_send(config, *_order(config, external_id)):
        return _screen(external_id, "This order has changed", "Ask the presenter to check the order.", status_code=409)
    return _screen(external_id, "Confirm your order", "Choose whether to keep this cash-on-delivery test order.",
                   choices=True)


@router.post("/verify/{token}", response_class=HTMLResponse)
def respond(token: PhoneToken, choice: Annotated[Literal["confirm", "cancel"], Form()]):
    config = presentation_settings()
    external_id = _verify_token(config, token)
    if not record_demo_reply(config, external_id, choice, PHONE_SOURCE, validate=lambda: _verify_token(config, token)):
        return _screen(external_id, "Response already closed", "Ask the presenter to check the order.", status_code=409)
    if choice == "confirm":
        return _screen(external_id, "Order confirmed", "COD-Guard recorded your response for this test order.")
    return _screen(external_id, "Order cancelled", "COD-Guard recorded your response for this test order.")


def record_demo_reply(config, external_id, choice, source, *, validate, scenario=None, message_key=None):
    """Use the order lock to give the first valid classroom reply the decision."""
    with write(service.STATE_PATH, tenant_id=config.tenant) as db:
        order_id = linked_order_id(db, config, external_id)
        orders = select_orders(db, config.tenant, order_id=order_id)
        if not orders:
            raise HTTPException(404, "Test order is unavailable")
        order = orders[0]
        with update_state(db, config.tenant, (order_id,), emit_integrations=False) as state:
            if validate() is False:
                return False
            assessment = service.assess_order(order, state=state)
            if not _can_send(config, order, assessment, existing_reply=True):
                return False
            if scenario:
                if db.execute("""SELECT 1 FROM audit_events WHERE tenant_id=? AND order_id=?
                    AND action='buyer_conversation_issue' AND reference=?""",
                              (config.tenant, order_id, f"{scenario}:{message_key}")).fetchone():
                    return False
                first = db.execute("""SELECT 1 FROM audit_events WHERE tenant_id=? AND order_id=?
                    AND action='buyer_conversation_issue'""", (config.tenant, order_id)).fetchone() is None
                audit(db, config.tenant, source, "buyer_conversation_issue", order_id=order_id,
                      reference=f"{scenario}:{message_key}")
                return first
            if choice == "confirm" and assessment["buyer_scenario"] in ("address_change", "delay"):
                return False
            intent = "CONFIRM" if choice == "confirm" else "DENY"
            service.apply_verification(state, order, choice.title(), intent, source, source)
    return True
