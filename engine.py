"""Inference engine: MYCIN-style certainty factors, follow-up question selection, validation, triage."""
import db

SEV_FACTOR = {1: .6, 2: .85, 3: 1.0}
SEV_NAME = {1: "mild", 2: "moderate", 3: "severe"}
MAX_SYMPTOMS = 8

def combine(a, b):
    """MYCIN certainty-factor combination; negative values are evidence against."""
    if a >= 0 and b >= 0: return a + b * (1 - a)
    if a <= 0 and b <= 0: return a + b * (1 + a)
    return (a + b) / (1 - min(abs(a), abs(b)))

def load_kb():
    symptoms = {r["key"]: r["label"] for r in db.q("SELECT key,label FROM symptoms ORDER BY label")}
    dxs = db.q("SELECT * FROM diseases")
    rules = db.q("SELECT disease_id,symptom_key,cf FROM rules")
    for d in dxs:
        d["rules"] = {r["symptom_key"]: r["cf"] for r in rules if r["disease_id"] == d["id"]}
    flags = []
    for f in db.q("SELECT * FROM red_flags WHERE active=1"):
        try:
            f["conds"] = db.parse_conditions(f["conditions"], symptoms)
            flags.append(f)
        except ValueError:
            pass  # skip malformed flags rather than crash a patient's assessment
    return {"symptoms": symptoms, "dx": dxs, "flags": flags, "questions": db.q("SELECT * FROM questions")}

def validate_profile(age, sex, risks, n_sym):
    """Returns (errors, warnings). Errors block the assessment; warnings are shown as advice."""
    errors, warnings = [], []
    if risks.get("pregnant"):
        if sex != "Female": errors.append("“Pregnant” can only be selected for female patients.")
        if not 12 <= age <= 55: errors.append(f"“Pregnant” is not realistic at age {age}. Please check the age or untick it.")
    if risks.get("smoker") and age < 10:
        errors.append(f"“Smoker” is not realistic at age {age}. Please check the age or untick it.")
    if n_sym > MAX_SYMPTOMS:
        errors.append(f"You selected {n_sym} symptoms. Please keep the {MAX_SYMPTOMS} that bother you most.")
    if age < 2:
        warnings.append("For babies under 2, please see a paediatrician for any fever or illness. This tool is not designed for infants.")
    elif age < 5:
        warnings.append("Children under 5 can get worse quickly. If you are answering for a child, answer on their behalf and see a doctor if unsure.")
    elif age >= 65:
        warnings.append("People aged 65 and over are at higher risk, so this check will be more cautious about urgency.")
    return errors, warnings

def infer(kb, sym, dur_days, risks, answers=None, top=4):
    answers, out = answers or {}, []
    for d in kb["dx"]:
        cf, fired = 0.0, []
        for k, w in d["rules"].items():
            if k in sym:
                cf = combine(cf, w * SEV_FACTOR[sym[k]])
                fired.append(f"{kb['symptoms'][k]} ({SEV_NAME[sym[k]]}, rule weight {w:.2f})")
        if not fired:
            continue
        if d["min_days"] <= dur_days <= d["max_days"]:
            cf = combine(cf, .12); fired.append("duration fits the typical course (+0.12)")
        if d["risk_key"] and risks.get(d["risk_key"]):
            cf = combine(cf, d["risk_cf"]); fired.append(f"risk factor: {d['risk_key']} (+{d['risk_cf']:.2f})")
        for q in kb["questions"]:
            a = answers.get(q["id"])
            if q["disease_id"] != d["id"] or a not in ("Yes", "No"):
                continue
            w = q["cf_yes"] if a == "Yes" else q["cf_no"]
            if w:
                cf = combine(cf, w); fired.append(f"follow-up “{q['question']}” answered {a.lower()} ({w:+.2f})")
        cf = min(cf, .95)
        if cf <= .02:
            continue  # ruled out by the follow-up answers
        out.append({"id": d["id"], "name": d["name"], "cf": cf, "fired": fired, "serious": d["serious"],
                    "advice": [a.strip() for a in (d["advice"] or "").split("|") if a.strip()]})
    return sorted(out, key=lambda r: -r["cf"])[:top]

def pick_questions(kb, sym, dur_days, risks, n=3):
    """Choose up to n follow-up questions, taking the most informative one from each leading candidate in turn."""
    cands = infer(kb, sym, dur_days, risks, top=4)
    names = {c["id"]: c["name"] for c in cands}
    pools = [sorted([q for q in kb["questions"] if q["disease_id"] == c["id"]],
                    key=lambda q: -max(abs(q["cf_yes"]), abs(q["cf_no"]))) for c in cands]
    picked = []
    while len(picked) < n and any(pools):
        for p in pools:
            if p and len(picked) < n:
                q = p.pop(0); picked.append({**q, "disease": names[q["disease_id"]]})
    return picked

def triage(kb, sym, age, risks, res, dur_days):
    hits = []
    for f in kb["flags"]:
        tests = [sym.get(k, 0) >= lvl for k, lvl in f["conds"]]
        if (all(tests) if f["mode"] == "all" else any(tests)):
            hits.append(f["name"])
    if hits:
        return {"level": "red", "title": "High risk: seek immediate medical attention",
                "msg": "Go to the nearest emergency department or call 999 now. Do not drive yourself.", "flags": hits}
    high_risk = age >= 65 or age < 5 or risks.get("chronic") or risks.get("pregnant")
    soon = (any(r["serious"] and r["cf"] >= .45 for r in res) or sym.get("fever", 0) >= 3
            or (age < 2 and sym.get("fever"))
            or (high_risk and (sym.get("fever", 0) >= 2 or sym.get("sob") or sym.get("vomit", 0) >= 2))
            or (dur_days > 7 and sym.get("fever")))
    if soon:
        return {"level": "amber", "title": "See a doctor within 24 hours",
                "msg": "Your symptoms or profile suggest you should be examined soon, though no emergency warning signs were found.", "flags": []}
    return {"level": "green", "title": "Low urgency: self-care is reasonable",
            "msg": "No red-flag combinations found. Monitor your symptoms and see a doctor if they worsen or last over a week.", "flags": []}
