"""Visual theme: gradient background, glass card, hero banner, stepper and result cards."""
import html
import streamlit as st

CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700&display=swap');
.stApp{background:radial-gradient(circle at 10% 8%,rgba(45,212,191,.38),transparent 40%),radial-gradient(circle at 90% 10%,rgba(99,102,241,.30),transparent 42%),radial-gradient(circle at 75% 95%,rgba(244,114,182,.24),transparent 40%),linear-gradient(160deg,#e3f7f2,#e6edfc);background-attachment:fixed}
header[data-testid="stHeader"]{background:transparent}
.stApp,.stApp p,.stApp label,.stApp button,.stApp input,.stApp textarea,.stApp h1,.stApp h2,.stApp h3{font-family:'Poppins',system-ui,sans-serif}
.block-container{max-width:860px;background:rgba(255,255,255,.80);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.75);border-radius:26px;padding:2rem 2.2rem 2.5rem;margin-top:1rem;box-shadow:0 24px 60px rgba(15,118,110,.18)}
@media(max-width:640px){.block-container{padding:1.2rem 1rem 2rem;border-radius:18px}}
h2,h3{color:#0f3f4a}
button[kind="primary"],button[kind="primaryFormSubmit"],.stDownloadButton>button{background:linear-gradient(135deg,#0d9488,#2563eb)!important;color:#fff!important;border:0!important;border-radius:12px!important;padding:.55rem 1.4rem;font-weight:600;box-shadow:0 8px 18px rgba(37,99,235,.28);transition:transform .15s}
button[kind="primary"]:hover,button[kind="primaryFormSubmit"]:hover{transform:translateY(-2px)}
button[kind="primary"]:disabled{opacity:.45;box-shadow:none}
button[kind="secondary"]{border:1.5px solid #0d9488;border-radius:12px;color:#0f766e;background:#fff;font-weight:600}
button[data-baseweb="tab"]{font-weight:600}
div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:16px;background:rgba(255,255,255,.9)}
section[data-testid="stSidebar"]{background:linear-gradient(185deg,#0f766e 0%,#1e40af 100%)}
section[data-testid="stSidebar"]>div{background:transparent}
section[data-testid="stSidebar"] *{color:#f0fdfa!important}
section[data-testid="stSidebar"] .stButton>button{background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.5);border-radius:12px;box-shadow:none}
.hero{background:linear-gradient(135deg,#0f766e 0%,#0e7490 45%,#4f46e5 100%);color:#fff;border-radius:22px;padding:26px 30px;margin-bottom:20px;position:relative;overflow:hidden;box-shadow:0 14px 30px rgba(79,70,229,.25)}
.hero:after{content:"";position:absolute;right:-50px;top:-50px;width:200px;height:200px;border-radius:50%;background:rgba(255,255,255,.13)}
.hero:before{content:"";position:absolute;right:70px;bottom:-70px;width:140px;height:140px;border-radius:50%;background:rgba(255,255,255,.08)}
.hero-emoji{font-size:2.2rem}
.hero-title{font-size:2.1rem;font-weight:700;line-height:1.2;color:#fff}
.hero p{color:rgba(255,255,255,.92);margin:.4rem 0 0;max-width:34em}
.steps{display:flex;gap:8px;margin:2px 0 20px}
.step{flex:1;text-align:center;padding:8px 6px;border-radius:999px;font-size:.8rem;font-weight:600;background:#e2ecea;color:#5c7a76}
.step.done{background:#ccfbf1;color:#0f766e}
.step.on{background:linear-gradient(135deg,#0d9488,#2563eb);color:#fff;box-shadow:0 6px 14px rgba(37,99,235,.3)}
.alert{border-radius:16px;padding:16px 20px;margin:8px 0 18px;border-left:8px solid}
.alert.red{background:#fee2e2;border-color:#dc2626;color:#7f1d1d}
.alert.amber{background:#fef3c7;border-color:#d97706;color:#78350f}
.alert.green{background:#dcfce7;border-color:#16a34a;color:#14532d}
.alert .t{font-size:1.15rem;font-weight:700}
.alert ul{margin:.5rem 0 0 1.1rem;padding:0}
.dx{background:#fff;border-radius:14px;padding:12px 16px;margin:8px 0;border:1px solid #d3e5e1;box-shadow:0 4px 10px rgba(15,118,110,.07)}
.dx .n{display:flex;justify-content:space-between;font-weight:600;color:#12343b}
.bar{height:10px;background:#e2ecea;border-radius:6px;overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#14b8a6,#6366f1);border-radius:6px}
.qn{display:inline-block;background:#e0f2fe;color:#075985;border-radius:999px;padding:2px 12px;font-size:.78rem;font-weight:600}
.qt{font-size:1.08rem;font-weight:600;color:#12343b;margin:6px 0 2px}
.qw{font-size:.82rem;color:#5c7a76}
</style>"""

def apply():
    st.markdown(CSS, unsafe_allow_html=True)

def hero(title, sub, emoji="🩺"):
    st.markdown(f'<div class="hero"><div class="hero-emoji">{emoji}</div><div class="hero-title">{html.escape(title)}</div><p>{html.escape(sub)}</p></div>', unsafe_allow_html=True)

def stepper(labels, idx):
    cls = lambda i: "on" if i == idx else ("done" if i < idx else "")
    st.markdown('<div class="steps">' + "".join(f'<div class="step {cls(i)}">{i + 1}. {html.escape(l)}</div>' for i, l in enumerate(labels)) + "</div>", unsafe_allow_html=True)

def banner(level, title, msg, flags=()):
    fl = "<ul>" + "".join(f"<li>{html.escape(f)}</li>" for f in flags) + "</ul>" if flags else ""
    st.markdown(f'<div class="alert {level}"><div class="t">{html.escape(title)}</div>{html.escape(msg)}{fl}</div>', unsafe_allow_html=True)

def dx_card(name, cf):
    st.markdown(f'<div class="dx"><div class="n"><span>{html.escape(name)}</span><span>{cf:.0%}</span></div><div class="bar"><i style="width:{cf * 100:.0f}%"></i></div></div>', unsafe_allow_html=True)

def question(i, n, text, why):
    st.markdown(f'<span class="qn">Question {i} of {n}</span><div class="qt">{html.escape(text)}</div><div class="qw">Helps check: {html.escape(why)}</div>', unsafe_allow_html=True)
