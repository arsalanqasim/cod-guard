"""Meta test-number adapter for the single classroom store and test recipient."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import hmac
import json
import os
import re
from secrets import token_urlsafe
import sqlite3
from time import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
import httpx
from starlette.concurrency import run_in_threadpool

from backend.app.presentation_link import META_CALLBACK_LIMIT
import service
from presentation_phone import record_demo_reply
from presentation_routes import OrderNumber, Presentation, _can_send, _order, presentation, presentation_settings
from records import StateUnavailable
from whatsapp_cloud import signed_callback


router = APIRouter(prefix="/presentation", include_in_schema=False)
WINDOW = 24 * 60 * 60
REPLY_TTL = 15 * 60
SOURCE = "presentation_whatsapp"
MESSAGE_ID = re.compile(r"wamid\.[A-Za-z0-9_+/=.-]{1,240}")
ATTEMPT_ID = re.compile(r"[A-Za-z0-9_-]{32}")


@dataclass(frozen=True, repr=False)
class Meta:
    waba: str
    sender: str
    app_secret: str
    verify_token: str
    token: str
    version: str


def _meta():
    fields = [os.environ.get(f"COD_GUARD_PRESENTATION_META_{name}", "")
              for name in ("WABA_ID", "PHONE_NUMBER_ID", "APP_SECRET", "VERIFY_TOKEN", "GRAPH_VERSION")]
    waba, sender, secret, verify, version = fields
    token = os.environ.get("COD_GUARD_WHATSAPP_SYSTEM_USER_TOKEN", "")
    if (not all(re.fullmatch(r"[0-9]{1,32}", item) for item in (waba, sender))
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", secret)
            or not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", verify)
            or not re.fullmatch(r"v[0-9]{2}\.0", version) or not re.fullmatch(r"[A-Za-z0-9_-]{16,8192}", token)):
        raise HTTPException(503, "Meta test-number configuration is incomplete")
    return Meta(waba, sender, secret, verify, token, version)


@contextmanager
def _ledger():
    path = service.STATE_PATH.with_name("presentation-meta.sqlite3")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS windows (
                scope TEXT PRIMARY KEY, at INTEGER NOT NULL, opted_in INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                scope TEXT NOT NULL, checkout TEXT NOT NULL, token TEXT NOT NULL UNIQUE,
                at INTEGER NOT NULL, sid TEXT, status TEXT NOT NULL, PRIMARY KEY (scope, checkout))""")
            yield db
    except (OSError, sqlite3.Error) as exc:
        raise StateUnavailable("Meta test-number ledger is unavailable") from exc


def _scope(config, meta):
    return hmac.digest(config.key.encode(), f"{config.tenant}:{config.shop}:{config.phone}:{meta.waba}:{meta.sender}".encode(),
                       "sha256").hex()


def _open(db, scope, *, sending=False):
    row = db.execute("SELECT at,opted_in FROM windows WHERE scope=?", (scope,)).fetchone()
    return bool(row and row["opted_in"] and (not sending or time() - row["at"] < WINDOW))


def _graph(meta, payload):
    with httpx.Client(trust_env=False, timeout=8) as client:
        return client.post(f"https://graph.facebook.com/{meta.version}/{meta.sender}/messages",
                           headers={"Authorization": f"Bearer {meta.token}"}, json=payload)


@router.post("/orders/{external_id}/meta")
def send(external_id: OrderNumber, config: Presentation = Depends(presentation)):
    meta = _meta()
    if not _can_send(config, *_order(config, external_id)):
        raise HTTPException(409, "Use an open unreviewed COD checkout with the configured test phone")
    scope, attempt = _scope(config, meta), token_urlsafe(24)
    with _ledger() as db:
        db.execute("BEGIN IMMEDIATE")
        if not _open(db, scope, sending=True):
            raise HTTPException(409, "Send START COD from the test phone to open a fresh WhatsApp window")
        claimed = db.execute("""INSERT INTO attempts (scope,checkout,token,at,status) VALUES (?,?,?,?,'submitting')
            ON CONFLICT (scope,checkout) DO NOTHING""", (scope, external_id, attempt, int(time()))).rowcount
    if not claimed:
        raise HTTPException(409, "A Meta send was already attempted for this checkout")
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": config.phone,
               "type": "interactive", "biz_opaque_callback_data": attempt,
               "interactive": {"type": "button", "body": {
                   "text": f"COD-Guard classroom test order {external_id}. Do you want to keep this order?"},
                   "footer": {"text": "Reply STOP to end classroom test messages."},
                   "action": {"buttons": [
                       {"type": "reply", "reply": {"id": f"{attempt}.{choice}", "title": choice.title()}}
                       for choice in ("confirm", "cancel")
                   ]}}}
    status, sid = "unconfirmed", None
    try:
        result = _graph(meta, payload)
        if result.is_success:
            candidate = result.json()["messages"][0]["id"]
            if isinstance(candidate, str) and MESSAGE_ID.fullmatch(candidate):
                sid, status = candidate, "accepted"
        elif 400 <= result.status_code < 500:
            status = "rejected"
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        pass
    with _ledger() as db:
        db.execute("""UPDATE attempts SET sid=COALESCE(sid,?),status=?
            WHERE token=? AND status='submitting'""", (sid, status, attempt))
        status = db.execute("SELECT status FROM attempts WHERE token=?", (attempt,)).fetchone()["status"]
    return {"mode": "meta_whatsapp_test_number", "shopify_order_id": external_id, "status": status}


def _message(config, scope, message):
    if message.get("from") != config.phone:
        return
    kind = message.get("type")
    if kind == "text":
        raw = (message.get("text") or {}).get("body")
        timestamp = message.get("timestamp")
        if not isinstance(raw, str) or not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{1,12}", timestamp):
            return
        at, text = int(timestamp), raw.strip().casefold()
        if text not in ("start cod", "stop") or not 0 < at <= time():
            return
        with _ledger() as db:
            changed = db.execute("""INSERT INTO windows VALUES (?,?,?) ON CONFLICT(scope) DO UPDATE
                SET at=excluded.at,opted_in=excluded.opted_in WHERE excluded.at>windows.at
                OR (excluded.at=windows.at AND excluded.opted_in=0)""", (scope, at, int(text == "start cod"))).rowcount
            if changed and text == "stop":
                db.execute("""UPDATE attempts SET status='stopped' WHERE scope=?
                    AND status IN ('submitting','unconfirmed','accepted')""", (scope,))
        return
    interaction = message.get("interactive") or {}
    if kind != "interactive" or interaction.get("type") != "button_reply":
        return
    button = (interaction.get("button_reply") or {}).get("id")
    context = (message.get("context") or {}).get("id")
    if not isinstance(button, str) or not isinstance(context, str) or not MESSAGE_ID.fullmatch(context):
        return
    token, _, choice = button.partition(".")
    if not ATTEMPT_ID.fullmatch(token) or choice not in ("confirm", "cancel"):
        return
    with _ledger() as db:
        row = db.execute("SELECT checkout,at,sid,status FROM attempts WHERE token=? AND scope=?", (token, scope)).fetchone()
    if not row or time() - row["at"] >= REPLY_TTL:
        return
    if not row["sid"] and row["status"] in ("submitting", "unconfirmed"):
        raise HTTPException(503, "Waiting for Meta submission receipt")
    if row["status"] != "accepted" or row["sid"] != context:
        return

    def still_valid():
        with _ledger() as db:
            current = db.execute("SELECT status FROM attempts WHERE token=? AND scope=?", (token, scope)).fetchone()
            return bool(current and current["status"] == "accepted" and _open(db, scope) and time() - row["at"] < REPLY_TTL)

    try:
        record_demo_reply(config, row["checkout"], choice, SOURCE, validate=still_valid)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise


def _status(scope, phone, status):
    token, sid = status.get("biz_opaque_callback_data"), status.get("id")
    if (status.get("recipient_id") != phone or status.get("status") not in ("sent", "delivered", "read")
            or not isinstance(token, str) or not ATTEMPT_ID.fullmatch(token)
            or not isinstance(sid, str) or not MESSAGE_ID.fullmatch(sid)):
        return
    with _ledger() as db:
        db.execute("""UPDATE attempts SET sid=?,status='accepted'
            WHERE token=? AND scope=? AND sid IS NULL AND status IN ('submitting','unconfirmed')""", (sid, token, scope))


def _process(config, meta, payload):
    if payload.get("object") != "whatsapp_business_account":
        return
    scope = _scope(config, meta)
    for entry in payload.get("entry", []):
        if entry.get("id") != meta.waba:
            continue
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if change.get("field") != "messages" or value.get("metadata", {}).get("phone_number_id") != meta.sender:
                continue
            for status in value.get("statuses", []):
                _status(scope, config.phone, status)
            for message in value.get("messages", []):
                _message(config, scope, message)


@router.get("/meta/webhook")
def challenge(request: Request):
    presentation_settings()
    meta = _meta()
    query = request.query_params
    token, value = query.get("hub.verify_token", ""), query.get("hub.challenge", "")
    if (query.get("hub.mode") != "subscribe" or not token.isascii()
            or not hmac.compare_digest(token, meta.verify_token) or not re.fullmatch(r"[0-9]{1,128}", value)):
        raise HTTPException(403, "Meta callback verification failed")
    return PlainTextResponse(value, headers={"Cache-Control": "no-store"})


@router.post("/meta/webhook")
async def callback(request: Request):
    config, meta = presentation_settings(), _meta()
    raw = await request.body()
    if len(raw) > META_CALLBACK_LIMIT:
        raise HTTPException(413, "Meta callback too large")
    if not signed_callback(meta, raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(401, "Invalid Meta signature")
    try:
        await run_in_threadpool(_process, config, meta, json.loads(raw))
    except (AttributeError, TypeError, ValueError, RecursionError):
        raise HTTPException(422, "Invalid Meta callback") from None
    return {"ok": True}
