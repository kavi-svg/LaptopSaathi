from __future__ import annotations

import os
import re
import sqlite3
import hashlib
import secrets
import smtplib
from email.message import EmailMessage
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd
import streamlit as st

from laptop_saathi.rag import answer as rag_answer, provider_config, ai_is_configured

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except Exception:
    pass

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "laptop_saathi.db"
MIN_BUDGET = 15000

PRODUCTS = [
    {"id": 1, "brand": "Lenovo", "model": "IdeaPad Slim 3", "price": 38990, "cpu": "AMD Ryzen 5 7520U", "ram": 16, "storage": 512, "gpu": "Integrated Radeon", "display": "15.6-inch FHD", "weight": 1.62, "purpose": "Student / Office", "rating": 4.2, "description": "Balanced everyday laptop for classes, documents, browsing and multitasking."},
    {"id": 2, "brand": "ASUS", "model": "Vivobook Go 15", "price": 32990, "cpu": "AMD Ryzen 3 7320U", "ram": 8, "storage": 512, "gpu": "Integrated Radeon", "display": "15.6-inch FHD", "weight": 1.63, "purpose": "Student / Office", "rating": 4.0, "description": "Entry-level everyday machine for study, web apps and office work."},
    {"id": 3, "brand": "Acer", "model": "Aspire Lite", "price": 27990, "cpu": "Intel Core i3-N305", "ram": 8, "storage": 512, "gpu": "Intel UHD", "display": "15.6-inch FHD", "weight": 1.59, "purpose": "Student / Office", "rating": 3.9, "description": "Affordable laptop for notes, browsing, video calls and light productivity."},
    {"id": 4, "brand": "HP", "model": "15s", "price": 42990, "cpu": "Intel Core i5-1235U", "ram": 16, "storage": 512, "gpu": "Intel Iris Xe", "display": "15.6-inch FHD", "weight": 1.69, "purpose": "Developer / Office", "rating": 4.1, "description": "A practical productivity configuration with 16 GB RAM for coding and multitasking."},
    {"id": 5, "brand": "ASUS", "model": "TUF Gaming F15", "price": 69990, "cpu": "Intel Core i5-12500H", "ram": 16, "storage": 512, "gpu": "NVIDIA GeForce RTX 3050", "display": "15.6-inch 144Hz", "weight": 2.20, "purpose": "Gaming / Creator", "rating": 4.3, "description": "Dedicated graphics for gaming, GPU-accelerated creative work and experiments."},
    {"id": 6, "brand": "Lenovo", "model": "LOQ 15", "price": 79990, "cpu": "AMD Ryzen 7 7840HS", "ram": 16, "storage": 512, "gpu": "NVIDIA GeForce RTX 4050", "display": "15.6-inch 144Hz", "weight": 2.40, "purpose": "Gaming / Creator", "rating": 4.5, "description": "Performance-focused option for demanding games and GPU-heavy creator workloads."},
    {"id": 7, "brand": "Apple", "model": "MacBook Air M2", "price": 82990, "cpu": "Apple M2", "ram": 8, "storage": 256, "gpu": "Integrated Apple GPU", "display": "13.6-inch", "weight": 1.24, "purpose": "Student / Creator", "rating": 4.6, "description": "Lightweight laptop with strong battery efficiency for study and creative workflows."},
    {"id": 8, "brand": "Dell", "model": "Inspiron 14", "price": 58990, "cpu": "Intel Core i5-1335U", "ram": 16, "storage": 512, "gpu": "Intel Iris Xe", "display": "14-inch FHD+", "weight": 1.54, "purpose": "Developer / Office", "rating": 4.2, "description": "Portable productivity laptop suited to development and everyday professional work."},
]

KNOWLEDGE = [
    ("RAM", "RAM is short-term working memory. 8 GB is suitable for basic study and browsing; 16 GB is a better starting point for coding, heavier multitasking and many creative tools. Check whether RAM is upgradeable."),
    ("SSD", "An SSD stores files and helps a laptop start and load applications quickly. 512 GB is a comfortable starting point for many students and developers; storage needs depend on datasets, games and media."),
    ("CPU", "For everyday work, a modern Core i3 or Ryzen 3 can be enough. For development and heavier multitasking, consider a recent Core i5 or Ryzen 5 and 16 GB RAM. Compare exact CPU generations and benchmarks rather than relying only on i5/i7 labels."),
    ("GPU", "Integrated graphics are fine for normal study, office work and light creative tasks. A dedicated NVIDIA RTX GPU is useful for many games and GPU workloads, but increases cost, weight and power use."),
    ("Display", "For long study sessions, look for a Full HD or better IPS-quality display, comfortable brightness and good viewing angles. Refresh rate matters more for gaming than for basic office work."),
    ("Battery", "Battery life varies heavily with brightness, workload, battery size and configuration. Treat manufacturer claims as best-case estimates and check independent reviews for real-world results."),
    ("Buying advice", "Check exact model number, warranty, upgradeability, return policy and seller reputation before buying. A model family can contain different screens, processors and memory configurations."),
]

def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE, salt TEXT, password_hash TEXT, created_at TEXT, email TEXT);
        CREATE TABLE IF NOT EXISTS saved (user_id INTEGER, product_id INTEGER, PRIMARY KEY(user_id, product_id));
        CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, user_id INTEGER, product_id INTEGER, rating INTEGER, body TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY, user_id INTEGER, product_id INTEGER, target_price INTEGER, active INTEGER DEFAULT 1, created_at TEXT, email TEXT);
        CREATE TABLE IF NOT EXISTS price_history (id INTEGER PRIMARY KEY, product_id INTEGER, price INTEGER, recorded_at TEXT);
        CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY, user_id INTEGER, message TEXT, seen INTEGER DEFAULT 0, created_at TEXT);
        """)
        user_columns = {row["name"] for row in con.execute("PRAGMA table_info(users)").fetchall()}
        if "email" not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN email TEXT")
        alert_columns = {row["name"] for row in con.execute("PRAGMA table_info(alerts)").fetchall()}
        if "email" not in alert_columns:
            con.execute("ALTER TABLE alerts ADD COLUMN email TEXT")
        for p in PRODUCTS:
            exists = con.execute("SELECT 1 FROM price_history WHERE product_id=? LIMIT 1", (p["id"],)).fetchone()
            if not exists:
                con.execute("INSERT INTO price_history(product_id,price,recorded_at) VALUES(?,?,?)", (p["id"], p["price"], datetime.now(timezone.utc).isoformat()))

def product_frame():
    return pd.DataFrame(PRODUCTS)

def recommend(budget: int, purpose: str, min_ram: int = 8) -> pd.DataFrame:
    df = product_frame()
    df = df[(df.price <= budget) & (df.price >= MIN_BUDGET) & (df.ram >= min_ram)].copy()
    if purpose != "Any":
        terms = purpose.lower().split(" / ")
        df["purpose_match"] = df.purpose.apply(lambda p: any(t in p.lower() for t in terms))
    else:
        df["purpose_match"] = True
    df["score"] = df.apply(lambda r: (35 if r.purpose_match else 0) + min(r.ram, 32) + min(r.rating, 5) * 8 + min(r.storage, 1024) / 128 - (r.price / max(budget, 1)) * 12, axis=1)
    return df.sort_values(["score", "rating"], ascending=False)

def grounded_answer(question: str, chat_history: list[dict[str, str]] | None = None) -> str:
    documents = [f"{topic}: {body}" for topic, body in KNOWLEDGE]
    for p in PRODUCTS:
        documents.append(
            f"{p['brand']} {p['model']} demo price Rs {p['price']}; CPU {p['cpu']}; "
            f"RAM {p['ram']} GB; storage {p['storage']} GB SSD; graphics {p['gpu']}; "
            f"display {p['display']}; weight {p['weight']} kg; intended for {p['purpose']}. "
            f"{p['description']}"
        )
    guide = Path(__file__).parent / "knowledge" / "laptop_buying_guide.md"
    if guide.exists():
        documents.append(guide.read_text(encoding="utf-8"))
    return rag_answer(question, documents, chat_history=chat_history)


def create_user(username: str, password: str) -> tuple[bool, str]:
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,24}", username):
        return False, "Username must be 3–24 characters (letters, numbers or underscore)."
    if len(password) < 8:
        return False, "Use a password with at least 8 characters."
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()
    try:
        with connect() as con:
            con.execute("INSERT INTO users(username,salt,password_hash,created_at) VALUES(?,?,?,?)", (username, salt, digest, datetime.now(timezone.utc).isoformat()))
        return True, "Account created. You can sign in now."
    except sqlite3.IntegrityError:
        return False, "That username is already taken."

def verify_user(username: str, password: str):
    with connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (username.strip().lower(),)).fetchone()
    if not row:
        return None
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), row["salt"].encode(), 180000).hex()
    return {"id": row["id"], "username": row["username"]} if secrets.compare_digest(digest, row["password_hash"]) else None

def money(value: int) -> str:
    return f"₹{value:,.0f}"

def send_alert_email(recipient: str, product_name: str, target_price: int) -> tuple[bool, str]:
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("ALERT_FROM_EMAIL", username).strip()
    if not host or not sender:
        return False, "Email service is not configured; your in-app alert is saved."
    try:
        message = EmailMessage()
        message["Subject"] = f"LaptopSaathi price alert created: {product_name}"
        message["From"] = sender
        message["To"] = recipient
        message.set_content(
            f"Your LaptopSaathi price alert is active for {product_name}. "
            f"Your target is ₹{target_price:,}. This demo does not poll retailer prices automatically yet."
        )
        port = int(os.getenv("SMTP_PORT", "587"))
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            if username and password:
                server.login(username, password)
            server.send_message(message)
        return True, "Confirmation email sent."
    except Exception as exc:
        return False, f"Email could not be sent ({exc.__class__.__name__}); your in-app alert is saved."



st.set_page_config(page_title="LaptopSaathi | Find your fit", page_icon="💻", layout="wide")
init_db()

# Streamlit-native Google/OpenID Connect sign-in. Credentials belong in Streamlit Secrets.
try:
    if st.user.is_logged_in:
        google_email = str(st.user.email).strip().lower()
        if google_email:
            google_username = "google_" + hashlib.sha256(google_email.encode()).hexdigest()[:16]
            with connect() as con:
                con.execute("INSERT OR IGNORE INTO users(username,created_at,email) VALUES(?,?,?)",
                            (google_username, datetime.now(timezone.utc).isoformat(), google_email))
                row = con.execute("SELECT id,username,email FROM users WHERE username=?", (google_username,)).fetchone()
            st.session_state.user = {"id": row["id"], "username": row["username"], "email": row["email"], "provider": "google"}
except Exception:
    pass

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
:root { --green:#0c831f; --green-dark:#086319; --yellow:#f8cb46; --ink:#202020; --muted:#666; --line:#eeeeee; }
html, body, [class*="css"] { font-family:'Inter',sans-serif; color:var(--ink); }
.stApp { background:#f7f8fa; }
.block-container { max-width:1320px; padding-top:1rem; padding-bottom:3rem; }
h1,h2,h3,h4 { color:#202020; font-family:'Inter',sans-serif; letter-spacing:-.035em; }
h1 { font-weight:900; } h2,h3 { font-weight:800; }
[data-testid="stSidebar"] { display:none; }
header[data-testid="stHeader"] { background:transparent; }
.top-brand { font-size:1.65rem; font-weight:900; letter-spacing:-1.2px; color:#0c831f; }
.top-brand span { color:#202020; }
.delivery-chip { background:#fff7d8; border-radius:12px; padding:9px 12px; font-size:.82rem; color:#303030; font-weight:700; }
.hero { background:#f8cb46; border-radius:24px; padding:2rem 2.2rem; margin:1rem 0 1.3rem; border:0; position:relative; overflow:hidden; }
.hero h1 { font-size:clamp(2rem,4vw,3.3rem); line-height:1.06; margin:.4rem 0; max-width:680px; }
.hero p { color:#3b3422; font-size:1.02rem; max-width:620px; }
.eyebrow { font-size:.75rem; text-transform:uppercase; letter-spacing:.12em; font-weight:800; color:#5b4700; }
.pill { display:inline-block; background:#fff; color:#303030; border:1px solid #eadb9b; border-radius:8px; padding:.45rem .7rem; font-size:.78rem; font-weight:700; margin:.2rem .25rem .2rem 0; }
.product-card { background:#fff; border:1px solid #eee; border-radius:14px; padding:1rem; margin-bottom:.7rem; box-shadow:0 2px 8px #00000008; }
.small-muted { color:#666; font-size:.88rem; }
.bittu-wrap { display:flex; align-items:center; gap:12px; padding:10px 14px; margin:8px 0 14px; border:1px solid #e7e7e7; border-radius:14px; background:#fff; max-width:570px; box-shadow:0 2px 8px #00000008; }
.bittu-bot { width:64px; height:60px; flex:0 0 64px; position:relative; border-radius:19px; background:#d8f4dc; border:2px solid #0c831f; box-shadow:inset -5px -5px 0 #b7e7bf; }
.bittu-bot:before { content:""; position:absolute; width:3px; height:10px; background:#0c831f; left:29px; top:-12px; border-radius:4px; }
.bittu-bot:after { content:""; position:absolute; width:9px; height:9px; background:#f8cb46; border:2px solid white; border-radius:50%; left:25px; top:-20px; }
.bot-eye { position:absolute; top:19px; width:9px; height:11px; border-radius:50%; background:#174b25; }
.bot-eye.left { left:14px; } .bot-eye.right { right:14px; }
.bot-mouth { position:absolute; left:24px; bottom:10px; width:15px; height:6px; border-bottom:2px solid #174b25; border-radius:0 0 12px 12px; }
.bot-ear { position:absolute; top:21px; width:7px; height:16px; background:#b7e7bf; border:1px solid #0c831f; border-radius:5px; }
.bot-ear.left { left:-7px; } .bot-ear.right { right:-7px; }
.bittu-copy strong { font-size:1rem; color:#202020; } .bittu-copy span { color:#666; font-size:.85rem; }
div[data-testid="stButton"]>button, .stFormSubmitButton>button { background:#0c831f; color:#fff; border:1px solid #0c831f; border-radius:9px; font-weight:700; min-height:2.55rem; }
div[data-testid="stButton"]>button:hover, .stFormSubmitButton>button:hover { background:#086319; color:white; border-color:#086319; }
div[data-testid="stTextInput"] input, div[data-testid="stSelectbox"]>div, div[data-testid="stNumberInput"] input { border:1px solid #dedede; border-radius:10px; background:#fff; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-color:#eaeaea!important; border-radius:14px!important; background:#fff; box-shadow:0 2px 8px #00000008; }
div[data-testid="stMetric"] { background:#fff; border:1px solid #eee; padding:1rem; border-radius:14px; }
div[role="radiogroup"] { gap:.35rem; }
div[role="radiogroup"] label { background:white; border:1px solid #eee; border-radius:9px; padding:.45rem .8rem; font-weight:700; }
div[role="radiogroup"] label[data-checked="true"] { background:#e8f6eb; border-color:#0c831f; color:#086319; }
[data-testid="stTabs"] button { font-weight:700; }
hr { border-color:#ededed; }
</style>
""", unsafe_allow_html=True)

# Blinkit-inspired compact storefront header and navigation
h1c,h2c,h3c,h4c = st.columns([1.15,1.05,3.2,1.0])
with h1c:
    st.markdown('<div class="top-brand">Laptop<span>Saathi</span></div>',unsafe_allow_html=True)
with h2c:
    st.markdown('<div class="delivery-chip">⚡ QUICK PICKS<br><span style="font-weight:500">Smart laptop discovery</span></div>',unsafe_allow_html=True)
with h3c:
    st.text_input("Search laptops",placeholder="Search by brand, model or use (e.g. coding, gaming)…",key="global_search",label_visibility="collapsed")
with h4c:
    user=st.session_state.get("user")
    if user:
        st.caption("👤 "+(user.get("email") or user["username"])[:18])
        if st.button("Sign out",key="header_signout",use_container_width=True):
            if user.get("provider")=="google": st.logout()
            st.session_state.pop("user",None)
            st.rerun()
    else:
        try:
            auth_cfg = st.secrets.get("auth", {})
            google_auth_ready = all(auth_cfg.get(k) for k in ("client_id","client_secret","redirect_uri","cookie_secret","server_metadata_url"))
        except Exception:
            google_auth_ready = False
        if google_auth_ready:
            if st.button("Continue with Google",key="header_login",use_container_width=True):
                st.login()
        else:
            st.button("Continue with Google",key="header_login_unconfigured",use_container_width=True,disabled=True)
            st.caption("Google setup required — see Sign-in setup below.")
st.markdown("<div style='height:1px;background:#ececec;margin:12px 0'></div>",unsafe_allow_html=True)
page=st.radio("Main navigation",["Home","Shop","Compare","Ask Bittu","Reviews","Price alerts","My dashboard"],horizontal=True,label_visibility="collapsed",key="main_navigation")
st.markdown("<div style='height:1px;background:#ececec;margin:10px 0 18px'></div>",unsafe_allow_html=True)

if page == "Home":
    st.markdown("""<div class="hero"><div class="eyebrow">LAPTOP SHOPPING, MADE SIMPLE</div><h1>Find your next laptop.<br>Without the tech headache.</h1><p>Tell us what you need. Bittu will shortlist laptops that fit your budget, course and everyday work.</p><span class="pill">✓ Picks for your budget</span><span class="pill">✓ Honest pros & cons</span><span class="pill">✓ Easy comparisons</span></div>""", unsafe_allow_html=True)
    st.markdown("""<div class="bittu-wrap"><div class="bittu-bot"><i class="bot-ear left"></i><i class="bot-ear right"></i><i class="bot-eye left"></i><i class="bot-eye right"></i><i class="bot-mouth"></i></div><div class="bittu-copy"><strong>Hey, I'm Bittu 👋</strong><br><span>Pick your course, budget and usage. I'll do the laptop homework for you.</span></div></div>""",unsafe_allow_html=True)
    st.markdown("### Let's find your laptop")
    with st.expander("Google sign-in setup (owner only)", expanded=False):
        st.markdown("Google sign-in is ready in the code. To activate it, create a Google OAuth Web application and add these values under **Streamlit Cloud → App settings → Secrets**. Never commit these values to GitHub.")
        st.code('[auth]\nredirect_uri = "https://YOUR-APP-NAME.streamlit.app/oauth2callback"\ncookie_secret = "GENERATE_A_LONG_RANDOM_SECRET"\nclient_id = "YOUR_GOOGLE_CLIENT_ID"\nclient_secret = "YOUR_GOOGLE_CLIENT_SECRET"\nserver_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"', language="toml")
        st.caption("The exact deployed app URL must also be added to Google Cloud → OAuth client → Authorized redirect URIs, with /oauth2callback at the end.")
    with st.form("bittu_finder"):
        course = st.selectbox("Your course", ["B.Tech CSE / Programming", "AI / Data Science", "BCA / MCA", "Other Engineering", "Gaming", "Video editing", "Graphic / UI design", "Animation / 3D", "Architecture / CAD", "Commerce / CA", "MBA", "Medical", "Law", "Arts / Humanities", "School student", "Content creation", "Office work", "Other"])
        budget_label = st.selectbox("Your budget", ["Under ₹20,000", "₹20,000–30,000", "₹30,000–45,000", "₹45,000–60,000", "₹60,000–80,000", "₹80,000–1,00,000", "₹1,00,000–1,50,000", "₹1,50,000–2,00,000", "Above ₹2,00,000"])
        usage = st.text_input("What will you do on it?", placeholder="Coding, ML projects, video editing, classes…")
        submitted = st.form_submit_button("Show my laptops ✨", use_container_width=True)
    if submitted:
        budget_limits = {"Under ₹20,000":20000,"₹20,000–30,000":30000,"₹30,000–45,000":45000,"₹45,000–60,000":60000,"₹60,000–80,000":80000,"₹80,000–1,00,000":100000,"₹1,00,000–1,50,000":150000,"₹1,50,000–2,00,000":200000,"Above ₹2,00,000":250000}
        st.session_state["bittu_profile"] = {"course":course,"budget":budget_limits[budget_label],"budget_label":budget_label,"usage":usage}
    profile = st.session_state.get("bittu_profile")
    if profile:
        picks = recommend(profile["budget"], "Any", 8)
        if not picks.empty:
            usage_text = (profile["course"] + " " + profile["usage"]).lower()
            def fit_score(row):
                score = float(row["score"])
                if any(word in usage_text for word in ["ai","ml","machine learning","data science","coding","programming","developer","python"]):
                    score += 18 if row["ram"] >= 16 else 0
                    score += 10 if "Developer" in row["purpose"] else 0
                if any(word in usage_text for word in ["gaming","game","3d","animation","video","editing","creator","graphic"]):
                    score += 20 if "Gaming" in row["purpose"] or "Creator" in row["purpose"] else 0
                    score += 12 if "NVIDIA" in row["gpu"] else 0
                if any(word in usage_text for word in ["class","study","school","college","office","notes"]):
                    score += 10 if "Student" in row["purpose"] or "Office" in row["purpose"] else 0
                return score
            picks = picks.assign(fit=picks.apply(fit_score,axis=1)).sort_values("fit",ascending=False).head(3)
            st.markdown("### Your top 3 picks")
            st.caption(f"{profile['course']} · {profile['budget_label']} · {profile['usage'] or 'Everyday use'}")
            labels = ["Best match","Best value","Think first"]
            cols = st.columns(3)
            for i, (_, p) in enumerate(picks.iterrows()):
                with cols[i]:
                    with st.container(border=True):
                        st.caption(labels[i])
                        st.markdown(f"#### {p['brand']} {p['model']}")
                        st.markdown(f"### {money(int(p['price']))}")
                        st.write(f"{p['cpu']} · {int(p['ram'])} GB RAM · {int(p['storage'])} GB SSD")
                        why = "Strongest fit for your selected use and budget." if i == 0 else ("Good balance of price and everyday performance." if i == 1 else "Check this option's trade-offs, weight and upgradeability.")
                        tradeoff = "Verify exact configuration and warranty before buying."
                        st.caption(f"**Why:** {why}")
                        st.caption(f"**Trade-off:** {tradeoff}")
                        if st.button("View details",key=f"bittu_pick_{int(p['id'])}",use_container_width=True):
                            st.session_state["selected_product"] = int(p["id"])
                            st.rerun()
            selected_id = st.session_state.get("selected_product")
            if selected_id:
                selected = next((item for item in PRODUCTS if item["id"] == selected_id), None)
                if selected:
                    with st.container(border=True):
                        st.markdown(f"#### More about {selected['brand']} {selected['model']}")
                        st.write(f"{selected['cpu']} · {selected['ram']} GB RAM · {selected['storage']} GB SSD · {selected['gpu']}")
                        st.caption(f"{selected['display']} · {selected['weight']} kg · {selected['purpose']}")
                        if st.button("Close details", key="close_bittu_details"):
                            st.session_state.pop("selected_product", None)
                            st.rerun()
            st.markdown("""<div class="product-card"><b>Courses to go with it</b><br><span class="small-muted">Python basics · Git & GitHub · Your course's specialist tools</span></div>""",unsafe_allow_html=True)
        else:
            st.warning("Is budget mein catalogue ka exact match nahi mila. Shop section mein filters adjust karke dekho.")
    st.info("Demo catalogue only: prices and ratings are illustrative, not live retailer offers. Please verify the exact model and current price with the seller.")

elif page == "Shop":
    st.markdown("## Shop laptops")
    st.caption("Explore popular picks, compare specs and find the right fit.")
    st.caption("Browse the sample catalogue. Prices are illustrative and may change; verify before buying.")
    needs = [
        ("Low budget (under ₹50,000)", [1,2,3,4]),
        ("High budget", [5,6,7,8]),
        ("For gaming", [5,6]),
        ("For study", [1,2,3,7]),
    ]
    need_cols = st.columns(3)
    for i,(label,ids) in enumerate(needs):
        with need_cols[i % 3]:
            names = [f"{p['brand']} {p['model']}" for p in PRODUCTS if p["id"] in ids]
            with st.container(border=True):
                st.markdown(f"**{label}**")
                st.caption(" · ".join(names[:3]))
    st.markdown("### Laptop catalogue")
    brands = ["All brands"] + sorted({p["brand"] for p in PRODUCTS})
    cpu_types = ["Any processor"] + sorted({("AMD" if "Ryzen" in p["cpu"] else "Apple" if "Apple" in p["cpu"] else "Intel") for p in PRODUCTS})
    ram_options = ["Any RAM", "8 GB or more", "16 GB or more"]
    gpu_options = ["Any graphics", "Dedicated GPU", "Integrated graphics"]
    purpose_options = ["Any use"] + sorted({p["purpose"] for p in PRODUCTS})
    c1,c2,c3 = st.columns(3)
    with c1: chosen_brand = st.selectbox("Brand",brands)
    with c2: max_price = st.slider("Maximum price",MIN_BUDGET,150000,90000,step=5000,format="₹%d")
    with c3: chosen_cpu = st.selectbox("Processor brand",cpu_types)
    c4,c5,c6 = st.columns(3)
    with c4: chosen_ram = st.selectbox("Memory",ram_options)
    with c5: chosen_gpu = st.selectbox("Graphics",gpu_options)
    with c6: chosen_purpose = st.selectbox("Best for",purpose_options)
    query=st.session_state.get("global_search","").strip().lower()
    def matches_filters(p):
        cpu_brand = "AMD" if "Ryzen" in p["cpu"] else "Apple" if "Apple" in p["cpu"] else "Intel"
        return (
            (chosen_brand == "All brands" or p["brand"] == chosen_brand)
            and p["price"] <= max_price
            and (chosen_cpu == "Any processor" or cpu_brand == chosen_cpu)
            and (chosen_ram == "Any RAM" or (p["ram"] >= (16 if chosen_ram == "16 GB or more" else 8)))
            and (chosen_gpu == "Any graphics" or (("NVIDIA" in p["gpu"]) == (chosen_gpu == "Dedicated GPU")))
            and (chosen_purpose == "Any use" or p["purpose"] == chosen_purpose)
            and (not query or query in " ".join([p["brand"],p["model"],p["cpu"],p["gpu"],p["purpose"],p["description"]]).lower())
        )
    visible = [p for p in PRODUCTS if matches_filters(p)]
    for start_i in range(0,len(visible),2):
        pair = st.columns(2)
        for col,p in zip(pair,visible[start_i:start_i+2]):
            with col:
                with st.container(border=True):
                    st.markdown(f"#### {p['brand']} {p['model']}")
                    st.markdown(f"**Price:** {money(p['price'])}")
                    st.write(f"**Specs:** {p['cpu']} · {p['ram']} GB RAM · {p['storage']} GB SSD")
                    st.caption(f"**Graphics:** {p['gpu']} · **Display:** {p['display']}")
                    st.caption(f"**Use:** {p['purpose']} · ⭐ {p['rating']}")
                    st.write(p["description"])
                    if st.button("Full specifications",key=f"shop_details_{p['id']}",use_container_width=True):
                        st.session_state["detail_product_id"] = p["id"]
                    if st.session_state.get("detail_product_id") == p["id"]:
                        with st.container(border=True):
                            st.markdown("**Detailed specification sheet**")
                            detail_rows = {
                                "Processor": p["cpu"], "Memory": f"{p['ram']} GB RAM",
                                "Storage": f"{p['storage']} GB SSD", "Graphics": p["gpu"],
                                "Display": p["display"], "Weight": f"{p['weight']} kg",
                                "Intended use": p["purpose"], "Catalogue rating": f"{p['rating']}/5 (demo)",
                                "Price status": "Illustrative demo price — not a live offer",
                                "Battery / panel brightness / colour gamut / warranty": "Not verified in this starter catalogue"
                            }
                            st.table(pd.DataFrame(list(detail_rows.items()),columns=["Specification","Details"]))
                    if st.button("Save laptop ♡",key=f"shop_save_{p['id']}",disabled=not bool(st.session_state.get("user")),use_container_width=True):
                        with connect() as con:
                            con.execute("INSERT OR IGNORE INTO saved(user_id,product_id) VALUES(?,?)",(st.session_state.user["id"],p["id"]))
                        st.toast("Saved to your dashboard!")
    if not visible:
        st.warning("No products match these filters. Increase your maximum price.")

elif page == "Compare":
    st.title("Compare laptops")
    st.write("Choose up to four products to see their trade-offs together.")
    options = {f"{p['brand']} {p['model']} — {money(p['price'])}": p["id"] for p in PRODUCTS}
    selected = st.multiselect("Select products", list(options), max_selections=4)
    chosen = [p for p in PRODUCTS if p["id"] in [options[s] for s in selected]]
    if chosen:
        compare = pd.DataFrame([{k: p[k] for k in ["brand","model","price","cpu","ram","storage","gpu","display","weight","purpose","rating"]} for p in chosen]).set_index(["brand","model"]).T
        compare.loc["price"] = [money(p["price"]) for p in chosen]
        st.dataframe(compare, use_container_width=True)
        st.caption("Tip: choose based on your real workload, upgradeability, warranty and verified seller price—not just the highest specification.")
        st.warning("Battery life, display quality, upgradeability and seller prices are not verified in this demo catalogue. Confirm the exact configuration with the seller before purchase.")
    else:
        st.info("Pick two or three laptops to compare.")

elif page == "Ask Bittu":
    st.title("Meet Bittu 🤖")
    st.markdown("""<div class="bittu-wrap"><div class="bittu-bot"><i class="bot-ear left"></i><i class="bot-ear right"></i><i class="bot-eye left"></i><i class="bot-eye right"></i><i class="bot-mouth"></i></div><div class="bittu-copy"><strong>Hi, I'm Bittu!</strong><br><span>Your little laptop-assistant robot. Tell me your budget, work or confusion — I'll help you figure it out.</span></div></div>""", unsafe_allow_html=True)
    st.write("Ask in English or Hinglish about laptop specs, budgets, comparisons and your workload.")

    config = provider_config()
    if ai_is_configured():
        st.success(f"AI provider configured · {config['provider'].title()} · {config['model']}")
    else:
        st.warning("Bittu's retrieval mode is available, but the generative AI model is not connected yet. Add a provider API key in Streamlit Cloud → App → Settings → Secrets.")
    with st.expander("Connect Bittu to Gemini AI (recommended starter setup)"):
        st.markdown(
            "1. Create an API key in [Google AI Studio](https://aistudio.google.com/app/apikey). "
            "2. Open your deployed app's **Manage app → Settings → Secrets**. "
            "3. Paste the following TOML and replace the placeholder with your own key. "
            "4. Save and reboot the app. Never paste your key into GitHub or this chat."
        )
        st.code('LLM_PROVIDER = "gemini"\nLLM_MODEL = "gemini-2.5-flash"\nLLM_API_KEY = "PASTE_YOUR_PRIVATE_API_KEY_HERE"', language="toml")
        st.caption("You can also use OpenAI or Anthropic by changing LLM_PROVIDER, LLM_MODEL and LLM_API_KEY in Secrets.")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    for item in st.session_state.chat:
        with st.chat_message(item["role"], avatar="🤖" if item["role"] == "assistant" else "🧑‍💻"):
            st.markdown(item["content"])
    question = st.chat_input("Try: I have ₹50,000 for Python, ML and college. What should I look for?")
    if question:
        history = st.session_state.chat[-8:]
        st.session_state.chat.append({"role": "user", "content": question})
        with st.chat_message("assistant", avatar="🤖"):
            with st.spinner("Bittu is checking the laptop knowledge base..."):
                answer = grounded_answer(question, chat_history=history)
            st.markdown(answer)
        st.session_state.chat.append({"role": "assistant", "content": answer})
    if st.session_state.chat and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()

elif page == "Reviews":
    st.title("Community reviews")
    st.write("Share a useful experience. Reviews are stored locally in this app's SQLite database.")
    if not st.session_state.get("user"):
        st.info("Sign in from the sidebar to post a review.")
    else:
        product_names = {f"{p['brand']} {p['model']}": p["id"] for p in PRODUCTS}
        with st.form("review_form"):
            product_name = st.selectbox("Laptop", list(product_names))
            rating = st.slider("Your rating", 1, 5, 4)
            body = st.text_area("Your review", max_chars=800, placeholder="What worked well? What should a buyer know?")
            submitted = st.form_submit_button("Publish review")
        if submitted:
            if len(body.strip()) < 15: st.error("Please write at least 15 characters.")
            else:
                with connect() as con:
                    con.execute("INSERT INTO reviews(user_id,product_id,rating,body,created_at) VALUES(?,?,?,?,?)", (st.session_state.user["id"], product_names[product_name], rating, body.strip(), datetime.now(timezone.utc).isoformat()))
                st.success("Review published.")
    with connect() as con:
        reviews = con.execute("SELECT r.rating,r.body,r.created_at,u.username,p.brand,p.model FROM reviews r JOIN users u ON u.id=r.user_id JOIN (SELECT id,brand,model FROM (SELECT 1 id,'Lenovo' brand,'IdeaPad Slim 3' model UNION SELECT 2,'ASUS','Vivobook Go 15' UNION SELECT 3,'Acer','Aspire Lite' UNION SELECT 4,'HP','15s' UNION SELECT 5,'ASUS','TUF Gaming F15' UNION SELECT 6,'Lenovo','LOQ 15' UNION SELECT 7,'Apple','MacBook Air M2' UNION SELECT 8,'Dell','Inspiron 14')) p ON p.id=r.product_id ORDER BY r.id DESC LIMIT 30").fetchall()
    if reviews:
        for r in reviews:
            with st.container(border=True):
                st.write(f"**{r['brand']} {r['model']}** · {'⭐' * r['rating']}")
                st.write(r["body"])
                st.caption(f"By {r['username']} · {r['created_at'][:10]}")
    else:
        st.caption("No community reviews yet. Be the first to add one.")

elif page == "Price alerts":
    st.title("Price watch")
    st.write("Set a target price. This starter records alerts and can show in-app status; automatic retailer price polling is not connected yet.")
    if not st.session_state.get("user"):
        st.info("Sign in from the sidebar to create and view alerts.")
    else:
        options = {f"{p['brand']} {p['model']} — {money(p['price'])}": p for p in PRODUCTS}
        with st.form("alert_form"):
            name = st.selectbox("Choose a laptop", list(options))
            target = st.number_input("Notify me when the price is at or below (₹)", min_value=MIN_BUDGET, max_value=300000, value=max(MIN_BUDGET, options[name]["price"]-3000), step=500)
            email_address = st.text_input("Email for confirmation (optional)")
            submitted = st.form_submit_button("Create price alert")
        if submitted:
            with connect() as con:
                con.execute("INSERT INTO alerts(user_id,product_id,target_price,created_at,email) VALUES(?,?,?,?,?)", (st.session_state.user["id"], options[name]["id"], int(target), datetime.now(timezone.utc).isoformat(), email_address.strip() or None))
                con.execute("INSERT INTO notifications(user_id,message,created_at) VALUES(?,?,?)", (st.session_state.user["id"], f"Price alert created for {name} at {money(int(target))}.", datetime.now(timezone.utc).isoformat()))
            if email_address.strip():
                sent, email_message = send_alert_email(email_address.strip(), name, int(target))
                st.success("In-app alert saved. " + email_message)
            else:
                st.success("In-app alert saved. Add an email address and configure SMTP to receive email confirmations. Automatic live price checks are not active in this demo.")
        with connect() as con:
            alerts = con.execute("SELECT a.target_price,a.active,p.brand,p.model FROM alerts a JOIN (SELECT 1 id,'Lenovo' brand,'IdeaPad Slim 3' model UNION SELECT 2,'ASUS','Vivobook Go 15' UNION SELECT 3,'Acer','Aspire Lite' UNION SELECT 4,'HP','15s' UNION SELECT 5,'ASUS','TUF Gaming F15' UNION SELECT 6,'Lenovo','LOQ 15' UNION SELECT 7,'Apple','MacBook Air M2' UNION SELECT 8,'Dell','Inspiron 14') p ON p.id=a.product_id WHERE a.user_id=? ORDER BY a.rowid DESC", (st.session_state.user["id"],)).fetchall()
        for a in alerts: st.write(f"**{a['brand']} {a['model']}** · Target {money(a['target_price'])} · {'Active' if a['active'] else 'Paused'}")

elif page == "My dashboard":
    st.title("Your dashboard")
    if not st.session_state.get("user"):
        st.info("Sign in or create an account below to use your personal dashboard.")
        tab1,tab2 = st.tabs(["Sign in","Create account"])
        with tab1:
            with st.form("login"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                go = st.form_submit_button("Sign in")
            if go:
                result = verify_user(username,password)
                if result: st.session_state.user = result; st.success("Welcome back!"); st.rerun()
                else: st.error("Username or password didn't match.")
        with tab2:
            with st.form("signup"):
                new_username = st.text_input("Choose a username")
                new_password = st.text_input("Choose a password (8+ characters)", type="password")
                confirm = st.text_input("Confirm password", type="password")
                make = st.form_submit_button("Create account")
            if make:
                if new_password != confirm: st.error("Passwords do not match.")
                else:
                    ok,msg = create_user(new_username,new_password)
                    (st.success if ok else st.error)(msg)
    else:
        uid = st.session_state.user["id"]
        with connect() as con:
            saved = con.execute("SELECT product_id FROM saved WHERE user_id=?", (uid,)).fetchall()
            reviews = con.execute("SELECT COUNT(*) n FROM reviews WHERE user_id=?", (uid,)).fetchone()["n"]
            alerts = con.execute("SELECT COUNT(*) n FROM alerts WHERE user_id=? AND active=1", (uid,)).fetchone()["n"]
            notes = con.execute("SELECT message,created_at FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
        a,b,c = st.columns(3)
        a.metric("Saved laptops",len(saved)); b.metric("Your reviews",reviews); c.metric("Active alerts",alerts)
        st.subheader("Saved laptops")
        saved_ids = {r["product_id"] for r in saved}
        for p in PRODUCTS:
            if p["id"] in saved_ids: st.write(f"💻 **{p['brand']} {p['model']}** · {money(p['price'])}")
        st.subheader("Notifications")
        if notes:
            for n in notes: st.caption(f"• {n['message']} · {n['created_at'][:10]}")
        else: st.caption("You're all caught up.")

st.divider()
st.caption("LaptopSaathi · Original student-built project · Sample catalogue only; verify current prices, specifications and warranty with the seller before purchase.")
