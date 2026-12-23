#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OSINT Telegram Bot — v6.6 "WARRIOR EDITION + API REPLACEMENT"
Developer : Tr!devcyber warrior
"""

import os
import re
import json
import html
import time
import hashlib
import asyncio
import logging
import base64
from datetime import datetime, timezone, date

import aiohttp
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from motor.motor_asyncio import AsyncIOMotorClient

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputFile,
    LinkPreviewOptions,
    BotCommand,
)
from telegram.constants import ParseMode, ChatAction
from telegram.error import Forbidden, BadRequest, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ─────────────────────────── CONFIG (all from env) ───────────────────────────
BOT_TOKEN  = os.getenv("BOT_TOKEN", "")
DEV_NAME   = os.getenv("DEV_NAME", "Tridevcyber warrior")
DEV_HANDLE = os.getenv("DEV_HANDLE", "@tridevcyber_api")
MAX_MSG    = 3900
BANNER_URL = os.getenv("BANNER_URL", "https://kommodo.ai/i/2zPw8xkS4dhqohoYPUoy")
START_TIME = time.time()

API_KEY    = os.getenv("OSINT_API_KEY", "")
API_BASE   = os.getenv("OSINT_API_BASE", "https://osint-apis-hub.onrender.com/api")
NITIN_BASE = os.getenv("NITIN_BASE", "https://nitin-developer-api-paid.nitinshab43.workers.dev/api")
NITIN_KEY  = os.getenv("NITIN_KEY", "")

INFOAPI_BASE = os.getenv("INFOAPI_BASE", "https://infoapi.sahaditya7543.workers.dev")
PANAPI_BASE  = os.getenv("PANAPI_BASE", "https://pan-api-two.vercel.app")

_DEFAULT_ADMIN = os.getenv("ADMIN_IDS", "")
ADMIN_IDS = {
    int(x) for x in _DEFAULT_ADMIN.replace(" ", "").split(",")
    if x.strip().isdigit()
}

CHANNEL_ID   = os.getenv("CHANNEL_ID", "")
CHANNEL_LINK = os.getenv("CHANNEL_LINK", "")
FORCE_JOIN   = os.getenv("FORCE_JOIN", "1") == "1"

DEFAULT_CREDITS = int(os.getenv("DEFAULT_CREDITS", "5"))
DAILY_CREDITS   = int(os.getenv("DAILY_CREDITS", "10"))
SPECIAL_CREDITS = int(os.getenv("SPECIAL_CREDITS", "999"))

PAYMENT_HANDLE = os.getenv("PAYMENT_HANDLE", "@Sanaya1202")

MONGO_URI = os.getenv("MONGO_URI", "")
MONGO_DB  = os.getenv("MONGO_DB", "osint_bot")

RATION_API_KEY = os.getenv("RATION_API_KEY", "")
SAMAGRA_AUTH   = os.getenv("SAMAGRA_AUTH", "")

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("osint-bot")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36")

# ────────────────────────────── STARTUP VALIDATION ──────────────────────────────
_missing = []
if not BOT_TOKEN:       _missing.append("BOT_TOKEN")
if not MONGO_URI:       _missing.append("MONGO_URI")
if not ADMIN_IDS:       _missing.append("ADMIN_IDS")
if FORCE_JOIN and not CHANNEL_ID:
    _missing.append("CHANNEL_ID (FORCE_JOIN=1 hai)")
if not API_KEY:         _missing.append("OSINT_API_KEY")
if not RATION_API_KEY:  _missing.append("RATION_API_KEY")
if not SAMAGRA_AUTH:    _missing.append("SAMAGRA_AUTH")

if _missing:
    raise SystemExit("❌ Missing env vars: " + ", ".join(_missing))

# ────────────────────────────── MONGO ──────────────────────────────
_client = AsyncIOMotorClient(MONGO_URI)
_db = _client[MONGO_DB]
_users_col = _db["users"]
_history_col = _db["history"]
_blocked_col = _db["blocked_users"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _today_iso() -> str:
    return date.today().isoformat()


async def init_indexes():
    await _users_col.create_index("user_id", unique=True)
    await _history_col.create_index([("user_id", 1), ("_id", -1)])
    await _blocked_col.create_index("user_id", unique=True)


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


async def init_user(uid: int, name: str = "", username: str = "") -> None:
    now = _now_iso()
    await _users_col.update_one(
        {"user_id": uid},
        {
            "$setOnInsert": {
                "user_id": uid,
                "credits": DEFAULT_CREDITS,
                "last_credit_date": "",
                "is_blocked": 0,
                "is_special": 0,
                "joined": now,
            },
            "$set": {"name": name or "", "username": username or "", "last_seen": now},
        },
        upsert=True,
    )


async def get_credits(uid: int) -> int:
    doc = await _users_col.find_one({"user_id": uid}, {"credits": 1})
    return int(doc["credits"]) if doc else 0


async def set_credits(uid: int, credits: int) -> None:
    await _users_col.update_one({"user_id": uid}, {"$set": {"credits": credits}}, upsert=True)


async def change_credits(uid: int, amount: int) -> int:
    doc = await _users_col.find_one_and_update(
        {"user_id": uid},
        {"$inc": {"credits": amount}},
        upsert=True,
        return_document=True,
    )
    return int(doc["credits"]) if doc and "credits" in doc else amount


async def is_blocked(uid: int) -> bool:
    doc = await _users_col.find_one({"user_id": uid}, {"is_blocked": 1})
    return bool(doc and doc.get("is_blocked") == 1)


async def is_special(uid: int) -> bool:
    doc = await _users_col.find_one({"user_id": uid}, {"is_special": 1})
    return bool(doc and doc.get("is_special") == 1)


async def set_special(uid: int, special: bool) -> None:
    await _users_col.update_one(
        {"user_id": uid}, {"$set": {"is_special": 1 if special else 0}}, upsert=True
    )


async def block_user(uid: int, by: int, reason: str = "") -> None:
    await _blocked_col.update_one(
        {"user_id": uid},
        {"$set": {"user_id": uid, "blocked_by": by, "reason": reason,
                  "blocked_at": _now_iso()}},
        upsert=True,
    )
    await _users_col.update_one({"user_id": uid}, {"$set": {"is_blocked": 1}}, upsert=True)


async def unblock_user(uid: int) -> None:
    await _blocked_col.delete_one({"user_id": uid})
    await _users_col.update_one({"user_id": uid}, {"$set": {"is_blocked": 0}}, upsert=True)


async def get_blocked_users() -> list:
    return await _blocked_col.find({}).sort("blocked_at", -1).to_list(length=500)


async def all_users() -> list:
    return await _users_col.find({}).sort("joined", 1).to_list(length=5000)


async def add_history(uid: int, query: str, tool: str) -> None:
    await _history_col.insert_one(
        {"user_id": uid, "query": query, "tool": tool, "ts": _now_iso()}
    )


async def get_history(uid: int, limit: int = 50) -> list:
    return await _history_col.find({"user_id": uid}).sort("_id", -1).limit(limit).to_list(length=limit)


async def check_and_give_daily(uid: int) -> bool:
    today = _today_iso()
    doc = await _users_col.find_one({"user_id": uid}, {"last_credit_date": 1})
    last = doc.get("last_credit_date", "") if doc else ""
    if last != today:
        await _users_col.update_one(
            {"user_id": uid},
            {"$inc": {"credits": DAILY_CREDITS}, "$set": {"last_credit_date": today}},
            upsert=True,
        )
        return True
    return False


# ────────────────────────────── HELPERS ──────────────────────────────
def digits(q: str, n: int) -> str:
    d = re.sub(r"\D", "", q or "")
    return d[-n:] if len(d) > n else d


def alnum(q: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", q or "").upper()


def leak_query(q: str) -> str:
    q = (q or "").strip()
    if re.fullmatch(r"[\d\s+\-()]+", q):
        return "91" + digits(q, 10)
    return q


def uptime() -> str:
    s = int(time.time() - START_TIME)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    bits = []
    if d: bits.append(f"{d}d")
    if h: bits.append(f"{h}h")
    if m: bits.append(f"{m}m")
    bits.append(f"{s}s")
    return " ".join(bits)


def _smart_get(obj, keys):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys:
                return v
        for v in obj.values():
            res = _smart_get(v, keys)
            if res is not None:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = _smart_get(item, keys)
            if res is not None:
                return res
    return None


# ────────────────────────────── CHANNEL CHECK ──────────────────────────────
async def check_channel_membership(ctx: ContextTypes.DEFAULT_TYPE, uid: int) -> bool:
    if not FORCE_JOIN:
        return True
    try:
        member = await ctx.bot.get_chat_member(CHANNEL_ID, uid)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        log.warning("channel check failed %s: %s", uid, e)
        return False


def channel_join_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)],
        [InlineKeyboardButton("✅ I've Joined", callback_data="check_join")],
    ])


CHANNEL_MSG = (
    "🔒 <b>Channel Membership Required</b>\n\n"
    "Bot use karne ke liye pehle hamara channel join karo.\n"
    "Join ke baad <b>I've Joined</b> button dabao."
)


# ────────────────────────────── ENSURE & CHARGE ──────────────────────────────
async def ensure_and_charge(ctx: ContextTypes.DEFAULT_TYPE, uid: int, chat_id: int) -> bool:
    if is_admin(uid):
        return True

    if not await check_channel_membership(ctx, uid):
        await ctx.bot.send_message(chat_id, CHANNEL_MSG,
                                   reply_markup=channel_join_kb(),
                                   parse_mode=ParseMode.HTML)
        return False

    if await is_blocked(uid):
        await ctx.bot.send_message(
            chat_id,
            "⚠️ <b>Your account has been blocked.</b>\n\nContact admin for more info.",
            parse_mode=ParseMode.HTML,
        )
        return False

    await init_user(uid)

    if await is_special(uid):
        return True

    credits = await get_credits(uid)
    if credits <= 0:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("💳 Buy Credits", callback_data="buy_credits")],
            [InlineKeyboardButton("🎁 Get Daily Credits", callback_data="daily_credits")],
        ])
        await ctx.bot.send_message(
            chat_id,
            "❌ <b>No credits left.</b>\n\nBuy credits or claim daily free credits.",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )
        return False

    await set_credits(uid, credits - 1)
    return True


async def refund_credit(uid: int) -> None:
    if not await is_special(uid):
        await change_credits(uid, 1)


# ────────────────────────────── RATION LOOKUP ──────────────────────────────
class _RationLookup:
    AES_KEY = bytes.fromhex("64ca098b0a8481987615e69b0f8d43ef")
    AES_IV  = bytes.fromhex("6e696340696d70647323646564757030")
    BASE    = "https://meraration.nic.in/onorc/v1"

    @classmethod
    def _encrypt(cls, aadhar: str) -> str:
        cipher = AES.new(cls.AES_KEY, AES.MODE_CBC, cls.AES_IV)
        ct = cipher.encrypt(pad(aadhar.encode("utf-8"), AES.block_size))
        return base64.b64encode(base64.b64encode(ct)).decode("utf-8")

    @classmethod
    def get_ration_card(cls, aadhar_number: str) -> dict:
        aadhar = re.sub(r"\s+", "", aadhar_number or "")
        if not aadhar.isdigit() or len(aadhar) != 12:
            return {"success": False, "error": "Aadhaar must be exactly 12 digits"}

        session = requests.Session()
        session.headers.update({
            "User-Agent": "Dart/3.5 (dart:io)",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": "Bearer",
            "Language": "en",
            "Key": RATION_API_KEY,
        })

        try:
            resp = session.post(
                f"{cls.BASE}/verifyAadharNumber",
                json={"aadharNumber": cls._encrypt(aadhar), "forceUpdate": ""},
                timeout=30,
            )
        except requests.exceptions.RequestException as e:
            return {"success": False, "error": f"Network error: {e}"}

        try:
            body = resp.json()
        except ValueError:
            return {"success": False,
                    "error": f"Non-JSON response (HTTP {resp.status_code}): {resp.text[:200]}"}

        if body.get("success"):
            data = body.get("data") or {}
            return {
                "success": True,
                "rationCardNumber": data.get("rationCardNumber"),
                "txnId": data.get("txnId"),
                "imeiNo": data.get("imeiNo", "N/A"),
                "message": data.get("message", "Success"),
            }

        return {
            "success": False,
            "error": body.get("message") or body.get("error") or f"HTTP {resp.status_code}",
            "raw": body,
        }


ration_lookup = _RationLookup


# ────────────────────────────── SAMAGRA LOOKUP ──────────────────────────────
class _SamagraLookup:
    BASE = "https://samagra.gov.in/Services/"
    VERSION_URL = BASE + "CommonWebApi.svc/GetAppVersion"
    DETAILS_URL = BASE + "CommonWebApi.svc/GetDetailsBySamagra"
    CACHE_FILE = "samagra_keys.json"
    KEY_TTL = 6 * 3600

    _ettpe = None
    _ttl_checked = False

    @classmethod
    def _headers(cls):
        return {
            "User-Agent": "okhttp/4.12.0",
            "Content-Type": "application/json; charset=UTF-8",
            "Authorization": SAMAGRA_AUTH,
        }

    @classmethod
    def _aes_key(cls, secret: str) -> bytes:
        return hashlib.sha256(secret.encode("utf-8")).digest()

    @classmethod
    def _decrypt(cls, b64_wire: str, secret: str) -> str:
        blob = base64.b64decode(b64_wire)
        iv, body = blob[:12], blob[12:]
        ct, tag = body[:-16], body[-16:]
        cipher = AES.new(cls._aes_key(secret), AES.MODE_GCM, nonce=iv, mac_len=16)
        return cipher.decrypt_and_verify(ct, tag).decode("utf-8")

    @classmethod
    def _ensure_key(cls):
        if cls._ettpe and not cls._ttl_checked:
            cls._ttl_checked = True
            return
        try:
            with open(cls.CACHE_FILE) as f:
                d = json.load(f)
            if time.time() - d.get("ts", 0) < cls.KEY_TTL:
                cls._ettpe = d.get("ettpe")
                cls._ttl_checked = True
                return
        except Exception:
            pass
        cls._fetch_key()

    @classmethod
    def _fetch_key(cls):
        try:
            r = requests.post(cls.VERSION_URL, headers=cls._headers(), json={},
                              timeout=20, verify=False)
            text = r.content.decode("utf-8-sig", errors="ignore").strip()
            j = json.loads(text)
            if j.get("status") != "Success":
                return
            rows = j.get("data") or []
            if not rows:
                return
            cls._ettpe = rows[0].get("E1")
            try:
                with open(cls.CACHE_FILE, "w") as f:
                    json.dump({"ettpe": cls._ettpe, "ts": time.time()}, f)
            except Exception:
                pass
        except Exception as e:
            log.warning("samagra key fetch: %s", e)

    @classmethod
    def _post_decrypt(cls, url, payload):
        try:
            r = requests.post(url, headers=cls._headers(), json=payload,
                              timeout=25, verify=False)
            if r.status_code != 200:
                return {"_error": f"HTTP {r.status_code}"}
            text = r.content.decode("utf-8-sig", errors="ignore").strip()
            j = json.loads(text)
        except Exception as e:
            return {"_error": f"net/parse: {e}"}

        if j.get("status") != "Success" or j.get("code") != 200:
            return {"_error": j.get("message") or f"{j.get('status')} {j.get('code')}"}

        data = j.get("data")
        if isinstance(data, str) and len(data) > 30:
            if not cls._ettpe:
                return {"_error": "Ettpe missing"}
            try:
                pt = cls._decrypt(data, cls._ettpe)
            except Exception as e:
                return {"_error": f"decrypt: {e}"}
            try:
                return json.loads(pt)
            except Exception:
                return {"_raw": pt}
        return data

    @classmethod
    def get_user_ids(cls, mobile):
        cls._ensure_key()
        res = cls._post_decrypt(cls.DETAILS_URL,
                                {"samagraID": "0", "MobileNo": mobile})
        if not res or (isinstance(res, dict) and res.get("_error")):
            return [], (res or {}).get("_error", "no response")
        items = res if isinstance(res, list) else res.get("data", res)
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            items = [res]
        ids = []
        for it in items:
            uid = _smart_get(it, ["UserID", "samagraID", "MemberID", "FamilyMemberID"])
            if uid:
                ids.append(str(uid))
        return list(dict.fromkeys(ids)), None

    @classmethod
    def get_full_intel(cls, uid):
        cls._ensure_key()
        res = cls._post_decrypt(cls.DETAILS_URL, {"samagraID": str(uid)})
        if not res or (isinstance(res, dict) and res.get("_error")):
            return {"_error": (res or {}).get("_error", "no response")}
        return {
            "uid": uid,
            "Full Name": _smart_get(res, ["MemberNameE", "Name", "FirstName", "FullName"]) or "Unknown",
            "Hindi Name": _smart_get(res, ["MemberNameH", "NameHi", "NameHindi"]) or "N/A",
            "Relation": _smart_get(res, ["Relation"]) or "N/A",
            "Father Name": _smart_get(res, ["FatherName", "RFatherName"]) or "N/A",
            "Mother Name": _smart_get(res, ["MotherName", "RMotherName"]) or "N/A",
            "DOB": _smart_get(res, ["Dob", "DOB", "DateOfBirth"]) or "N/A",
            "Gender": _smart_get(res, ["Gender", "GenderName"]) or "N/A",
            "Family ID": _smart_get(res, ["FamilyID", "FamilyId", "familyID"]) or "N/A",
            "Mobile": _smart_get(res, ["MobileNo", "Mobile", "ContactNo"]) or "N/A",
            "Aadhaar": _smart_get(res, ["AdhaarID", "AadhaarID"]) or "N/A",
            "Address": _smart_get(res, ["Address", "Address1", "FullAddress"]) or "N/A",
            "District": _smart_get(res, ["District", "DistrictName"]) or "N/A",
            "Category": _smart_get(res, ["CategoryName", "Category"]) or "N/A",
            "photo_b64": _smart_get(res, ["Photo", "MemberPhoto", "ProfilePhoto"]),
            "raw": res,
        }


samagra_lookup = _SamagraLookup


# ────────────────────────────── VAHAN / SMC ──────────────────────────────
class _VahanLookup:
    URL = "https://www.smcinsurance.com/central/centralcall/CallReqWithHeader"
    HEADERS = {
        "User-Agent": UA,
        "Content-Type": "application/json",
        "Origin": "https://www.smcinsurance.com",
        "Referer": "https://www.smcinsurance.com/",
    }

    @classmethod
    def get_vehicle(cls, vehicle_no: str) -> dict:
        vehicle_no = alnum(vehicle_no)
        if not vehicle_no or len(vehicle_no) < 6:
            return {"success": False, "error": "Invalid vehicle number"}
        payload = {
            "URL": "GetVaahanDetailsByVehicleNo",
            "Props": [vehicle_no],
            "Token": "",
        }
        try:
            r = requests.post(cls.URL, json=payload, headers=cls.HEADERS, timeout=30)
        except requests.exceptions.RequestException as e:
            return {"success": False, "error": f"Network error: {e}"}

        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}: {r.text[:200]}"}
        try:
            body = r.json()
        except ValueError:
            return {"success": False, "error": f"Non-JSON: {r.text[:200]}"}

        return {"success": True, "vehicle": vehicle_no, "response": body}


vahan_lookup = _VahanLookup


# ────────────────────────────── FEATURES ──────────────────────────────
FEATURES = {
    "num": {"label": "📱 Number Info", "ask": "📱 <b>Number Info</b>\n\n10-digit mobile number bhejo\n<i>e.g. 9876543210</i>", "clean": lambda q: digits(q, 10), "url": lambda q: f"{INFOAPI_BASE}/search?q={q}"},
    "aadhar": {"label": "🆔 Aadhaar Info", "ask": "🆔 <b>Aadhaar Info</b>\n\n12-digit Aadhaar number bhejo", "clean": lambda q: digits(q, 12), "url": lambda q: f"{INFOAPI_BASE}/aadhar?q={q}"},
    "tg": {"label": "✈️ TG ID → Number", "ask": "✈️ <b>Telegram → Number</b>\n\nTelegram user ID ya @username bhejo", "clean": lambda q: q.strip().lstrip("@"), "url": lambda q: f"https://rootx-osint.in/?type=tg_num&key=FREE_API&query={q}"},
    "kalyug": {"label": "🔎 Number (Kalyug)", "ask": "🔎 <b>Number Info — Kalyug</b>\n\n10-digit mobile number bhejo", "clean": lambda q: digits(q, 10), "url": lambda q: f"https://botxhere-osint.onrender.com/search?mobile={q}&api_key=toxic"},
    "tele2phone": {"label": "🔗 Tele → Phone", "ask": "🔗 <b>Telegram ID → Phone</b>\n\nNumeric Telegram user ID bhejo", "clean": lambda q: digits(q, 12), "url": lambda q: f"https://tele-to-phone.felixrdx.xyz/api/developer/Cyb3rB4nn3r/fast?key=6051223b2f1c424bbf9257b371506d52&userid={q}"},
    "bomber": {"label": "💥 SMS Bomber", "ask": "💥 <b>SMS Bomber</b>\n\n10-digit number bhejo — bombing turant start\n<i>⚠️ 30 sec me dobara na maaro</i>", "clean": lambda q: digits(q, 10), "url": lambda q: f"https://call-bommber-api.onrender.com/bomber?number={q}"},
    "aadhar_pan": {"label": "💳 Aadhaar → PAN", "ask": "💳 <b>Aadhaar → PAN</b>\n\n12-digit Aadhaar number bhejo", "clean": lambda q: digits(q, 12), "url": lambda q: f"https://aadhar-to-pan-number.vercel.app/pan-info?aadhar_no={q}"},
    "pan_info": {"label": "🪪 PAN Info", "ask": "🪪 <b>PAN Info</b>\n\n10-character PAN number bhejo\n<i>e.g. ABCDE1234F</i>", "clean": alnum, "url": lambda q: f"{PANAPI_BASE}/?pan={q}"},
    "rc": {"label": "🚗 RC / Vehicle Info", "ask": "🚗 <b>RC / Vehicle Info</b>\n\nVehicle number bhejo\n<i>e.g. JH10CX0992</i>", "clean": alnum, "url": lambda q: f"https://botxhere-vehicle.vercel.app/fetch?vehicle={q}"},
    "challan": {"label": "🎫 Vehicle Challan", "ask": "🎫 <b>Vehicle Challan Info</b>\n\nVehicle number bhejo\n<i>e.g. JH10CX0992</i>", "clean": alnum, "url": lambda q: f"{API_BASE}/vehicle-challan?key={API_KEY}&number={q}"},
    "gas": {"label": "🛢️ Indian Gas Info", "ask": "🛢️ <b>Indian Gas Info</b>\n\n10-digit registered mobile number bhejo", "clean": lambda q: digits(q, 10), "url": lambda q: f"{API_BASE}/indian-gas?key={API_KEY}&num={q}"},
    "imei": {"label": "📟 IMEI Info", "ask": "📟 <b>IMEI Info</b>\n\n15-digit IMEI number bhejo", "clean": lambda q: digits(q, 15), "url": lambda q: f"https://imei2number.onrender.com/api/track?imei={q}&apikey=toxic"},
    "leakosint": {"label": "🕵️ LeakOSINT", "ask": "🕵️ <b>LeakOSINT</b>\n\nNumber / Email / Aadhaar / Naam bhejo\n<i>Number ho to 91 auto lag jayega</i>", "clean": leak_query, "url": lambda q: f"{API_BASE}/leak?key={API_KEY}&q={q}"},
    "family": {"label": "👨‍👩‍👧‍👦 Aadhaar → Family", "ask": "👨‍👩‍👧‍👦 <b>Aadhaar → Family Info</b>\n\n12-digit Aadhaar number bhejo", "clean": lambda q: digits(q, 12), "url": lambda q: f"{API_BASE}/family-info?key={API_KEY}&aadhaar={q}"},
    "rc_pdf": {"label": "📄 RC → PDF", "ask": "📄 <b>RC → PDF Generate</b>\n\nVehicle number bhejo, PDF file milegi", "clean": alnum, "url": lambda q: f"http://rc-to-pdf-generate-api.vercel.app/rc?vehicle={q}"},
    "mobile_rc": {"label": "📞 Number → Vehicle", "ask": "📞 <b>Number → Vehicle (RC)</b>\n\n10-digit mobile number bhejo", "clean": lambda q: digits(q, 10), "url": lambda q: f"https://rootx-osint.in/?type=mohile_rc&key=FREE_APIX&query={q}"},
    "voter": {"label": "🗳️ Voter Info", "ask": "🗳️ <b>Voter Info</b>\n\nEPIC / Voter ID number bhejo\n<i>e.g. ABC1234567</i>", "clean": alnum, "url": lambda q: f"https://rootx-osint.in/?type=voter_info&key=FREE_API&query={q}"},
    "ration": {"label": "🍚 Ration Card", "ask": "🍚 <b>Ration Card Number</b>\n\n12-digit Aadhaar number bhejo", "clean": lambda q: digits(q, 12), "url": lambda q: ""},
    "samagra": {"label": "🏛️ Samagra (MP)", "ask": "🏛️ <b>Samagra MP Intel</b>\n\n10-digit mobile number bhejo\n<i>MP Samagra subscriber lookup</i>", "clean": lambda q: digits(q, 10), "url": lambda q: ""},
    "vahan": {"label": "🚘 SMC Vahan", "ask": "🚘 <b>SMC Vahan Lookup</b>\n\nVehicle number bhejo\n<i>e.g. UP70AJ2399</i>", "clean": alnum, "url": lambda q: ""},
}

# ────────────────────────────── PRETTY PRINTER ──────────────────────────────
ICON_MAP = {
    "name": "👤", "father": "👨", "mother": "👩", "husband": "🤵", "wife": "👰",
    "address": "🏠", "addr": "🏠", "village": "🏘️", "district": "🏙️", "tehsil": "🏙️",
    "state": "🗺️", "pincode": "📮", "pin": "📮", "city": "🌆", "area": "📍",
    "aadhar": "🆔", "aadhaar": "🆔", "uid": "🆔", "pan": "💳", "panno": "💳",
    "dob": "🎂", "yob": "🎂", "age": "🎂", "birth": "🎂", "gender": "⚧", "sex": "⚧",
    "mobile": "📱", "phone": "📱", "number": "📱", "num": "📱", "contact": "📱",
    "alt": "☎️", "alternate": "☎️", "whatsapp": "💬", "email": "📧", "mail": "📧",
    "circle": "🌐", "operator": "📡", "sim": "📶", "network": "📡", "port": "🔌",
    "vehicle": "🚗", "rc": "🚗", "reg": "🔢", "chassis": "🔧", "engine": "⚙️",
    "maker": "🏭", "model": "🚙", "fuel": "⛽", "color": "🎨", "class": "🏷️",
    "insurance": "🛡️", "puc": "🌫️", "fitness": "✅", "tax": "💰", "valid": "📅",
    "voter": "🗳️", "epic": "🗳️", "part": "📊", "booth": "🏛️", "serial": "🔢",
    "family": "👨‍👩‍👧‍👦", "member": "🧑", "relation": "🔗", "rel": "🔗",
    "status": "🔵", "message": "💬", "msg": "💬", "result": "📌", "data": "📦",
    "count": "🔢", "total": "🔢", "found": "✅", "records": "📚",
    "leak": "🕵️", "breach": "🚨", "source": "📚", "db": "🗄️",
    "id": "🆔", "user": "👤", "username": "🔖", "first": "👤", "last": "👤",
    "error": "❌", "success": "✅", "key": "🔑", "type": "🏷️", "title": "📰",
    "date": "📅", "time": "🕒", "photo": "🖼️", "image": "🖼️", "link": "🔗",
    "gas": "🛢️", "lpg": "🛢️", "cylinder": "🛢️", "subsidy": "💰",
    "imei": "📟", "device": "📱", "brand": "🏷️",
    "challan": "🎫", "fine": "💸", "amount": "💰", "offence": "⚖️",
    "ration": "🍚", "card": "🍚", "txn": "🔖",
    "samagra": "🏛️", "category": "🏷️",
    "vahan": "🚘", "response": "📦",
}


def _icon(key: str) -> str:
    k = key.lower()
    for pat, em in ICON_MAP.items():
        if pat in k:
            return em
    return "▫️"


def _title(key: str) -> str:
    return str(key).replace("_", " ").replace("-", " ").strip().title()


def prune(obj):
    junk = (None, "", [], {}, "null", "None", "-", "N/A", "n/a")
    if isinstance(obj, dict):
        return {k: prune(v) for k, v in obj.items() if prune(v) not in junk}
    if isinstance(obj, list):
        return [prune(v) for v in obj if prune(v) not in junk]
    return obj


def render(obj, depth: int = 0) -> str:
    pad = "  " * depth
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            em, t = _icon(str(k)), html.escape(_title(str(k)))
            if isinstance(v, (dict, list)):
                out.append(f"{pad}{em} <b>{t}</b>")
                out.append(render(v, depth + 1))
            else:
                out.append(f"{pad}{em} <b>{t}:</b> {html.escape(str(v))}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj, 1):
            if isinstance(v, (dict, list)):
                out.append(f"{pad}{i}. ▸")
                out.append(render(v, depth + 1))
            else:
                out.append(f"{pad}• {html.escape(str(v))}")
    else:
        out.append(f"{pad}{html.escape(str(obj))}")
    return "\n".join(x for x in out if x and x.strip())


def chunk(text: str, size: int = MAX_MSG):
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > size:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts or ["—"]


# ────────────────────────────── HTTP LAYER ──────────────────────────────
async def fetch(session: aiohttp.ClientSession, url: str, retries: int = 2):
    last = None
    for attempt in range(retries + 1):
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=60),
                headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"},
            ) as r:
                raw = await r.read()
                ct = (r.headers.get("Content-Type") or "").lower()
                if raw[:4] == b"%PDF" or "application/pdf" in ct:
                    return {"__pdf__": raw}
                txt = raw.decode("utf-8", "replace").strip()
                if not txt:
                    return {"message": f"Empty response (HTTP {r.status})"}
                try:
                    return json.loads(txt)
                except json.JSONDecodeError:
                    plain = re.sub(r"<[^>]+>", " ", txt)
                    plain = re.sub(r"\s+", " ", plain).strip()
                    return {"response": (plain or txt)[:1800]}
        except Exception as e:
            last = e
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    return {"error": f"Request failed — {last}"}


# ────────────────────────────── KEYBOARDS ──────────────────────────────
def main_menu() -> InlineKeyboardMarkup:
    rows, row = [], []
    for key, f in FEATURES.items():
        row.append(InlineKeyboardButton(f["label"], callback_data=key))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton("💳 Credits", callback_data="my_credits"),
        InlineKeyboardButton("🎁 Daily", callback_data="daily_credits"),
    ])
    rows.append([
        InlineKeyboardButton("📜 History", callback_data="my_history"),
        InlineKeyboardButton("📊 Stats", callback_data="stats"),
    ])
    rows.append([
        InlineKeyboardButton("👨‍💻 Developer", callback_data="dev"),
    ])
    return InlineKeyboardMarkup(rows)


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 All Users", callback_data="admin_users"),
         InlineKeyboardButton("📊 Stats", callback_data="admin_stats")],
        [InlineKeyboardButton("💳 Add Credits", callback_data="admin_add_credits"),
         InlineKeyboardButton("💸 Remove Credits", callback_data="admin_remove_credits")],
        [InlineKeyboardButton("📋 User History", callback_data="admin_user_history"),
         InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast")],
        [InlineKeyboardButton("🌟 Special Users", callback_data="admin_special"),
         InlineKeyboardButton("🚫 Block User", callback_data="admin_block")],
        [InlineKeyboardButton("✅ Unblock User", callback_data="admin_unblock"),
         InlineKeyboardButton("📋 Blocked List", callback_data="admin_blocked_list")],
        [InlineKeyboardButton("🏠 Menu", callback_data="menu")],
    ])


def result_kb(key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🔁 Dobara", callback_data=key),
        InlineKeyboardButton("🏠 Menu", callback_data="menu"),
    ]])


# ────────────────────────────── MESSAGES ──────────────────────────────
WELCOME = (
    "<b>"
    "╔══════════════════════════════╗\n"
    "║  🕵️ TRIDevCYBER WARRIOR BOT 🕵️  ║\n"
    "╚══════════════════════════════╝"
    "</b>\n\n"
    "👋 <b>Welcome to TridevCyber Warrior Bot!</b>\n\n"
    "🔥 <b>Features Available:</b>\n"
    "├ 📱 Number Info\n"
    "├ 🆔 Aadhaar Info\n"
    "├ ✈️ TG ID → Number\n"
    "├ 🔎 Kalyug Number\n"
    "├ 🔗 Tele → Phone\n"
    "├ 💥 SMS Bomber\n"
    "├ 💳 Aadhaar → PAN\n"
    "├ 🪪 PAN Info\n"
    "├ 🚗 RC / Vehicle\n"
    "├ 🎫 Vehicle Challan\n"
    "├ 🛢️ Indian Gas Info\n"
    "├ 📟 IMEI Info\n"
    "├ 🕵️ LeakOSINT\n"
    "├ 👨‍👩‍👧‍👦 Aadhaar → Family\n"
    "├ 📄 RC → PDF\n"
    "├ 📞 Number → Vehicle\n"
    "├ 🗳️ Voter Info\n"
    "├ 🍚 Ration Card\n"
    "├ 🏛️ Samagra (MP)\n"
    "├ 🚘 SMC Vahan\n\n"
    "💳 Har search <b>1 credit</b> ka. Fail pe refund.\n"
    "🎁 Daily <b>10 free credits</b>.\n\n"
    "👇 <b>Neeche se koi tool select karo</b>\n\n"
    f"⚡ Dev: <b>{DEV_NAME}</b>"
)

DEV_TEXT = (
    "╭━━━「 👨‍💻 <b>DEVELOPER</b> 」━━━╮\n\n"
    f"🏷️ <b>Name:</b> {DEV_NAME}\n"
    f"🔗 <b>Telegram:</b> {DEV_HANDLE}\n"
    "🐍 <b>Stack:</b> Python + PTB + aiohttp + MongoDB\n"
    f"🛠️ <b>Total Tools:</b> {len(FEATURES)}\n\n"
    "Koi bug mile ya naya API add karwana ho,\n"
    "to DM kar dena. 🚀\n\n"
    "╰━━━━━━━━━━━━━━━━━━╯"
)


async def stats_text() -> str:
    users = await all_users()
    return (
        "╭━━━「 📊 <b>BOT STATS</b> 」━━━╮\n\n"
        f"👥 <b>Users:</b> <code>{len(users)}</code>\n"
        f"🛠️ <b>Tools:</b> <code>{len(FEATURES)}</code>\n"
        f"👑 <b>Admins:</b> <code>{len(ADMIN_IDS)}</code>\n"
        f"⏱️ <b>Uptime:</b> <code>{uptime()}</code>\n"
        f"🕒 <b>Now:</b> <code>{_now_iso()}</code>\n\n"
        f"⚡ <b>{DEV_NAME}</b>\n"
        "╰━━━━━━━━━━━━━━━━━━╯"
    )


async def userlist_text() -> str:
    users = await all_users()
    if not users:
        return "👥 <b>User List</b>\n\n❌ Abhi koi user nahi hai."
    lines = [f"👥 <b>Total Users: {len(users)}</b>\n"]
    for u in users:
        special = " 🌟" if u.get("is_special") else ""
        lines.append(
            f"🆔 <code>{u['user_id']}</code>{special}\n"
            f"📛 {html.escape(u.get('name') or '—')}\n"
            f"🔖 {html.escape(u.get('username') or '—')}\n"
            f"💳 Credits: <code>{u.get('credits', 0)}</code>\n"
            f"🕒 Joined: <code>{u.get('joined') or '—'}</code>\n"
            f"👀 Last seen: <code>{u.get('last_seen') or '—'}</code>"
        )
        lines.append("─────────────")
    return "\n".join(lines)


async def buy_credits_text(uid: int) -> str:
    credits = await get_credits(uid)
    return (
        "💳 <b>Credit Packs & Pricing</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "💎 <b>1 – 100 Credits</b> → ₹2 / credit\n"
        "✔️ 50 Credits = ₹100\n\n"
        "💎 <b>101 – 499 Credits</b> → ₹1.5 / credit\n"
        "✔️ 200 Credits = ₹300\n\n"
        "💎 <b>500+ Credits</b> → ₹1 / credit\n"
        "✔️ 500 Credits = ₹500\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📥 <b>Payment:</b> DM → {PAYMENT_HANDLE}\n"
        "⚠️ Payment ke baad screenshot admin ko bhejo.\n\n"
        f"💳 <b>Your Credits:</b> <code>{credits}</code>"
    )


def buy_credits_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💎 100 Credits - ₹200", callback_data="buy_100")],
        [InlineKeyboardButton("💎 200 Credits - ₹300", callback_data="buy_200")],
        [InlineKeyboardButton("💎 500 Credits - ₹500", callback_data="buy_500")],
        [InlineKeyboardButton("🏠 Menu", callback_data="menu")],
    ])


async def history_text(uid: int) -> str:
    rows = await get_history(uid, 50)
    if not rows:
        return "📜 <b>History</b>\n\n❌ Koi search history nahi hai."
    lines = [f"📜 <b>Last {len(rows)} searches</b>\n"]
    for r in rows:
        lines.append(f"[{r.get('ts', '—')}] ({r.get('tool', '—')}) <code>{html.escape(str(r.get('query', '')))}</code>")
    return "\n".join(lines)


ADMIN_HELP = (
    "╭━━━「 👑 <b>ADMIN PANEL</b> 」━━━╮\n\n"
    "⚙️ <code>/admin</code> — inline admin menu\n"
    "📢 <code>/broadcast &lt;msg&gt;</code> — sabko bhejo\n"
    "🖼️ <code>/broadcast</code> + reply media — media broadcast\n"
    "🌟 <code>/special_add uid name</code> — special user add\n"
    "➖ <code>/special_remove uid</code> — special user remove\n"
    "📊 <code>/stats</code> — stats\n"
    "👥 <code>/users</code> — total users\n"
    "📋 <code>/userlist</code> — full list\n"
    "🆔 <code>/id</code> — apni ID\n\n"
    f"⚡ {DEV_NAME}\n"
    "╰━━━━━━━━━━━━━━━━━━╯"
)


# ────────────────────────────── HANDLERS ──────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if u:
        await init_user(u.id, u.full_name or "", f"@{u.username}" if u.username else "")
        if not is_admin(u.id) and not await is_special(u.id):
            if await check_channel_membership(ctx, u.id):
                await check_and_give_daily(u.id)

    ctx.user_data.pop("pending", None)
    await update.message.reply_photo(
        photo=BANNER_URL,
        caption=WELCOME,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu(),
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, ctx)


async def cmd_id(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    await update.message.reply_text(
        f"👤 <b>Your Info</b>\n\n"
        f"🆔 ID: <code>{u.id}</code>\n"
        f"🔖 Username: @{u.username if u.username else '—'}\n"
        f"📛 Name: {html.escape(u.full_name)}",
        parse_mode=ParseMode.HTML,
    )


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(await stats_text(), parse_mode=ParseMode.HTML)


async def cmd_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    users = await all_users()
    await update.message.reply_text(
        f"👥 <b>Total Users:</b> <code>{len(users)}</code>",
        parse_mode=ParseMode.HTML,
    )


async def cmd_userlist(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    text = await userlist_text()
    for part in chunk(text):
        await update.message.reply_text(
            part, parse_mode=ParseMode.HTML,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        ADMIN_HELP, parse_mode=ParseMode.HTML, reply_markup=admin_menu()
    )


# ────────────────────────────── BROADCAST ──────────────────────────────
async def _do_broadcast(ctx: ContextTypes.DEFAULT_TYPE, update_msg, kind: str, text_content: str = ""):
    users = await all_users()
    user_ids = [u["user_id"] for u in users]
    if not user_ids:
        await update_msg.reply_text("❌ Koi user registered nahi hai.")
        return

    status = await update_msg.reply_text(
        f"📢 Broadcasting to <b>{len(user_ids)}</b> users...", parse_mode=ParseMode.HTML
    )
    ok = fail = 0
    for uid in user_ids:
        try:
            if kind == "text":
                await ctx.bot.send_message(uid, text_content, parse_mode=ParseMode.HTML)
            elif kind == "photo":
                await ctx.bot.send_photo(uid, update_msg.photo[-1].file_id,
                                         caption=update_msg.caption or "")
            elif kind == "video":
                await ctx.bot.send_video(uid, update_msg.video.file_id,
                                         caption=update_msg.caption or "")
            elif kind == "document":
                await ctx.bot.send_document(uid, update_msg.document.file_id,
                                            caption=update_msg.caption or "")
            ok += 1
        except Forbidden:
            fail += 1
        except (BadRequest, TelegramError):
            fail += 1
        await asyncio.sleep(0.05)

    await status.edit_text(
        f"✅ <b>Broadcast Complete</b>\n\n📤 Sent: <code>{ok}</code>\n❌ Failed: <code>{fail}</code>",
        parse_mode=ParseMode.HTML,
    )


async def cmd_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if update.message.reply_to_message:
        src = update.message.reply_to_message
        if src.text:
            await _do_broadcast(ctx, update.message, "text", src.text); return
        if src.photo:
            await _do_broadcast(ctx, update.message, "photo"); return
        if src.video:
            await _do_broadcast(ctx, update.message, "video"); return
        if src.document:
            await _do_broadcast(ctx, update.message, "document"); return
        await update.message.reply_text("❌ Reply ke saath media/text bhejo.")
        return
    text = " ".join(ctx.args) if ctx.args else ""
    if not text:
        await update.message.reply_text(ADMIN_HELP, parse_mode=ParseMode.HTML)
        return
    await _do_broadcast(ctx, update.message, "text", text)


# ────────────────────────────── CALLBACK EDIT HELPER ──────────────────────────────
async def _edit_callback(q, text: str, kb=None, parse_mode=ParseMode.HTML):
    """Photo message mein caption edit karo, text message mein text — jo bhi ho."""
    try:
        if q.message and q.message.text is not None:
            await q.edit_message_text(
                text, parse_mode=parse_mode, reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        elif q.message and q.message.caption is not None:
            await q.edit_message_caption(
                caption=text, parse_mode=parse_mode, reply_markup=kb
            )
        else:
            await q.message.reply_text(
                text, parse_mode=parse_mode, reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
    except BadRequest as e:
        if "not modified" in str(e).lower():
            return
        try:
            await q.message.reply_text(
                text, parse_mode=parse_mode, reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except Exception:
            pass
    except Exception as e:
        log.warning("edit callback failed: %s", e)


# ────────────────────────────── CALLBACKS ──────────────────────────────
async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    uid = q.from_user.id

    # Daily credits — pehle answer karo taaki spinner na atke
    if data == "daily_credits":
        await init_user(uid)
        if await is_special(uid):
            await q.answer("🌟 Special user — unlimited credits.", show_alert=True)
            return
        gave = await check_and_give_daily(uid)
        if gave:
            new_bal = await get_credits(uid)
            await q.answer(f"✅ +{DAILY_CREDITS} credits! Balance: {new_bal}", show_alert=True)
        else:
            await q.answer("❌ Aaj ka daily credit already mila hai.", show_alert=True)
        return

    if data == "check_join":
        if await check_channel_membership(ctx, uid):
            await q.answer("✅ Verified!")
            try:
                await q.message.delete()
            except Exception:
                pass
            await init_user(uid, q.from_user.full_name or "",
                            f"@{q.from_user.username}" if q.from_user.username else "")
            await check_and_give_daily(uid)
            await q.message.reply_photo(
                photo=BANNER_URL, caption=WELCOME,
                parse_mode=ParseMode.HTML, reply_markup=main_menu(),
            )
        else:
            await q.answer("❌ Channel join nahi kiya abhi tak.", show_alert=True)
        return

    await q.answer()

    if data == "menu":
        ctx.user_data.pop("pending", None)
        await _edit_callback(q, WELCOME, kb=main_menu())
        return

    if data == "dev":
        await _edit_callback(
            q, DEV_TEXT,
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="menu")]]),
        )
        return

    if data == "stats":
        await _edit_callback(
            q, await stats_text(),
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="menu")]]),
        )
        return

    if data == "my_credits":
        await init_user(uid)
        txt = f"💳 <b>Your Credits:</b> <code>{await get_credits(uid)}</code>"
        if await is_special(uid):
            txt += "\n\n🌟 <i>Special user — unlimited searches.</i>"
        await _edit_callback(
            q, txt,
            kb=InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Buy Credits", callback_data="buy_credits")],
                [InlineKeyboardButton("🏠 Menu", callback_data="menu")],
            ]),
        )
        return

    if data == "my_history":
        await _edit_callback(
            q, await history_text(uid),
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="menu")]]),
        )
        return

    if data == "buy_credits":
        await _edit_callback(q, await buy_credits_text(uid), kb=buy_credits_kb())
        return

    if data.startswith("buy_"):
        packs = {"buy_100": "100 Credits for ₹200",
                 "buy_200": "200 Credits for ₹300",
                 "buy_500": "500 Credits for ₹500"}
        amount = packs.get(data, "Custom")
        await _edit_callback(
            q,
            f"💳 <b>Payment</b>\n\nYou selected: {amount}\n\n"
            f"📥 DM → {PAYMENT_HANDLE}\n"
            f"🆔 Your ID: <code>{uid}</code>\n\n"
            "Payment ke baad screenshot admin ko bhejo.",
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu", callback_data="menu")]]),
        )
        return

    if data.startswith("admin_"):
        if not is_admin(uid):
            await q.answer("⛔ Admin only", show_alert=True)
            return
        await handle_admin_callback(q, ctx, data)
        return

    feat = FEATURES.get(data)
    if not feat:
        return

    ctx.user_data["pending"] = data
    ask_caption = f"{feat['ask']}\n\n<i>⬅️ Wapas jaane ke liye /start</i>"
    cancel_kb = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="menu")]])
    await _edit_callback(q, ask_caption, kb=cancel_kb)


async def handle_admin_callback(q, ctx: ContextTypes.DEFAULT_TYPE, data: str):
    if data == "admin_stats":
        await _edit_callback(q, await stats_text(), kb=admin_menu())
        return

    if data == "admin_users":
        parts = chunk(await userlist_text())
        await _edit_callback(q, parts[0], kb=admin_menu() if len(parts) == 1 else None)
        for part in parts[1:]:
            await q.message.reply_text(
                part, parse_mode=ParseMode.HTML,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        return

    if data == "admin_blocked_list":
        rows = await get_blocked_users()
        if not rows:
            await _edit_callback(q, "✅ No blocked users.", kb=admin_menu())
            return
        lines = ["📋 <b>Blocked Users</b>\n"]
        for r in rows:
            lines.append(
                f"🆔 <code>{r.get('user_id')}</code>\n"
                f"👤 By: <code>{r.get('blocked_by')}</code>\n"
                f"📝 {html.escape(r.get('reason') or '—')}\n"
                f"📅 {r.get('blocked_at')}\n────────"
            )
        for part in chunk("\n".join(lines)):
            await q.message.reply_text(
                part, parse_mode=ParseMode.HTML,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        return

    if data == "admin_add_credits":
        ctx.user_data["admin_action"] = "add_credits"
        await _edit_callback(q, "💳 Send: <code>user_id credits</code>")
        return

    if data == "admin_remove_credits":
        ctx.user_data["admin_action"] = "remove_credits"
        await _edit_callback(q, "💸 Send: <code>user_id credits</code>")
        return

    if data == "admin_user_history":
        ctx.user_data["admin_action"] = "user_history"
        await _edit_callback(q, "📋 Send user ID:")
        return

    if data == "admin_broadcast":
        ctx.user_data["admin_action"] = "broadcast"
        await _edit_callback(q, "📢 Send broadcast message:")
        return

    if data == "admin_special":
        await _edit_callback(
            q,
            "🌟 <b>Special Users</b>\n\n"
            "➕ <code>/special_add user_id name</code>\n"
            "➖ <code>/special_remove user_id</code>",
            kb=admin_menu(),
        )
        return

    if data == "admin_block":
        ctx.user_data["admin_action"] = "block"
        await _edit_callback(q, "🚫 Send: <code>user_id reason</code>")
        return

    if data == "admin_unblock":
        ctx.user_data["admin_action"] = "unblock"
        await _edit_callback(q, "✅ Send user ID:")
        return


# ────────────────────────────── ADMIN COMMANDS ──────────────────────────────
async def cmd_special_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(ctx.args) < 2:
        await update.message.reply_text("Usage: /special_add <user_id> <name>")
        return
    try:
        uid = int(ctx.args[0])
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID")
        return
    name = " ".join(ctx.args[1:])
    await init_user(uid, name, "")
    await set_special(uid, True)
    await set_credits(uid, SPECIAL_CREDITS)
    await update.message.reply_text(f"🌟 {uid} ({name}) added as special user.")


async def cmd_special_remove(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not ctx.args:
        await update.message.reply_text("Usage: /special_remove <user_id>")
        return
    try:
        uid = int(ctx.args[0])
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID")
        return
    await set_special(uid, False)
    await set_credits(uid, DEFAULT_CREDITS)
    await update.message.reply_text(f"✅ {uid} removed from special users.")


# ────────────────────────────── QUERY ──────────────────────────────
def _run_samagra_sync(query: str) -> dict:
    uids, err = samagra_lookup.get_user_ids(query)
    if not uids:
        return {"success": False, "error": err or "No Samagra records found"}
    records = []
    for uid in uids[:5]:
        intel = samagra_lookup.get_full_intel(uid)
        if isinstance(intel, dict):
            intel.pop("raw", None)
            photo_b64 = intel.pop("photo_b64", None)
            if photo_b64:
                intel["photo_present"] = True
            records.append(intel)
    return {"success": True, "uids": uids, "count": len(records), "records": records}


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u:
        return
    await init_user(u.id, u.full_name or "", f"@{u.username}" if u.username else "")

    admin_action = ctx.user_data.pop("admin_action", None)
    if admin_action and is_admin(u.id):
        await handle_admin_text(update, ctx, admin_action)
        return

    key = ctx.user_data.get("pending")
    if not key:
        await update.message.reply_text(
            "🤔 Pehle <b>/start</b> se menu kholo aur tool select karo.",
            parse_mode=ParseMode.HTML,
        )
        return

    feat = FEATURES[key]
    query = feat["clean"](update.message.text.strip())
    if not query:
        await update.message.reply_text(
            "❌ Input valid nahi hai. Dobara bhejo.", parse_mode=ParseMode.HTML
        )
        return

    if not await ensure_and_charge(ctx, u.id, update.effective_chat.id):
        return

    ctx.user_data.pop("pending", None)
    await add_history(u.id, query, key)

    status = await update.message.reply_text(
        f"⏳ <b>{feat['label']}</b> chal raha hai...\n"
        f"🎯 Query: <code>{html.escape(query)}</code>\n"
        "<i>Free APIs hain, kabhi kabhi 10-30 sec lag jate hain.</i>",
        parse_mode=ParseMode.HTML,
    )
    await update.effective_chat.send_action(ChatAction.TYPING)

    try:
        if key == "ration":
            result = await asyncio.to_thread(ration_lookup.get_ration_card, query)
        elif key == "samagra":
            result = await asyncio.to_thread(_run_samagra_sync, query)
        elif key == "vahan":
            result = await asyncio.to_thread(vahan_lookup.get_vehicle, query)
        else:
            url = feat["url"](query)
            async with aiohttp.ClientSession() as session:
                result = await fetch(session, url)
    except Exception as e:
        log.exception("query error")
        await refund_credit(u.id)
        await status.edit_text(f"❌ Error: <code>{html.escape(str(e)[:200])}</code>",
                               parse_mode=ParseMode.HTML)
        return

    if isinstance(result, dict) and "__pdf__" in result:
        await status.edit_text(
            f"📄 <b>{feat['label']}</b>\n🎯 <code>{html.escape(query)}</code>\n"
            "✅ PDF ready — bhej raha hoon...",
            parse_mode=ParseMode.HTML,
        )
        await update.message.reply_document(
            InputFile(result["__pdf__"], filename=f"RC_{query}.pdf"),
            caption=f"📄 <b>RC PDF</b> — <code>{html.escape(query)}</code>\n⚡ {DEV_NAME}",
            parse_mode=ParseMode.HTML,
            reply_markup=result_kb(key),
        )
        return

    if not result or (isinstance(result, dict) and result.get("error") and len(result) == 1):
        await refund_credit(u.id)

    body = render(prune(result)) or "—"
    head = (
        f"╭━━━「 🏆 <b>RESULT</b> 」━━━╮\n"
        f"{feat['label']}\n"
        f"🎯 <code>{html.escape(query)}</code>\n"
        f"╰━━━━━━━━━━━━━━━━━━╯\n\n"
    )
    foot = f"\n\n╭━━━━━━━━━━━━━━━━━━╮\n⚡ <b>{DEV_NAME}</b>\n🔗 {DEV_HANDLE}"

    chunks = chunk(head + body + foot)
    await status.delete()
    for i, part in enumerate(chunks):
        await update.message.reply_text(
            part, parse_mode=ParseMode.HTML,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
            reply_markup=result_kb(key) if i == len(chunks) - 1 else None,
        )


async def handle_admin_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE, action: str):
    text = (update.message.text or "").strip()
    uid = update.effective_user.id

    if action in ("add_credits", "remove_credits"):
        parts = text.split()
        if len(parts) != 2 or not all(p.lstrip("-").isdigit() for p in parts):
            await update.message.reply_text("❌ Format: user_id credits")
            return
        target, amount = int(parts[0]), int(parts[1])
        if action == "remove_credits":
            amount = -amount
        await init_user(target)
        new_bal = await change_credits(target, amount)
        await update.message.reply_text(f"✅ User {target} → {new_bal} credits.")
        try:
            await ctx.bot.send_message(
                target,
                f"💳 Your credits updated: <code>{new_bal}</code>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass
        return

    if action == "user_history":
        if not text.isdigit():
            await update.message.reply_text("❌ Invalid user ID")
            return
        target = int(text)
        rows = await get_history(target, 100)
        if not rows:
            await update.message.reply_text("❌ No history.")
            return
        lines = [f"📋 <b>History for {target}</b>\n"]
        for r in rows:
            lines.append(f"[{r.get('ts', '—')}] ({r.get('tool', '—')}) <code>{html.escape(str(r.get('query', '')))}</code>")
        for part in chunk("\n".join(lines)):
            await update.message.reply_text(part, parse_mode=ParseMode.HTML)
        return

    if action == "broadcast":
        await _do_broadcast(ctx, update.message, "text", text)
        return

    if action == "block":
        parts = text.split(maxsplit=1)
        if not parts or not parts[0].isdigit():
            await update.message.reply_text("❌ Format: user_id [reason]")
            return
        target = int(parts[0])
        reason = parts[1] if len(parts) > 1 else ""
        await block_user(target, uid, reason)
        await update.message.reply_text(f"🚫 {target} blocked.")
        return

    if action == "unblock":
        if not text.isdigit():
            await update.message.reply_text("❌ Invalid user ID")
            return
        target = int(text)
        await unblock_user(target)
        await update.message.reply_text(f"✅ {target} unblocked.")
        return


# ────────────────────────────── ERROR ──────────────────────────────
async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    log.exception("Handler error", exc_info=ctx.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                f"❌ <b>Error:</b> <code>{html.escape(str(ctx.error))[:200]}</code>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass


# ────────────────────────────── VERCEL GLOBAL APP ──────────────────────────────
application = None


async def _setup_app():
    """Build PTB Application + register handlers + indexes."""
    global application
    if application is not None:
        return application

    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("help", cmd_help))
    application.add_handler(CommandHandler("id", cmd_id))
    application.add_handler(CommandHandler("stats", cmd_stats))
    application.add_handler(CommandHandler("users", cmd_users))
    application.add_handler(CommandHandler("userlist", cmd_userlist))
    application.add_handler(CommandHandler("admin", cmd_admin))
    application.add_handler(CommandHandler("broadcast", cmd_broadcast))
    application.add_handler(CommandHandler("bc", cmd_broadcast))
    application.add_handler(CommandHandler("special_add", cmd_special_add))
    application.add_handler(CommandHandler("special_remove", cmd_special_remove))
    application.add_handler(CallbackQueryHandler(on_button))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    application.add_error_handler(on_error)

    if not application.running:
        await application.initialize()
        await application.start()

    await init_indexes()
    await application.bot.set_my_commands([
        BotCommand("start", "🏠 Main menu"),
        BotCommand("help", "❓ Help"),
        BotCommand("stats", "📊 Bot stats"),
        BotCommand("id", "🆔 My ID"),
        BotCommand("admin", "👑 Admin panel"),
    ])
    log.info("✅ App initialized | Admins: %s | DB: %s", ADMIN_IDS, MONGO_DB)
    return application


async def set_webhook(url: str) -> dict:
    """Set Telegram webhook to given URL."""
    app = await _setup_app()
    try:
        await app.bot.set_webhook(url, allowed_updates=Update.ALL_TYPES,
                                  drop_pending_updates=True)
        return {"ok": True, "url": url}
    except Exception as e:
        return {"ok": False, "error": str(e)}
