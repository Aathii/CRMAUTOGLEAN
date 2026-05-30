import json
import os
import re
from datetime import date, datetime, timedelta
from html import escape

import requests
import streamlit as st
from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini")
GLEANTAP_API_BASE = os.getenv("GLEANTAP_API_BASE", "https://api.gleantap.com/v2/ExternalApi")
GLEANTAP_WEB_BASE = os.getenv("GLEANTAP_WEB_BASE", "https://app2new.gleantap.com")
GLEANTAP_MESSAGING_BASE = os.getenv("GLEANTAP_MESSAGING_BASE", "https://api2.gleantap.com")

FOLLOW_UP_TASK_TYPE_ID = os.getenv("GLEANTAP_FOLLOW_UP_TASK_TYPE_ID", "6748ea840851b662474751e1")


st.set_page_config(
    page_title="Fitness Connection AI Follow-Up Assistant",
    page_icon="FC",
    layout="centered",
)


def apply_styles():
    st.markdown(
        """
        <style>
        :root {
            --fc-red: #f05a55;
            --fc-red-soft: rgba(240, 90, 85, 0.12);
            --fc-ink: #242837;
            --fc-muted: #777d8c;
            --fc-line: #e7e9ef;
            --fc-surface: #ffffff;
            --fc-bg: #f8f9fc;
        }
        .stApp {
            background:
                radial-gradient(circle at 20% 0%, rgba(240, 90, 85, 0.10), transparent 26%),
                linear-gradient(180deg, #ffffff 0%, var(--fc-bg) 100%);
            color: var(--fc-ink);
        }
        header[data-testid="stHeader"] { background: transparent; }
        .block-container {
            max-width: 980px;
            padding-top: 48px;
            padding-bottom: 96px;
        }
        h1, h2, h3 { color: var(--fc-ink); letter-spacing: 0; }
        p, label, span, div { letter-spacing: 0; }
        .fc-hero {
            padding: 18px 0 28px;
            border-bottom: 1px solid var(--fc-line);
            margin-bottom: 28px;
        }
        .fc-kicker {
            color: var(--fc-red);
            font-weight: 800;
            text-transform: uppercase;
            font-size: 13px;
            letter-spacing: 0.04em;
            margin-bottom: 10px;
        }
        .fc-subtitle {
            color: var(--fc-muted);
            font-size: 17px;
            line-height: 1.55;
            max-width: 760px;
        }
        .fc-card {
            border: 1px solid var(--fc-line);
            border-radius: 8px;
            background: rgba(255, 255, 255, 0.88);
            padding: 18px;
            box-shadow: 0 18px 60px rgba(31, 41, 55, 0.08);
            margin: 14px 0;
        }
        .fc-status {
            border-radius: 8px;
            padding: 14px 16px;
            margin: 10px 0;
            border: 1px solid var(--fc-line);
            background: #fff;
        }
        .fc-status.success {
            border-color: rgba(30, 148, 86, 0.28);
            background: rgba(30, 148, 86, 0.08);
            color: #167145;
        }
        .fc-status.error {
            border-color: rgba(210, 50, 50, 0.22);
            background: rgba(240, 90, 85, 0.10);
            color: #b12d2d;
        }
        .fc-status.info {
            border-color: rgba(50, 92, 180, 0.20);
            background: rgba(80, 120, 220, 0.08);
            color: #31529a;
        }
        .fc-task-meta {
            color: var(--fc-muted);
            font-size: 13px;
            margin-top: 6px;
        }
        .stButton > button,
        .stFormSubmitButton > button {
            border-radius: 8px;
            border: 1px solid var(--fc-line);
            min-height: 44px;
            font-weight: 800;
        }
        .stButton > button[kind="primary"],
        .stFormSubmitButton > button[kind="primary"] {
            background: var(--fc-red);
            color: #fff;
            border-color: var(--fc-red);
        }
        textarea, input, select {
            border-radius: 8px !important;
        }
        div[data-testid="stTabs"] [data-baseweb="tab-list"] {
            gap: 8px;
            border-bottom: 1px solid var(--fc-line);
        }
        div[data-testid="stTabs"] button {
            border-radius: 8px 8px 0 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def clean_optional(value):
    value = str(value or "").strip()
    return value if value else ""


def normalize_phone(value):
    return re.sub(r"\D+", "", str(value or ""))


def normalize_sms_phone(value):
    digits = normalize_phone(value)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def normalize_name(value):
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def clean_object_id(value):
    extracted = extract_object_id(value)
    if extracted:
        return extracted
    value = clean_optional(value)
    if not value:
        return ""
    if re.fullmatch(r"[a-fA-F0-9]{24}", value):
        return value
    return ""


def extract_object_id(value):
    if isinstance(value, dict):
        if "$oid" in value:
            return str(value["$oid"])
        if "_id" in value:
            return extract_object_id(value["_id"])
        if "id" in value:
            return extract_object_id(value["id"])
    if isinstance(value, str):
        match = re.search(r"[a-fA-F0-9]{24}", value)
        return match.group(0) if match else ""
    return ""


def member_email(member):
    if not isinstance(member, dict):
        return ""
    data = member.get("data") if isinstance(member.get("data"), dict) else {}
    return clean_optional(
        member.get("email")
        or member.get("contact_email")
        or member.get("member_email")
        or data.get("email")
        or data.get("contact_email")
    )


def member_phone(member):
    if not isinstance(member, dict):
        return ""
    data = member.get("data") if isinstance(member.get("data"), dict) else {}
    return normalize_sms_phone(
        member.get("phone")
        or member.get("member_phone")
        or data.get("phone")
        or data.get("mobile")
    )


def member_name(member):
    if not isinstance(member, dict):
        return ""
    data = member.get("data") if isinstance(member.get("data"), dict) else {}
    personal = member.get("personalinfo") if isinstance(member.get("personalinfo"), dict) else {}
    return clean_optional(
        member.get("name")
        or member.get("full_name")
        or member.get("contact_person")
        or data.get("full_name")
        or data.get("name")
        or personal.get("Name")
        or " ".join(part for part in [data.get("first_name"), data.get("last_name")] if part)
    )


def credentials():
    return {
        "api_key": os.getenv("GLEANTAP_API_KEY", "").strip(),
        "secret_key": os.getenv("GLEANTAP_SECRET_KEY", "").strip(),
        "app_id": os.getenv("GLEANTAP_APP_ID", "").strip(),
        "from_number": os.getenv("GLEANTAP_FROM_NUMBER", "").strip(),
        "message_from_phone": os.getenv("GLEANTAP_MESSAGE_FROM_PHONE", "").strip(),
        "message_from_email": os.getenv("GLEANTAP_MESSAGE_FROM_EMAIL", "richmondhill@m.fitnessconnection.ca").strip(),
        "messaging_token": os.getenv("GLEANTAP_MESSAGING_TOKEN", "").strip(),
        "messaging_token_header": os.getenv("GLEANTAP_MESSAGING_TOKEN_HEADER", "token").strip(),
        "account_id": os.getenv("GLEANTAP_ACCOUNT_ID", os.getenv("GLEANTAP_API_KEY", "")).strip(),
        "follow_up_task_type_id": os.getenv("GLEANTAP_FOLLOW_UP_TASK_TYPE_ID", FOLLOW_UP_TASK_TYPE_ID).strip(),
        "assigned_to_id": os.getenv("GLEANTAP_ASSIGNED_TO_ID", "").strip(),
        "web_cookie": os.getenv("GLEANTAP_WEB_COOKIE", "").strip(),
    }


def gleantap_configured():
    c = credentials()
    return bool(c["api_key"] and c["secret_key"] and c["app_id"])


def next_task_date(lead_type):
    today = date.today()
    if lead_type in {"Fresh lead", "Missed appointment", "Due today"}:
        return today + timedelta(days=1)
    if lead_type in {"Old lead", "Member follow up"}:
        return today + timedelta(days=30)
    return today + timedelta(days=3)


def lead_context(lead_type):
    contexts = {
        "Fresh lead": (
            "The lead recently expressed interest in joining Fitness Connection. Approved current new-member offer: "
            "discounted membership and no initiation fee for a limited time. Make the message feel like a helpful "
            "personal check-in, not a hard pitch. Invite them to come in so Aathii can walk them through the club, "
            "understand their goals, and help them find the best membership option while the limited-time offer is available."
        ),
        "Old lead": (
            "This is an older member or older lead follow-up. Keep it natural, friendly, and service-focused. Check in "
            "on how things are going, mention Aathii can help review their account/options or progress, and ask a simple "
            "next-step question. This lead type should create the next task 30 days out."
        ),
        "Member follow up": (
            "This is a current member follow-up. Ask how their membership and progress are going. Offer a complimentary "
            "body scan to show body fat and muscle breakdown. Approved referral offers: if they refer someone, they can "
            "receive pro shop credit for items like shakes or protein bars. If they refer a family member, the family "
            "member can receive a strong membership discount. Ask naturally if they have anyone in mind and whether "
            "today or tomorrow is better to set up the body scan."
        ),
        "Missed appointment": (
            "The lead missed an appointment. Keep it warm and low-pressure. Let them know Aathii can still help them "
            "review options and find the best fit. Ask naturally whether today or tomorrow is better to reconnect or reschedule."
        ),
        "Due today": (
            "This is a scheduled follow-up task due today. Keep it natural and useful. If the lead seems new, mention the "
            "limited-time discounted membership and no initiation fee. If they seem older/member-related, invite them for "
            "a complimentary body scan and progress check."
        ),
    }
    return contexts.get(lead_type, contexts["Fresh lead"])


def fallback_follow_up(name, lead_type):
    first_name = (clean_optional(name).split() or ["there"])[0]
    signoff = "Aathii Fitness Connection"
    if lead_type == "Old lead":
        sms = (
            f"Hi {first_name}, this is Aathii from Fitness Connection. I wanted to check in and see how everything is going. "
            "If you ever want to review your membership options or get back into a routine, I'd be happy to help. Would "
            f"today or tomorrow be better for a quick check-in? {signoff}"
        )
        subject = "Quick check-in from Fitness Connection"
        body = (
            f"Hi {first_name},\n\nThis is Aathii from Fitness Connection. I wanted to check in and see how everything is going. "
            "If you ever want to review your membership options, get back into a routine, or talk through what would fit your "
            "goals best, I'd be happy to help.\n\nWould today or tomorrow be better for a quick check-in?\n\n"
            f"{signoff}"
        )
        note = "Old lead/member check-in: follow up naturally and offer help reviewing options or progress."
        step = "Follow up again in 30 days if no response."
    elif lead_type == "Member follow up":
        sms = (
            f"Hi {first_name}, this is Aathii from Fitness Connection. I wanted to see how your progress is going and offer "
            "a complimentary body scan so you can check your body fat and muscle breakdown. Also, if you have anyone in mind "
            "for a referral, we have pro shop credit options and family-member discounts. Would today or tomorrow work better "
            f"to set up the scan? {signoff}"
        )
        subject = "Progress check and body scan"
        body = (
            f"Hi {first_name},\n\nThis is Aathii from Fitness Connection. I wanted to see how your membership and progress are "
            "going. I'd love to offer you a complimentary body scan so you can check your body fat and muscle breakdown.\n\n"
            "We also have referral options available, including pro shop credit for referrals and strong discounts for family "
            "members. Do you have anyone in mind, and would today or tomorrow work better to set up the body scan?\n\n"
            f"{signoff}"
        )
        note = "Member follow-up: ask about progress, offer complimentary body scan, mention referral pro shop credit and family discount."
        step = "Schedule body scan or referral conversation; follow up again in 30 days."
    elif lead_type == "Missed appointment":
        sms = (
            f"Hi {first_name}, this is Aathii from Fitness Connection. No worries about missing the appointment. I can still "
            "help you review the options and find the best fit for your goals. Would today or tomorrow be better to reconnect? "
            f"{signoff}"
        )
        subject = "Let's reschedule your visit"
        body = (
            f"Hi {first_name},\n\nThis is Aathii from Fitness Connection. No worries about missing the appointment. I can still "
            "help you review the membership options and find the best fit for your goals.\n\nWould today or tomorrow be better "
            f"to reconnect?\n\n{signoff}"
        )
        note = "Missed appointment follow-up: ask to reconnect/reschedule today or tomorrow."
        step = "Reschedule appointment today or tomorrow."
    else:
        sms = (
            f"Hi {first_name}, this is Aathii, a membership advisor at Fitness Connection. I saw you were interested in the club "
            "and wanted to help you look over the limited-time discounted membership with no initiation fee. I can walk you through "
            f"the options and what fits your goals. Would today or tomorrow be better to come in? {signoff}"
        )
        subject = "Fitness Connection membership options"
        body = (
            f"Hi {first_name},\n\nThis is Aathii, a membership advisor at Fitness Connection. I saw you were interested in the club "
            "and wanted to help you review our limited-time discounted membership with no initiation fee.\n\nI can walk you through "
            f"the options, learn more about your goals, and help you choose the best fit. Would today or tomorrow be better to come in?\n\n{signoff}"
        )
        note = "Fresh lead follow-up: mention limited-time discounted membership and no initiation fee; invite lead to visit."
        step = "Ask whether today or tomorrow works to visit and review options."

    return {
        "sms": sms[:800],
        "email_subject": subject,
        "email_body": body,
        "crm_task_note": note,
        "recommended_next_step": step,
    }


def generate_follow_up(name, lead_type, use_ai=False):
    if not use_ai or not os.getenv("OPENAI_API_KEY"):
        return fallback_follow_up(name, lead_type)

    prompt = {
        "lead_name": name,
        "lead_type": lead_type,
        "context": lead_context(lead_type),
        "rules": [
            "Only mention offers explicitly listed in context.",
            "Never invent promotions, free sessions, free training, free months, cash incentives, or guarantees.",
            "SMS can be up to 800 characters, but keep it natural and not robotic.",
            "Introduce Aathii naturally as a Fitness Connection membership advisor.",
            "Ask one yes/yes next-step question with two options, usually today or tomorrow.",
            "Sign off SMS and email body with: Aathii Fitness Connection.",
            "Return only valid JSON with keys: sms, email_subject, email_body, crm_task_note, recommended_next_step.",
        ],
    }
    try:
        client = OpenAI()
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=json.dumps(prompt),
        )
        parsed = json.loads(response.output_text)
        fallback = fallback_follow_up(name, lead_type)
        return {key: clean_optional(parsed.get(key)) or fallback[key] for key in fallback}
    except Exception as error:
        st.warning(f"AI generation fell back to safe templates: {error}")
        return fallback_follow_up(name, lead_type)


def api_request(path, payload):
    c = credentials()
    response = requests.post(
        GLEANTAP_API_BASE + path,
        headers={
            "X-API-KEY": c["api_key"],
            "X-SECRET-KEY": c["secret_key"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json=payload,
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Gleantap returned {response.status_code}: {response.text[:700]}")
    try:
        payload = response.json()
    except ValueError as error:
        raise RuntimeError(f"Gleantap did not return JSON: {response.text[:700]}") from error
    if payload.get("status") in {False, "failed"}:
        raise RuntimeError(json.dumps(payload))
    return payload


def web_request(path, data=None, files=None):
    c = credentials()
    if not c["web_cookie"]:
        raise RuntimeError("Add GLEANTAP_WEB_COOKIE to .env before using Gleantap web task endpoints.")
    url = path if str(path).startswith("http") else GLEANTAP_WEB_BASE + path
    response = requests.post(
        url,
        data=data or {},
        files=files,
        headers={
            "Cookie": c["web_cookie"],
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{GLEANTAP_WEB_BASE}/crm/tasks/index/{c['app_id']}",
            "Origin": GLEANTAP_WEB_BASE,
        },
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Gleantap task endpoint returned {response.status_code}: {response.text[:700]}")
    text = response.text.strip()
    if not text.startswith("{"):
        raise RuntimeError("Gleantap task endpoint did not return JSON. It may require your logged-in web session cookie.")
    payload = response.json()
    if payload.get("status") in {False, "failed"}:
        raise RuntimeError(json.dumps(payload))
    return payload


def messaging_request(path, data):
    c = credentials()
    if not c["web_cookie"]:
        raise RuntimeError("Add GLEANTAP_WEB_COOKIE to .env before sending through Gleantap Messaging.")
    url = path if str(path).startswith("http") else GLEANTAP_MESSAGING_BASE + path
    headers = {
        "Cookie": c["web_cookie"],
        "Accept": "*/*",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": f"{GLEANTAP_WEB_BASE}/",
        "Origin": GLEANTAP_WEB_BASE,
    }
    if c["messaging_token"]:
        token_header = c["messaging_token_header"] or "token"
        headers[token_header] = c["messaging_token"]
        headers.setdefault("token", c["messaging_token"])
        headers.setdefault("Authorization", c["messaging_token"] if c["messaging_token"].lower().startswith("bearer ") else f"Bearer {c['messaging_token']}")
        headers.setdefault("X-Access-Token", c["messaging_token"])
    multipart_fields = {
        key: (None, "" if value is None else str(value))
        for key, value in (data or {}).items()
    }
    response = requests.post(url, files=multipart_fields, headers=headers, timeout=30)
    if response.status_code >= 400:
        text = response.text[:700]
        if "Missing Token" in text and not c["messaging_token"]:
            raise RuntimeError(
                "Missing Gleantap messaging token. In DevTools, open the SMS/email request Headers, copy the token/auth header value into .env as GLEANTAP_MESSAGING_TOKEN, then restart Streamlit."
            )
        raise RuntimeError(f"Gleantap messaging endpoint returned {response.status_code}: {text}")
    text = response.text.strip()
    if not text.startswith("{"):
        raise RuntimeError(f"Gleantap messaging endpoint did not return JSON: {text[:700]}")
    payload = response.json()
    if payload.get("status") in {False, "failed"}:
        raise RuntimeError(json.dumps(payload))
    return payload


def find_customer(email="", phone=""):
    c = credentials()
    matches = []
    for field, value in [("email", clean_optional(email)), ("phone", normalize_sms_phone(phone))]:
        if not value:
            continue
        payload = {
            "app_id": c["app_id"],
            "limit": 20,
            "offset": 0,
            "fulldata": True,
            field: value,
        }
        try:
            response = api_request("/getCustomers", payload)
            matches.extend(response.get("members") or response.get("events") or [])
        except Exception:
            pass

    deduped = {}
    for member in matches:
        member_id = extract_object_id(member) or clean_optional(member.get("id") if isinstance(member, dict) else "")
        if member_id:
            deduped[member_id] = member

    email_lower = clean_optional(email).lower()
    phone_digits = normalize_sms_phone(phone)
    exact = []
    for member_id, member in deduped.items():
        if email_lower and member_email(member).lower() == email_lower:
            exact.append((member_id, member))
        elif phone_digits and member_phone(member).endswith(phone_digits[-10:]):
            exact.append((member_id, member))
    return exact[0] if exact else ("", None)


def get_web_contact(contact_id):
    contact_id = clean_object_id(contact_id)
    if not contact_id:
        return None
    c = credentials()
    field_names = ("lead_id", "user_id", "contact_id", "id", "_id")
    paths = ("/crm/common/getLeadDetails", "/crm/common/getLeadDetails/")
    last_error = None
    for path in paths:
        for field_name in field_names:
            try:
                response = web_request(
                    path,
                    {"app_id": c["app_id"], field_name: contact_id},
                )
            except Exception as error:
                last_error = error
                continue
            lead_details = response.get("leadDetails") or {}
            if isinstance(lead_details, dict):
                for value in lead_details.values():
                    if isinstance(value, dict):
                        return value
            if isinstance(lead_details, list):
                for value in lead_details:
                    if isinstance(value, dict):
                        return value
    if last_error:
        raise last_error
    return None


def task_contact_id(task):
    for field in (
        "contact",
        "contact_id",
        "lead_id",
        "leadId",
        "user_id",
        "userId",
        "contact_person",
        "contact_person_id",
        "customer_id",
        "member_id",
    ):
        contact_id = clean_object_id(task.get(field))
        if contact_id:
            return contact_id
    return ""


def enrich_task_contact(task):
    task = dict(task)
    contact_id = task_contact_id(task)
    raw_name = clean_optional(task.get("contact_name") or task.get("contact_person") or task.get("name"))
    raw_email = clean_optional(task.get("email") or task.get("contact_email"))
    raw_phone = normalize_sms_phone(task.get("phone") or task.get("mobile"))
    if contact_id:
        task["contact_id"] = contact_id
        try:
            lead = get_web_contact(contact_id)
        except Exception as error:
            task["contact_error"] = str(error)
            lead = None
        if lead:
            task["contact_name"] = member_name(lead) or raw_name
            task["email"] = member_email(lead) or raw_email
            task["phone"] = member_phone(lead) or raw_phone
    task["task_id"] = extract_object_id(task.get("_id")) or clean_optional(task.get("id") or task.get("task_id"))
    task["contact_name"] = clean_optional(task.get("contact_name") or raw_name)
    task["email"] = clean_optional(task.get("email") or raw_email)
    task["phone"] = normalize_sms_phone(task.get("phone") or raw_phone)
    return task


def fill_selected_task_fields(task):
    version = st.session_state.get("selected_task_version", 0)
    fields = {
        "lead_name_value": task.get("contact_name", ""),
        "lead_phone_value": task.get("phone", ""),
        "lead_email_value": task.get("email", ""),
        "contact_id_value": task.get("contact_id", ""),
        "task_id_value": task.get("task_id", ""),
    }
    for base_key, value in fields.items():
        value = clean_optional(value)
        if not value:
            continue
        st.session_state[base_key] = value
        versioned_key = f"{base_key}_{version}"
        if not clean_optional(st.session_state.get(versioned_key)):
            st.session_state[versioned_key] = value


def hydrate_selected_task_if_needed():
    selected = st.session_state.get("selected_task")
    if not isinstance(selected, dict):
        return
    missing_contact_detail = not selected.get("phone") or not selected.get("email")
    if not missing_contact_detail:
        fill_selected_task_fields(selected)
        return
    enriched = enrich_task_contact(selected)
    st.session_state["selected_task"] = enriched
    fill_selected_task_fields(enriched)


def normalize_task_row(task):
    task = dict(task)
    task["task_id"] = extract_object_id(task.get("_id")) or clean_optional(task.get("id") or task.get("task_id"))
    task["contact_id"] = task_contact_id(task)
    task["contact_name"] = clean_optional(task.get("contact_name") or task.get("contact_person") or task.get("name"))
    task["email"] = clean_optional(task.get("email") or task.get("contact_email"))
    task["phone"] = normalize_sms_phone(task.get("phone") or task.get("mobile"))
    return task


def fetch_tasks(status=None, due_today=False):
    c = credentials()
    data = {
        "app_id": c["app_id"],
        "page": 1,
        "search_task": "",
        "sort_by": "new_tasks",
        "filters[0][date_type]": "due_on",
        "filters[0][status]": status or "Me",
        "filters[0][responsible]": "Me",
        "filters[0][date_filter]": "",
        "filters[0][from_date]": "",
        "filters[0][to_date]": "",
        "tab_view": "all",
    }
    if status == "Overdue":
        data["filters[0][status]"] = "Overdue"
    if due_today:
        today = date.today().strftime("%Y-%m-%d")
        data["filters[0][from_date]"] = today
        data["filters[0][to_date]"] = today
        data["filters[0][status]"] = "Me"
    response = web_request("/crm/tasks/ajaxFetchTasks/", data)
    tasks = response.get("taskDetails") or response.get("tasks") or []
    if isinstance(tasks, dict):
        tasks = list(tasks.values())
    return [normalize_task_row(task) for task in tasks if isinstance(task, dict)], response


def send_sms(phone, message, contact_id=""):
    c = credentials()
    phone = normalize_sms_phone(phone)
    contact_id = clean_object_id(contact_id)
    if not phone:
        raise ValueError("Phone number is required to send SMS.")
    if c["web_cookie"] and c["message_from_phone"] and contact_id:
        return messaging_request(
            "/Messaging/sendMessagetoUser/",
            {
                "app_id": c["app_id"],
                "account_id": c["account_id"],
                "user_id": contact_id,
                "schedualDateTime": "",
                "media_url": "undefined",
                "messageText": message,
                "messagefromphone": c["message_from_phone"],
                "messagefromemail": c["message_from_email"],
                "sender_user_id": c["assigned_to_id"],
                "conversation": "true",
                "phone": "+1" + phone,
            },
        )
    return api_request(
        "/sendSmsNotification/",
        {
            "app_id": c["app_id"],
            "to_number": phone,
            "message": message,
            "_id": contact_id,
            "from_number": c["from_number"],
        },
    )


def send_email(email, subject, body, contact_id=""):
    c = credentials()
    if not clean_optional(email):
        raise ValueError("Email address is required to send email.")
    contact_id = clean_object_id(contact_id)
    if c["web_cookie"] and contact_id:
        paragraphs = [
            escape(part.strip()).replace("\n", "<br>")
            for part in str(body or "").split("\n\n")
            if part.strip()
        ]
        message_html = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs) or f"<p>{escape(str(body or ''))}</p>"
        return messaging_request(
            "/Messaging/sendEmailtoUser/",
            {
                "app_id": c["app_id"],
                "account_id": c["account_id"],
                "user_id": contact_id,
                "schedualDateTime": "",
                "media_url": "undefined",
                "messageText": message_html,
                "messagefromphone": c["message_from_phone"],
                "messagefromemail": c["message_from_email"],
                "sender_user_id": c["assigned_to_id"],
                "conversation": "true",
                "subject": subject,
            },
        )
    endpoint = os.getenv("GLEANTAP_EMAIL_ENDPOINT", "").strip() or "/sendEmailNotification/"
    return api_request(
        endpoint,
        {
            "app_id": c["app_id"],
            "to_email": email,
            "subject": subject,
            "message": body,
            "_id": clean_object_id(contact_id),
        },
    )


def add_note(contact_id, note):
    c = credentials()
    contact_id = clean_object_id(contact_id)
    if not contact_id:
        raise ValueError("Gleantap contact _id is required to add notes.")
    return web_request(
        "/crm/common/addNotesToLead",
        {
            "app_id": c["app_id"],
            "lead_id": contact_id,
            "note": note,
        },
    )


def complete_task(task_id):
    c = credentials()
    task_id = clean_object_id(task_id)
    if not task_id:
        raise ValueError("Current Gleantap task ID is required.")
    return web_request(
        "/crm/tasks/updateTaskStatus/",
        {
            "app_id": c["app_id"],
            "task_id": task_id,
            "status": "Completed",
        },
    )


def create_task(name, email, contact_id, follow_up, next_date):
    c = credentials()
    contact_id = clean_object_id(contact_id)
    if not contact_id:
        raise ValueError("Gleantap contact/person ID is required to create a real task.")
    data = {
        "task_id": "",
        "title": "Follow Up - follow up",
        "task_repeat_type": "Once",
        "due_on": next_date.strftime("%Y-%m-%d"),
        "due_on_time": "",
        "old_responsible": "",
        "assigned_to": c["assigned_to_id"],
        "contact_person_name": f"{name}({email})" if email else name,
        "contact_person": contact_id,
        "task_type": c["follow_up_task_type_id"] or FOLLOW_UP_TASK_TYPE_ID,
        "description": follow_up.get("crm_task_note", ""),
        "existing_image_remove": "0",
        "edit_repeat_task": "",
        "app_id": c["app_id"],
        "is_recurring": "0",
    }
    return web_request("/crm/tasks/createTask/", data, files={"attachment_file": ("", b"")})


def build_note(follow_up):
    return (
        "<p><strong>Generated SMS:</strong><br>"
        + escape(follow_up.get("sms", "")).replace("\n", "<br>")
        + "</p><p><strong>Generated Email:</strong><br><strong>"
        + escape(follow_up.get("email_subject", ""))
        + "</strong><br>"
        + escape(follow_up.get("email_body", "")).replace("\n", "<br>")
        + "</p><p><strong>CRM Note:</strong> "
        + escape(follow_up.get("crm_task_note", ""))
        + "</p>"
    )


def push_to_gleantap(name, lead_type, phone, email, contact_id, task_id, follow_up, options):
    results = []
    contact_id = clean_object_id(contact_id)
    if not contact_id:
        matched_id, matched_customer = find_customer(email, phone)
        if matched_id:
            contact_id = matched_id
            if not phone:
                phone = member_phone(matched_customer)
            if not email:
                email = member_email(matched_customer)
            if not name:
                name = member_name(matched_customer)
            results.append(("Found contact in Gleantap", "success"))
        else:
            results.append(("Gleantap automation stopped: No confirmed target contact ID was found.", "error"))
            return results

    next_date = next_task_date(lead_type)
    if options.get("send_sms"):
        try:
            send_sms(phone, follow_up["sms"], contact_id)
            results.append(("SMS sent", "success"))
        except Exception as error:
            results.append((f"SMS failed: {error}", "error"))
    if options.get("send_email"):
        try:
            send_email(email, follow_up["email_subject"], follow_up["email_body"], contact_id)
            results.append(("Email sent", "success"))
        except Exception as error:
            results.append((f"Email failed: {error}", "error"))
    if options.get("add_note"):
        try:
            add_note(contact_id, build_note(follow_up))
            results.append(("Contact note added", "success"))
        except Exception as error:
            results.append((f"Contact note failed: {error}", "error"))
    if options.get("complete_task"):
        try:
            complete_task(task_id)
            results.append(("Current task completed", "success"))
        except Exception as error:
            results.append((f"Current task completion failed: {error}", "error"))
    if options.get("create_next_task"):
        try:
            create_task(name, email, contact_id, follow_up, next_date)
            results.append(("Next follow-up task created", "success"))
        except Exception as error:
            results.append((f"Next follow-up task failed: {error}", "error"))
    return results


def set_selected_task(task, queue_name):
    task = enrich_task_contact(task)
    version = st.session_state.get("selected_task_version", 0) + 1
    st.session_state["selected_task_version"] = version
    st.session_state["selected_task"] = task
    st.session_state["selected_queue"] = queue_name
    st.session_state[f"lead_name_value_{version}"] = ""
    st.session_state[f"lead_phone_value_{version}"] = ""
    st.session_state[f"lead_email_value_{version}"] = ""
    st.session_state[f"contact_id_value_{version}"] = ""
    st.session_state[f"task_id_value_{version}"] = ""
    fill_selected_task_fields(task)
    st.session_state["active_tab"] = "Manual Follow-Up"


def queue_selected_task(task, queue_name):
    st.session_state["pending_task_selection"] = {
        "task": task,
        "queue_name": queue_name,
    }


def apply_pending_task_selection():
    pending = st.session_state.pop("pending_task_selection", None)
    if not pending:
        return
    set_selected_task(pending["task"], pending["queue_name"])


def render_task_queue(title, caption, scan_label, queue_key, fetcher):
    st.subheader(title)
    st.caption(caption)
    if not credentials()["web_cookie"]:
        with st.expander("One-time setup for task scanning"):
            st.write("Add your logged-in Gleantap browser cookie to `.env` as `GLEANTAP_WEB_COOKIE`.")
            st.code("GLEANTAP_WEB_COOKIE=ci_session=...; other_cookie=...", language="env")
            st.write("Do not paste this cookie into chat. Treat it like a password.")

    if st.button(scan_label, key=f"scan_{queue_key}", type="primary"):
        with st.spinner("Scanning Gleantap tasks..."):
            try:
                tasks, raw = fetcher()
                st.session_state[f"{queue_key}_tasks"] = tasks
                st.session_state[f"{queue_key}_raw"] = raw
            except Exception as error:
                st.error(f"Could not scan tasks: {error}")
                st.stop()

    tasks = st.session_state.get(f"{queue_key}_tasks", [])
    raw = st.session_state.get(f"{queue_key}_raw", {})
    if not tasks:
        st.info(f"No tasks loaded yet. Click {scan_label}.")
        return
    st.write(f"Found {len(tasks)} of {raw.get('taskCount', len(tasks))} task(s).")
    show_debug = st.checkbox("Show raw task debug fields", key=f"debug_{queue_key}")
    for task in tasks:
        task_id = task.get("task_id", "")
        name = task.get("contact_name", "") or "Unknown contact"
        due = task.get("due_on_format") or task.get("due_on") or ""
        with st.container(border=True):
            st.write(f"**{task.get('title', 'Follow Up')} - {name} - {due}**")
            st.markdown(
                f"<div class='fc-task-meta'>{task_id} | phone: {task.get('phone') or 'missing'} | "
                f"email: {task.get('email') or 'missing'}</div>",
                unsafe_allow_html=True,
            )
            if st.button("Use This Task", key=f"use_{queue_key}_{task_id}"):
                queue_selected_task(task, queue_key)
                st.rerun()
            if show_debug:
                with st.expander("Raw task fields"):
                    st.json(task)


def render_status_rows(rows):
    for message, kind in rows:
        st.markdown(
            f"<div class='fc-status {kind}'>{escape(str(message))}</div>",
            unsafe_allow_html=True,
        )


def render_manual_follow_up():
    hydrate_selected_task_if_needed()
    version = st.session_state.get("selected_task_version", 0)
    selected = st.session_state.get("selected_task")
    field_defaults = {
        "name": st.session_state.get("lead_name_value", ""),
        "phone": st.session_state.get("lead_phone_value", ""),
        "email": st.session_state.get("lead_email_value", ""),
        "contact_id": st.session_state.get("contact_id_value", ""),
        "task_id": st.session_state.get("task_id_value", ""),
    }
    if isinstance(selected, dict):
        field_defaults["name"] = selected.get("contact_name") or field_defaults["name"]
        field_defaults["phone"] = selected.get("phone") or field_defaults["phone"]
        field_defaults["email"] = selected.get("email") or field_defaults["email"]
        field_defaults["contact_id"] = selected.get("contact_id") or field_defaults["contact_id"]
        field_defaults["task_id"] = selected.get("task_id") or field_defaults["task_id"]
    form_seed = re.sub(
        r"[^a-zA-Z0-9_]+",
        "_",
        "_".join(
            [
                str(version),
                field_defaults["phone"],
                field_defaults["email"],
                field_defaults["contact_id"],
                field_defaults["task_id"],
            ]
        ),
    )[:140]

    if selected:
        with st.container(border=True):
            st.write("**Selected task loaded**")
            st.write(f"Name: {selected.get('contact_name') or 'missing'}")
            st.write(f"Phone: {selected.get('phone') or 'missing'}")
            st.write(f"Email: {selected.get('email') or 'missing'}")
            st.write(f"Contact ID: {selected.get('contact_id') or 'missing'}")
            st.write(f"Task ID: {selected.get('task_id') or 'missing'}")
            if st.button("Refresh Contact Details"):
                refreshed = enrich_task_contact(selected)
                st.session_state["selected_task"] = refreshed
                fill_selected_task_fields(refreshed)
                st.rerun()

    lead_name = st.text_input(
        "Lead name",
        value=field_defaults["name"],
        key=f"lead_name_input_{form_seed}",
    )
    lead_type = st.selectbox(
        "Lead type",
        ["Fresh lead", "Old lead", "Member follow up", "Missed appointment", "Due today"],
        key="lead_type_value",
    )
    use_ai_rewrite = st.checkbox(
        "Use AI rewrite (slower)",
        value=False,
        help="Leave this off for instant approved templates. Turn it on only when you want OpenAI to rewrite the message.",
    )
    follow_up_signature = "|".join(
        [
            str(version),
            clean_optional(field_defaults["contact_id"]),
            clean_optional(field_defaults["task_id"]),
            clean_optional(lead_name),
            clean_optional(lead_type),
        ]
    )
    if st.session_state.get("follow_up_signature") != follow_up_signature:
        st.session_state["follow_up"] = generate_follow_up(lead_name, lead_type, use_ai=False)
        st.session_state["follow_up_signature"] = follow_up_signature

    generate_label = "Generate AI Follow-Up" if use_ai_rewrite else "Generate Follow-Up Instantly"
    if st.button(generate_label, type="primary"):
        st.session_state["follow_up"] = generate_follow_up(lead_name, lead_type, use_ai=use_ai_rewrite)
        st.session_state["follow_up_signature"] = follow_up_signature

    follow_up = st.session_state.get("follow_up")
    if not follow_up:
        return
    content_seed = re.sub(r"[^a-zA-Z0-9_]+", "_", follow_up_signature)[:140]
    sms_key = f"sms_text_{content_seed}"
    email_subject_key = f"email_subject_{content_seed}"
    email_body_key = f"email_body_{content_seed}"
    crm_note_key = f"crm_note_{content_seed}"

    st.subheader("SMS")
    st.text_area("Copy SMS", value=follow_up["sms"], height=140, key=sms_key)
    st.subheader("Email")
    st.text_input("Subject", value=follow_up["email_subject"], key=email_subject_key)
    st.text_area("Body", value=follow_up["email_body"], height=220, key=email_body_key)
    st.subheader("CRM Task Note")
    st.text_area("Copy CRM note", value=follow_up["crm_task_note"], height=110, key=crm_note_key)
    st.subheader("Recommended Next Step")
    st.write(follow_up["recommended_next_step"])
    st.subheader("Next Task Date")
    st.write(next_task_date(lead_type).strftime("%Y-%m-%d"))

    st.subheader("Gleantap Automation")
    phone = st.text_area(
        "Lead phone number",
        value=field_defaults["phone"],
        height=68,
        key=f"lead_phone_box_{form_seed}",
    )
    email = st.text_area(
        "Lead email",
        value=field_defaults["email"],
        height=68,
        key=f"lead_email_box_{form_seed}",
    )
    st.caption(
        f"Loaded target: {lead_name or 'missing'} | phone: {normalize_sms_phone(phone) or 'missing'} "
        f"| email: {email or 'missing'}"
    )
    with st.expander("Advanced Gleantap IDs"):
        st.caption("Only use these if Gleantap gives you an internal 24-character ID. Do not enter the lead's name here.")
        contact_id = st.text_input(
            "Gleantap contact _id",
            value=field_defaults["contact_id"],
            key=f"contact_id_input_{form_seed}",
        )
        task_id = st.text_input(
            "Current Gleantap task ID",
            value=field_defaults["task_id"],
            key=f"task_id_input_{form_seed}",
        )

    options = {
        "send_sms": st.checkbox("Send SMS through Gleantap", value=True),
        "send_email": st.checkbox("Send email through Gleantap", value=True),
        "complete_task": st.checkbox("Log current follow-up as completed", value=True),
        "create_next_task": st.checkbox("Log next follow-up task event", value=True),
        "add_note": st.checkbox("Add generated SMS/email to contact notes", value=True),
    }
    confirmed = st.checkbox("I confirm this contact is allowed to receive these messages", value=True)

    st.caption("Pre-send check")
    checks = [
        ("Phone loaded", bool(normalize_sms_phone(phone))),
        ("Email loaded", bool(clean_optional(email))),
        ("Contact ID loaded", bool(clean_object_id(contact_id))),
        ("Current task ID loaded", bool(clean_object_id(task_id))),
    ]
    for label, ok in checks:
        st.markdown(
            f"<div class='fc-status {'success' if ok else 'error'}'>{label}</div>",
            unsafe_allow_html=True,
        )

    if st.button("Send to Gleantap", type="primary"):
        if not gleantap_configured():
            st.error("Gleantap credentials are missing in .env.")
            st.stop()
        if not confirmed:
            st.error("Confirm the contact is allowed to receive these messages first.")
            st.stop()
        with st.spinner("Sending to Gleantap..."):
            rows = push_to_gleantap(
                lead_name,
                lead_type,
                phone,
                email,
                contact_id,
                task_id,
                {
                    "sms": st.session_state[sms_key],
                    "email_subject": st.session_state[email_subject_key],
                    "email_body": st.session_state[email_body_key],
                    "crm_task_note": st.session_state[crm_note_key],
                    "recommended_next_step": follow_up["recommended_next_step"],
                },
                options,
            )
        render_status_rows(rows)


def main():
    apply_pending_task_selection()
    apply_styles()
    st.markdown(
        """
        <div class="fc-hero">
            <div class="fc-kicker">Richmond Hill</div>
            <h1>Fitness Connection AI Follow-Up Assistant</h1>
            <div class="fc-subtitle">
                Generate natural follow-up SMS and emails, scan Gleantap tasks, complete old tasks,
                add notes, and create the next follow-up from one workflow.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_names = ["Manual Follow-Up", "Overdue Tasks", "Due Today"]
    tabs = st.tabs(tab_names)
    with tabs[0]:
        render_manual_follow_up()
    with tabs[1]:
        render_task_queue(
            "Overdue Task Queue",
            "Pulls your overdue Gleantap tasks filtered to responsible: Me.",
            "Scan Overdue Tasks",
            "overdue",
            lambda: fetch_tasks(status="Overdue"),
        )
    with tabs[2]:
        render_task_queue(
            "Due Today Task Queue",
            "Pulls your Gleantap tasks due today filtered to responsible: Me.",
            "Scan Due Today Tasks",
            "due_today",
            lambda: fetch_tasks(due_today=True),
        )


if __name__ == "__main__":
    main()
