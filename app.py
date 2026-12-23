"""MediDiag Expert System: Streamlit UI. Run with: streamlit run app.py"""
import re
import pandas as pd
import streamlit as st
import db, engine, theme

st.set_page_config(page_title="MediDiag Expert System", page_icon="🩺", layout="centered")
db.init()
theme.apply()
ss = st.session_state
for _k, _v in {"user": None, "fails": 0, "result": None, "stage": "form", "case": {}}.items():
    ss.setdefault(_k, _v)
DURS = {"Less than a day": .5, "1–3 days": 2, "4–7 days": 5, "More than a week": 10}
RISKS = {"chronic": "Chronic condition (diabetes, heart, lung or kidney disease)", "pregnant": "Pregnant",
         "smoker": "Smoker", "mosquito": "Lives in or visited a dengue area, or has mosquito bites"}
SEVS = ["Mild", "Moderate", "Severe"]
SEXES = ["Female", "Male"]

def rows(df):
    return df.to_dict("records")

# ---------------- authentication ----------------
def auth_page():
    theme.hero("MediDiag", "Your smart first step before seeing a doctor. Answer a few questions and get a clear, preliminary health check.")
    t_login, t_reg = st.tabs(["Log in", "Register"])
    with t_login, st.form("login"):
        u = st.text_input("Username"); p = st.text_input("Password", type="password")
        if st.form_submit_button("Log in", type="primary"):
            if ss.fails >= 5:
                st.error("Too many failed attempts. Reload the page to try again.")
            else:
                user = db.login(u, p)
                if user:
                    ss.user, ss.fails = user, 0; st.rerun()
                ss.fails += 1; st.error("Incorrect username or password.")
    with t_reg, st.form("register"):
        name = st.text_input("Full name"); u = st.text_input("Choose a username")
        p = st.text_input("Password", type="password", help="At least 8 characters with a letter and a number")
        p2 = st.text_input("Confirm password", type="password")
        if st.form_submit_button("Create account", type="primary"):
            err = db.register(u, name, p, p2)
            if err: st.error(err)
            else: st.success("Account created. Switch to the Log in tab.")

# ---------------- symptom check: form -> follow-up questions -> result ----------------
def reset_case():
    ss.case, ss.result, ss.stage = {}, None, "form"

def finalize(kb):
    c = ss.case
    res = engine.infer(kb, c["sym"], c["dur"], c["risks"], c.get("answers"))
    tr = engine.triage(kb, c["sym"], c["age"], c["risks"], res, c["dur"])
    lines = [f"MediDiag summary for {ss.user['name']}, age {c['age']}, {c['sex']}",
             f"Duration: {c['dur_label']}",
             "Symptoms: " + ", ".join(f"{kb['symptoms'][k]} ({engine.SEV_NAME[v]})" for k, v in c["sym"].items())]
    active = [k for k, v in c["risks"].items() if v]
    if active: lines.append("Risk factors: " + ", ".join(active))
    for q in c.get("qs", []):
        lines.append(f"Follow-up: {q['question']} {c['answers'].get(q['id'], 'Not asked')}")
    lines.append(f"Urgency: {tr['title']}")
    if tr["flags"]: lines.append("Red flags: " + "; ".join(tr["flags"]))
    lines.append("Possible conditions: " + (", ".join(f"{r['name']} ({r['cf']:.0%})" for r in res) or "none matched"))
    lines.append("Preliminary screening only, not a diagnosis.")
    summary = "\n".join(lines)
    db.x("INSERT INTO assessments(user_id,urgency,top_condition,summary) VALUES(?,?,?,?)",
         (ss.user["id"], tr["level"], res[0]["name"] if res else "", summary))
    ss.result, ss.stage = {"res": res, "tr": tr, "summary": summary}, "result"

def form_stage(kb):
    c = ss.case; old = c.get("risks", {})
    st.subheader("Tell us about you")
    c1, c2 = st.columns(2)
    age = int(c1.number_input("Age (years)", 0, 120, c.get("age", 30), 1, key="in_age"))
    sex = c2.radio("Sex", SEXES, index=SEXES.index(c.get("sex", "Female")), horizontal=True, key="in_sex")
    preg_ok = sex == "Female" and 12 <= age <= 55
    smoke_ok = age >= 10
    st.write("**Health and exposure**")
    risks = {
        "chronic": st.checkbox(RISKS["chronic"], old.get("chronic", False), key="r_chronic"),
        "pregnant": st.checkbox(RISKS["pregnant"], bool(old.get("pregnant")) and preg_ok, disabled=not preg_ok,
                                key=f"r_preg_{preg_ok}", help="Only available for females aged 12–55") and preg_ok,
        "smoker": st.checkbox(RISKS["smoker"], bool(old.get("smoker")) and smoke_ok, disabled=not smoke_ok,
                              key=f"r_smoke_{smoke_ok}", help="Only available from age 10") and smoke_ok,
        "mosquito": st.checkbox(RISKS["mosquito"], old.get("mosquito", False), key="r_mosq")}
    st.subheader("Your symptoms")
    chosen = st.multiselect(f"Which symptoms do you have? (up to {engine.MAX_SYMPTOMS})", list(kb["symptoms"]),
                            default=[k for k in c.get("sym", {}) if k in kb["symptoms"]],
                            format_func=kb["symptoms"].get, key="in_syms")
    sym = {}
    for k in chosen:
        dv = SEVS[c.get("sym", {}).get(k, 2) - 1]
        sym[k] = SEVS.index(st.select_slider(f"How severe is your {kb['symptoms'][k].lower()}?", SEVS, value=dv, key=f"s_{k}")) + 1
    dur_label = st.selectbox("How long have you had these symptoms?", list(DURS),
                             index=list(DURS).index(c.get("dur_label", "1–3 days")), key="in_dur")
    errors, warns = engine.validate_profile(age, sex, risks, len(sym))
    for e in errors: st.error(e)
    for w in warns: st.info(w)
    if not sym: st.caption("Select at least one symptom to continue.")
    if st.button("Continue →", type="primary", disabled=bool(errors) or not sym):
        ss.case = {"age": age, "sex": sex, "risks": risks, "sym": sym, "dur_label": dur_label, "dur": DURS[dur_label]}
        ss.case["qs"] = engine.pick_questions(kb, sym, DURS[dur_label], risks)
        ss.case["answers"] = {}
        if ss.case["qs"]: ss.stage = "followup"
        else: finalize(kb)
        st.rerun()

def followup_stage(kb):
    c = ss.case; qs = c["qs"]
    st.subheader("A few quick questions")
    st.caption(f"{len(qs)} short question{'s' if len(qs) > 1 else ''} to help narrow down what may be going on.")
    answers = {}
    for i, q in enumerate(qs, 1):
        with st.container(border=True):
            theme.question(i, len(qs), q["question"], q["disease"])
            answers[q["id"]] = st.radio(q["question"], ["Yes", "No", "Not sure"], index=None, horizontal=True,
                                        key=f"fq_{q['id']}", label_visibility="collapsed")
    done = all(a is not None for a in answers.values())
    if not done: st.caption("Please answer every question. Choose “Not sure” if you can’t tell.")
    b1, b2 = st.columns(2)
    if b1.button("← Back"):
        ss.stage = "form"; st.rerun()
    if b2.button("See my result →", type="primary", disabled=not done):
        c["answers"] = answers; finalize(kb); st.rerun()

def result_stage():
    r = ss.result
    theme.banner(r["tr"]["level"], r["tr"]["title"], r["tr"]["msg"], r["tr"]["flags"])
    st.subheader("Possible conditions")
    st.caption("Confidence is a certainty-factor score from the matched rules, not the probability of having the illness.")
    if not r["res"]: st.info("No condition in the knowledge base matched your answers well. If you are worried, see a doctor.")
    for cnd in r["res"]:
        theme.dx_card(cnd["name"], cnd["cf"])
        with st.expander("Why this was suggested"):
            st.write("\n".join(f"- {f}" for f in cnd["fired"]))
    st.subheader("Recommended next steps")
    steps = ["Do not wait to see if symptoms improve.", "Bring this summary and a list of your medicines."] \
        if r["tr"]["level"] == "red" else (r["res"][0]["advice"] if r["res"] else ["Monitor your symptoms and see a doctor if unsure."])
    st.write("\n".join(f"- {s}" for s in steps))
    st.subheader("Summary for your doctor")
    st.code(r["summary"], language=None)
    d1, d2 = st.columns(2)
    d1.download_button("Download summary", r["summary"], "medidiag_summary.txt")
    if d2.button("Start a new check"):
        reset_case(); st.rerun()

def assess_page():
    theme.hero("Symptom check", "Tell us how you feel, answer a few quick questions, and get your result.", "🩺")
    kb = engine.load_kb()
    theme.stepper(["Your symptoms", "Quick questions", "Your result"], ["form", "followup", "result"].index(ss.stage))
    {"form": form_stage, "followup": followup_stage}.get(ss.stage, lambda _kb: result_stage())(kb)

def history_page():
    st.header("My history")
    h = db.q("SELECT created,urgency,top_condition,summary FROM assessments WHERE user_id=? ORDER BY id DESC", (ss.user["id"],))
    if not h: st.info("No assessments yet. Start a new symptom check."); return
    icon = {"red": "🔴 High risk", "amber": "🟠 See doctor", "green": "🟢 Self-care"}
    for a in h:
        with st.expander(f"{a['created']} · {icon.get(a['urgency'], '')} · {a['top_condition'] or 'No match'}"):
            st.code(a["summary"], language=None)

def account_page():
    st.header("My account")
    st.write(f"**{ss.user['name']}** (`{ss.user['username']}`), role: {ss.user['role']}")
    with st.form("pw"):
        old = st.text_input("Current password", type="password"); new = st.text_input("New password", type="password")
        if st.form_submit_button("Change password", type="primary"):
            err = db.change_password(ss.user["id"], old, new)
            st.error(err) if err else st.success("Password changed.")

# ---------------- admin: rule management ----------------
def save_msg(err):
    if err: st.error(err)
    else: st.toast("Saved ✅"); st.rerun()

def admin_page():
    st.header("Knowledge base manager")
    tabs = dict(zip(["Rules", "Follow-up questions", "Diseases", "Symptoms", "Red flags", "Users"],
                    st.tabs(["Rules", "Follow-up questions", "Diseases", "Symptoms", "Red flags", "Users"])))
    syms = db.q("SELECT * FROM symptoms ORDER BY label"); keys = [s["key"] for s in syms]
    dxs = db.q("SELECT id,name FROM diseases ORDER BY name")
    with tabs["Rules"]:
        if not dxs: st.info("Add a disease first.")
        else:
            d = st.selectbox("Disease", dxs, format_func=lambda x: x["name"])
            st.caption("Each row says: if this symptom is present, add this much certainty (0.01–0.99) to the disease.")
            df = pd.DataFrame(db.q("SELECT id,symptom_key,cf FROM rules WHERE disease_id=?", (d["id"],)), columns=["id", "symptom_key", "cf"])
            ed = st.data_editor(df, num_rows="dynamic", hide_index=True, key=f"rules{d['id']}", column_config={
                "id": None, "symptom_key": st.column_config.SelectboxColumn("Symptom", options=keys, required=True),
                "cf": st.column_config.NumberColumn("Certainty weight", min_value=.01, max_value=.99, step=.05, required=True)})
            if st.button("Save rules", key="sr", type="primary"):
                ks = [r["symptom_key"] for r in rows(ed)]
                if any(k is None for k in ks) or len(set(ks)) != len(ks): save_msg("Each row needs a unique symptom.")
                else: db.sync("rules", rows(ed), ["symptom_key", "cf"], {"disease_id": d["id"]}); save_msg(None)
    with tabs["Follow-up questions"]:
        st.caption("Yes/No questions asked after the symptoms. “If yes” adds certainty to the disease (0 to 0.95). "
                   "“If no” is evidence against it (0 to −0.95). The system asks at most 3, picking the most useful for the leading conditions.")
        names = [d["name"] for d in dxs]
        df = pd.DataFrame(db.q("SELECT q.id,d.name AS disease,q.question,q.cf_yes,q.cf_no FROM questions q JOIN diseases d ON d.id=q.disease_id ORDER BY d.name,q.id"),
                          columns=["id", "disease", "question", "cf_yes", "cf_no"])
        ed = st.data_editor(df, num_rows="dynamic", hide_index=True, key="qs", column_config={
            "id": None, "disease": st.column_config.SelectboxColumn("Disease", options=names, required=True),
            "question": st.column_config.TextColumn("Question", required=True, width="large"),
            "cf_yes": st.column_config.NumberColumn("If yes", min_value=0, max_value=.95, step=.05),
            "cf_no": st.column_config.NumberColumn("If no", min_value=-.95, max_value=0, step=.05)})
        if st.button("Save questions", key="sq", type="primary"):
            ids = {d["name"]: d["id"] for d in dxs}; rs = rows(ed)
            if any(not r["disease"] or not str(r["question"] or "").strip() for r in rs): save_msg("Every question needs a disease and text.")
            else:
                for r in rs:
                    r["disease_id"] = ids[r["disease"]]; r["question"] = r["question"].strip()
                    r["cf_yes"] = r["cf_yes"] if r["cf_yes"] == r["cf_yes"] and r["cf_yes"] is not None else 0
                    r["cf_no"] = r["cf_no"] if r["cf_no"] == r["cf_no"] and r["cf_no"] is not None else 0
                db.sync("questions", rs, ["disease_id", "question", "cf_yes", "cf_no"]); save_msg(None)
    with tabs["Diseases"]:
        st.caption("Advice items are separated by the | character. Days are the typical duration range.")
        df = pd.DataFrame(db.q("SELECT * FROM diseases ORDER BY name")); df["serious"] = df["serious"].astype(bool)
        ed = st.data_editor(df, num_rows="dynamic", hide_index=True, key="dx", column_config={
            "id": None, "name": st.column_config.TextColumn("Name", required=True),
            "min_days": st.column_config.NumberColumn("Min days", min_value=0), "max_days": st.column_config.NumberColumn("Max days", min_value=0),
            "serious": st.column_config.CheckboxColumn("Serious"),
            "risk_key": st.column_config.SelectboxColumn("Risk factor", options=[""] + db.RISK_KEYS),
            "risk_cf": st.column_config.NumberColumn("Risk weight", min_value=0, max_value=.9, step=.05),
            "advice": st.column_config.TextColumn("Advice")})
        if st.button("Save diseases", key="sd", type="primary"):
            rs = rows(ed); nm = [str(r["name"]).strip() for r in rs]
            if any(not n or n == "None" for n in nm) or len(set(nm)) != len(nm): save_msg("Names must be filled in and unique.")
            else:
                ok = lambda v, dflt: v if v is not None and v == v else dflt
                for r in rs:
                    r["serious"] = int(bool(r["serious"])); r["name"] = str(r["name"]).strip()
                    r["min_days"] = ok(r["min_days"], 0); r["max_days"] = ok(r["max_days"], 30)
                    r["risk_key"] = r["risk_key"] or ""; r["risk_cf"] = ok(r["risk_cf"], 0); r["advice"] = r["advice"] or ""
                db.sync("diseases", rs, ["name", "min_days", "max_days", "serious", "risk_key", "risk_cf", "advice"]); save_msg(None)
    with tabs["Symptoms"]:
        st.caption("Deleting a symptom also deletes the rules that use it.")
        ed = st.data_editor(pd.DataFrame(syms, columns=["id", "key", "label"]), num_rows="dynamic", hide_index=True, key="sy",
                            column_config={"id": None, "key": st.column_config.TextColumn("Key (a_b_c)", required=True),
                                           "label": st.column_config.TextColumn("Label", required=True)})
        if st.button("Save symptoms", key="ssy", type="primary"):
            rs = rows(ed); ks = [str(r["key"]) for r in rs]
            if not all(re.fullmatch(r"[a-z0-9_]+", k) for k in ks) or len(set(ks)) != len(ks): save_msg("Keys must be unique, lowercase letters, numbers or underscores.")
            elif any(not r["label"] for r in rs): save_msg("Every symptom needs a label.")
            else: db.sync("symptoms", rs, ["key", "label"]); save_msg(None)
    with tabs["Red flags"]:
        st.caption("Conditions use symptom_key:minimum severity (1 mild, 2 moderate, 3 severe), separated by commas. "
                   "Mode 'all' needs every condition; 'any' needs one.")
        df = pd.DataFrame(db.q("SELECT * FROM red_flags"), columns=["id", "name", "mode", "conditions", "active"]); df["active"] = df["active"].astype(bool)
        ed = st.data_editor(df, num_rows="dynamic", hide_index=True, key="rf", column_config={
            "id": None, "name": st.column_config.TextColumn("Warning", required=True),
            "mode": st.column_config.SelectboxColumn("Mode", options=["all", "any"], required=True),
            "conditions": st.column_config.TextColumn("Conditions", required=True), "active": st.column_config.CheckboxColumn("Active")})
        if st.button("Save red flags", key="sf", type="primary"):
            rs = rows(ed)
            try:
                for r in rs:
                    db.parse_conditions(r["conditions"], keys); r["active"] = int(bool(r["active"])); r["mode"] = r["mode"] or "all"
                db.sync("red_flags", rs, ["name", "mode", "conditions", "active"]); save_msg(None)
            except ValueError as e: save_msg(str(e))
    with tabs["Users"]:
        us = pd.DataFrame(db.q("SELECT id,username,name,role,created FROM users ORDER BY id"))
        ed = st.data_editor(us, hide_index=True, key="us", disabled=["id", "username", "name", "created"],
                            column_config={"id": None, "role": st.column_config.SelectboxColumn("Role", options=["patient", "admin"], required=True)})
        if st.button("Save roles", key="su", type="primary"):
            if "admin" not in set(ed["role"]): save_msg("At least one admin is required.")
            else:
                for r in rows(ed): db.x("UPDATE users SET role=? WHERE id=?", (r["role"], int(r["id"])))
                save_msg(None)

# ---------------- router ----------------
if not ss.user:
    auth_page(); st.stop()
pages = {"New symptom check": assess_page, "My history": history_page, "My account": account_page}
if ss.user["role"] == "admin": pages["Manage rules (admin)"] = admin_page
with st.sidebar:
    st.title("🩺 MediDiag"); st.write(f"Signed in as **{ss.user['name']}**")
    choice = st.radio("Go to", list(pages), label_visibility="collapsed")
    if st.button("Log out"):
        ss.user = None; reset_case(); st.rerun()
    st.caption("Prototype for ISP543. Not a substitute for a doctor. In an emergency call 999.")
pages[choice]()
