"""SQLite storage: users, knowledge base (symptoms, diseases, rules, red flags), assessments."""
import hashlib, hmac, os, re, secrets, sqlite3
from contextlib import closing

DB_PATH = os.environ.get("MEDIDIAG_DB", "medidiag.db")
RISK_KEYS = ["chronic", "pregnant", "smoker", "mosquito"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  salt TEXT NOT NULL, pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'patient',
  created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS symptoms(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, label TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS diseases(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, min_days REAL NOT NULL DEFAULT 0,
  max_days REAL NOT NULL DEFAULT 30, serious INTEGER NOT NULL DEFAULT 0,
  risk_key TEXT DEFAULT '', risk_cf REAL DEFAULT 0, advice TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS rules(
  id INTEGER PRIMARY KEY, disease_id INTEGER NOT NULL REFERENCES diseases(id) ON DELETE CASCADE,
  symptom_key TEXT NOT NULL REFERENCES symptoms(key) ON DELETE CASCADE ON UPDATE CASCADE,
  cf REAL NOT NULL, UNIQUE(disease_id, symptom_key));
CREATE TABLE IF NOT EXISTS red_flags(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'all',
  conditions TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS questions(
  id INTEGER PRIMARY KEY, disease_id INTEGER NOT NULL REFERENCES diseases(id) ON DELETE CASCADE,
  question TEXT NOT NULL, cf_yes REAL NOT NULL DEFAULT 0, cf_no REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS assessments(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created TEXT DEFAULT CURRENT_TIMESTAMP, urgency TEXT, top_condition TEXT, summary TEXT);
"""

def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def q(sql, args=()):
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]

def x(sql, args=()):
    with closing(conn()) as c, c:
        return c.execute(sql, args).lastrowid

def _py(v):
    if hasattr(v, "item"):
        v = v.item()
    return None if isinstance(v, float) and v != v else v

def sync(table, rows, cols, fixed=None):
    """Make `table` match `rows` (list of dicts; 'id' missing/NaN = new row). `fixed` scopes the table
    to a parent (e.g. {'disease_id': 3}); rows outside the scope are untouched."""
    fixed = fixed or {}
    where = " AND ".join(f"{k}=?" for k in fixed) or "1=1"
    with closing(conn()) as c, c:
        old = {r[0] for r in c.execute(f"SELECT id FROM {table} WHERE {where}", list(fixed.values()))}
        keep, allc = set(), list(cols) + list(fixed)
        for r in rows:
            vals = [_py(r.get(k)) for k in cols] + list(fixed.values())
            rid = _py(r.get("id"))
            if rid is None:
                c.execute(f"INSERT INTO {table}({','.join(allc)}) VALUES({','.join('?' * len(allc))})", vals)
            else:
                keep.add(int(rid))
                c.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in allc)} WHERE id=?", vals + [int(rid)])
        for i in old - keep:
            c.execute(f"DELETE FROM {table} WHERE id=?", (i,))

# ---------- authentication ----------
def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()

def register(username, name, pw, pw2):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,30}", username):
        return "Username must be 3–30 characters: letters, numbers or underscore."
    if not name.strip():
        return "Enter your full name."
    if len(pw) < 8 or not re.search(r"\d", pw) or not re.search(r"[A-Za-z]", pw):
        return "Password must be at least 8 characters and include a letter and a number."
    if pw != pw2:
        return "Passwords do not match."
    salt = secrets.token_hex(16)
    role = "admin" if not q("SELECT 1 FROM users LIMIT 1") else "patient"  # first account becomes admin
    try:
        x("INSERT INTO users(username,name,salt,pw_hash,role) VALUES(?,?,?,?,?)",
          (username, name.strip(), salt, _hash(pw, salt), role))
    except sqlite3.IntegrityError:
        return "That username is already taken."
    return None

def login(username, pw):
    rows = q("SELECT * FROM users WHERE username=?", (username.strip().lower(),))
    if rows and hmac.compare_digest(_hash(pw, rows[0]["salt"]), rows[0]["pw_hash"]):
        u = rows[0]
        return {"id": u["id"], "username": u["username"], "name": u["name"], "role": u["role"]}
    return None

def change_password(uid, old, new):
    u = q("SELECT * FROM users WHERE id=?", (uid,))[0]
    if not hmac.compare_digest(_hash(old, u["salt"]), u["pw_hash"]):
        return "Current password is incorrect."
    if len(new) < 8 or not re.search(r"\d", new) or not re.search(r"[A-Za-z]", new):
        return "New password must be at least 8 characters with a letter and a number."
    salt = secrets.token_hex(16)
    x("UPDATE users SET salt=?, pw_hash=? WHERE id=?", (salt, _hash(new, salt), uid))
    return None

# ---------- red-flag condition text, e.g. "chest_pain:1, sob:1" ----------
def parse_conditions(text, valid_keys):
    out = []
    for part in str(text or "").split(","):
        if not part.strip():
            continue
        k, _, lvl = part.strip().partition(":")
        k, lvl = k.strip(), (lvl.strip() or "1")
        if k not in valid_keys or lvl not in ("1", "2", "3"):
            raise ValueError(f"Bad condition '{part.strip()}'. Use symptom_key:severity (1–3).")
        out.append((k, int(lvl)))
    if not out:
        raise ValueError("A red flag needs at least one condition.")
    return out

# ---------- seed knowledge base ----------
SYMS = [("fever","Fever"),("cough","Cough"),("sore_throat","Sore throat"),("runny_nose","Runny or blocked nose"),
 ("sneeze","Sneezing"),("headache","Headache"),("body_ache","Body aches"),("joint_pain","Joint pain"),
 ("fatigue","Unusual tiredness"),("nausea","Nausea"),("vomit","Vomiting"),("diarrhea","Diarrhoea"),
 ("abd_pain","Abdominal pain"),("sob","Shortness of breath"),("chest_pain","Chest pain"),("rash","Skin rash"),
 ("eye_pain","Pain behind the eyes"),("burn_urine","Burning when urinating"),("freq_urine","Frequent urination"),
 ("light_sens","Sensitivity to light"),("loss_smell","Loss of smell or taste"),("stiff_neck","Stiff neck"),
 ("confusion","Confusion or drowsiness")]
D = "|"
DX = [
 ("Common cold",2,10,0,"",0,{"runny_nose":.5,"sneeze":.4,"sore_throat":.4,"cough":.3,"fever":.1},
  D.join(["Rest and drink plenty of fluids.","Use saline rinses or throat lozenges.","See a doctor if symptoms last over 10 days."])),
 ("Influenza",2,7,0,"",0,{"fever":.45,"body_ache":.45,"fatigue":.35,"headache":.3,"cough":.3,"sore_throat":.2},
  D.join(["Rest, stay hydrated and avoid contact with others.","Paracetamol can ease fever and aches.","See a doctor if elderly, pregnant or chronically ill."])),
 ("COVID-19",3,14,0,"",0,{"loss_smell":.6,"cough":.35,"fever":.3,"fatigue":.3,"sore_throat":.25,"body_ache":.25,"sob":.2},
  D.join(["Take a COVID-19 self-test and isolate if positive.","Wear a mask around others.","Seek care if breathing becomes difficult."])),
 ("Dengue fever",2,7,1,"mosquito",.25,{"fever":.5,"eye_pain":.5,"joint_pain":.45,"rash":.4,"body_ache":.35,"headache":.3,"nausea":.2,"fatigue":.2},
  D.join(["Get a full blood count at a clinic within 24 hours.","Drink plenty of fluids; avoid aspirin and ibuprofen.","Return urgently for bleeding, severe stomach pain or persistent vomiting."])),
 ("Gastroenteritis",1,5,0,"",0,{"diarrhea":.6,"vomit":.5,"nausea":.4,"abd_pain":.4,"fever":.15},
  D.join(["Sip oral rehydration solution often.","Eat bland foods once vomiting settles.","See a doctor if you cannot keep fluids down or see blood in stool."])),
 ("Migraine",.2,3,0,"",0,{"headache":.5,"light_sens":.55,"nausea":.35},
  D.join(["Rest in a dark, quiet room.","Note triggers such as sleep, stress or food.","See a doctor if migraines are frequent or new."])),
 ("Tension headache",.2,7,0,"",0,{"headache":.55,"fatigue":.15,"body_ache":.15},
  D.join(["Rest, hydrate and reduce screen time.","Try gentle neck and shoulder stretches.","See a doctor if headaches become frequent."])),
 ("Allergic rhinitis",7,90,0,"",0,{"sneeze":.5,"runny_nose":.45,"cough":.15},
  D.join(["Avoid known triggers such as dust and pollen.","An antihistamine from a pharmacy may help.","See a doctor if symptoms last for weeks."])),
 ("Urinary tract infection",1,7,1,"",0,{"burn_urine":.65,"freq_urine":.5,"abd_pain":.25,"fever":.15},
  D.join(["Drink plenty of water.","Visit a clinic for a urine test; antibiotics may be needed.","Seek care urgently if fever comes with back pain."])),
 ("Pneumonia",3,21,1,"",0,{"sob":.5,"cough":.4,"fever":.35,"chest_pain":.25,"fatigue":.2},
  D.join(["See a doctor within 24 hours for a chest examination.","Rest and keep hydrated.","Go to the emergency department if breathing worsens."])),
]
FLAGS = [("Chest pain with breathing difficulty","all","chest_pain:1, sob:1"),
 ("Severe chest pain","all","chest_pain:3"),("Severe shortness of breath","all","sob:3"),
 ("Confusion or unusual drowsiness","all","confusion:1"),
 ("Fever with stiff neck (possible meningitis)","all","fever:1, stiff_neck:1"),
 ("Fever with severe abdominal pain (possible dengue warning sign)","all","fever:1, abd_pain:3"),
 ("Fever with severe, repeated vomiting (possible dengue warning sign)","all","fever:1, vomit:3")]

# (disease, follow-up question, certainty added if YES, certainty added if NO (negative = evidence against))
QS = [
 ("Common cold","Did your symptoms start gradually over a day or two?",.25,-.15),
 ("Common cold","Is your fever low or absent (below 38 °C)?",.2,-.2),
 ("Influenza","Did the fever and body aches start suddenly, within a few hours?",.35,-.2),
 ("Influenza","Has someone around you recently had flu-like symptoms?",.2,-.05),
 ("COVID-19","Have you been in close contact with a confirmed COVID-19 case in the last 14 days?",.35,-.05),
 ("COVID-19","Have you taken a COVID-19 self-test that came back positive?",.7,-.2),
 ("Dengue fever","Has your fever been 39 °C or higher for 2 days or more?",.3,-.2),
 ("Dengue fever","Do you have bleeding gums, nosebleeds or easy bruising?",.4,-.05),
 ("Gastroenteritis","Did you eat something unusual or outside food in the last 48 hours?",.25,-.1),
 ("Gastroenteritis","Is anyone you ate with also sick?",.3,0),
 ("Migraine","Is the pain throbbing and mainly on one side of your head?",.35,-.2),
 ("Migraine","Have you had similar headaches before?",.2,-.05),
 ("Tension headache","Does it feel like a tight band or pressure around your head?",.35,-.2),
 ("Allergic rhinitis","Are your eyes itchy or watery?",.35,-.1),
 ("Allergic rhinitis","Do symptoms get worse around dust, pets or pollen?",.35,-.1),
 ("Urinary tract infection","Is your urine cloudy, dark or foul-smelling?",.35,-.15),
 ("Urinary tract infection","Do you feel a constant urge to urinate even when your bladder is almost empty?",.3,-.1),
 ("Pneumonia","Are you coughing up yellow, green or blood-stained phlegm?",.35,-.15),
 ("Pneumonia","Do you feel breathless even when resting?",.3,-.1),
]

def init():
    with closing(conn()) as c, c:
        had_q = c.execute("SELECT 1 FROM sqlite_master WHERE name='questions'").fetchone()
        c.executescript(SCHEMA)
        if not c.execute("SELECT 1 FROM symptoms").fetchone():
            c.executemany("INSERT INTO symptoms(key,label) VALUES(?,?)", SYMS)
            for n, lo, hi, s, rk, rcf, rules, adv in DX:
                did = c.execute("INSERT INTO diseases(name,min_days,max_days,serious,risk_key,risk_cf,advice) VALUES(?,?,?,?,?,?,?)",
                                (n, lo, hi, s, rk, rcf, adv)).lastrowid
                c.executemany("INSERT INTO rules(disease_id,symptom_key,cf) VALUES(?,?,?)", [(did, k, v) for k, v in rules.items()])
            c.executemany("INSERT INTO red_flags(name,mode,conditions) VALUES(?,?,?)", FLAGS)
        if not had_q:
            for n, text, y, no in QS:
                r = c.execute("SELECT id FROM diseases WHERE name=?", (n,)).fetchone()
                if r:
                    c.execute("INSERT INTO questions(disease_id,question,cf_yes,cf_no) VALUES(?,?,?,?)", (r[0], text, y, no))
