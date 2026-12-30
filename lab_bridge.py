"""جسر مطابقة التحاليل — Lab Crosswalk Bridge"""
import hashlib, os, re, sqlite3, unicodedata
from contextlib import closing
from datetime import datetime
import subprocess, sys
from importlib.util import find_spec

# عند الضغط على Run: ثبّت المكتبات الناقصة ثم شغّل البرنامج في المتصفح
if "streamlit" not in sys.modules:
    missing = [m for m in ("streamlit", "pandas", "openpyxl") if not find_spec(m)]
    if missing:
        print("Installing libraries, please wait ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
    cred = os.path.join(os.path.expanduser("~"), ".streamlit", "credentials.toml")
    if not os.path.exists(cred):  # يمنع سؤال البريد في أول تشغيل
        os.makedirs(os.path.dirname(cred), exist_ok=True)
        with open(cred, "w") as f:
            f.write('[general]\nemail = ""\n')
    me = os.path.abspath(__file__)
    sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", me, "--server.address", "localhost",
                              "--browser.gatherUsageStats", "false"], cwd=os.path.dirname(me)))

import pandas as pd
import streamlit as st

DB = "crosswalk.db"
TYPES = ["exact", "bundle", "partial", "manual_review"]
BADGE = {"approved": "✅ approved", "draft": "📝 draft", "deprecated": "⛔ deprecated",
         "manual_review": "⚠️ manual_review", "not_found": "❌ not_found"}
TABLE = {"الضمان": "insurance_tests", "HIS": "his_tests"}

def q(sql, args=()):
    with closing(sqlite3.connect(DB)) as c, c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, args).fetchall()]

def norm(s):
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    return re.sub(r"[^\w%#+]|_", "", re.sub("[أإآ]", "ا", s))

def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")

def log(action, entity, before="", after=""):
    q("INSERT INTO audit_logs(actor,action,entity,before,after,at) VALUES(?,?,?,?,?,?)",
      (st.session_state.get("user", "system"), action, entity, str(before), str(after), now()))

def pw_hash(p, salt):
    return hashlib.pbkdf2_hmac("sha256", p.encode(), salt, 200_000).hex()

def add_user(name, pw, role):
    salt = os.urandom(16)
    q("INSERT INTO users VALUES(?,?,?,?)", (name, salt, pw_hash(pw, salt), role))

# ---------- قاعدة البيانات والبيانات التجريبية ----------
# (كود الضمان, الاسم, فحوص HIS, النوع, الحالة, القسم / العينة)
SEED = """INS001|Complete Blood Count|H-CBC:CBC|exact|approved|أمراض الدم / EDTA
INS002|Fasting Blood Sugar|H-FBS:Glucose Fasting|exact|approved|الكيمياء / مصل
INS003|Glycated Hemoglobin|H-A1C:HbA1c|exact|approved|الكيمياء / EDTA
INS004|Lipid Profile|H-CHOL:Cholesterol,H-TG:Triglycerides,H-HDL:HDL,H-LDL:LDL|bundle|approved|الكيمياء / مصل
INS005|Liver Function Test|H-ALT:ALT (GPT),H-AST:AST (GOT),H-ALP:ALP,H-TSB:Total Bilirubin|bundle|approved|الكيمياء / مصل
INS006|Renal Function Test|H-UREA:Urea,H-CREA:Creatinine|bundle|approved|الكيمياء / مصل
INS007|Thyroid Stimulating Hormone|H-TSH:TSH|exact|approved|الهرمونات / مصل
INS008|C-Reactive Protein|H-CRP:CRP|exact|approved|المصليات / مصل
INS009|Erythrocyte Sedimentation Rate|H-ESR:ESR|exact|approved|أمراض الدم / سترات
INS010|General Urine Examination|H-GUE:Urinalysis|exact|approved|الإدرار / إدرار
INS011|Serum Uric Acid|H-UA:Uric Acid|exact|approved|الكيمياء / مصل
INS012|Prothrombin Time|H-PT:PT / INR|exact|draft|التخثر / سترات
INS013|Vitamin D|H-VITD:25-OH Vitamin D|exact|draft|الهرمونات / مصل
INS014|Serum Calcium|H-CA:Calcium Total|exact|approved|الكيمياء / مصل
INS015|Hepatitis B Surface Antigen|H-HBS:HBsAg|exact|approved|الفيروسات / مصل
INS016|Cardiac Troponin|H-TROP:Troponin I|partial|draft|الكيمياء / مصل
INS017|Electrolytes|H-NA:Sodium,H-K:Potassium|manual_review|draft|الكيمياء / مصل"""

@st.cache_resource
def init():
    for t in ("users(username TEXT PRIMARY KEY,salt BLOB,pw TEXT,role TEXT)",
              "insurance_tests(code TEXT PRIMARY KEY,name TEXT,norm TEXT,section TEXT)",
              "his_tests(code TEXT PRIMARY KEY,name TEXT,norm TEXT,section TEXT)",
              "test_mappings(id INTEGER PRIMARY KEY,ins_code TEXT,his_codes TEXT,match_type TEXT,status TEXT,notes TEXT,approved_by TEXT,approved_at TEXT)",
              "test_aliases(system TEXT,code TEXT,alias_norm TEXT)",
              "audit_logs(id INTEGER PRIMARY KEY,actor TEXT,action TEXT,entity TEXT,before TEXT,after TEXT,at TEXT)"):
        q("CREATE TABLE IF NOT EXISTS " + t)
    for t in TABLE.values():
        q(f"CREATE INDEX IF NOT EXISTS ix_{t} ON {t}(norm)")
    if q("SELECT 1 FROM users LIMIT 1"):
        return
    for u, r in (("accountant", "accountant"), ("lab", "lab_reviewer"), ("admin", "admin")):
        add_user(u, "demo123", r)
    for line in SEED.splitlines():
        code, name, his, typ, status, sec = line.split("|")
        q("INSERT INTO insurance_tests VALUES(?,?,?,?)", (code, name, norm(name), sec))
        codes = []
        for item in his.split(","):
            hc, hn = item.split(":")
            codes.append(hc)
            q("INSERT INTO his_tests VALUES(?,?,?,?)", (hc, hn, norm(hn), sec))
        ok = status == "approved"
        q("INSERT INTO test_mappings(ins_code,his_codes,match_type,status,notes,approved_by,approved_at) VALUES(?,?,?,?,?,?,?)",
          (code, ",".join(codes), typ, status, sec, "بيانات تجريبية" if ok else "", now() if ok else ""))
    for a, c in (("CBC", "INS001"), ("FBS", "INS002"), ("HbA1c", "INS003"), ("LFT", "INS005"), ("CRP", "INS008")):
        q("INSERT INTO test_aliases VALUES('الضمان',?,?)", (c, norm(a)))

# ---------- المطابقة: تطابق تام فقط، بلا ترجمة أو تخمين ----------
def lookup(text, source):
    target = "HIS" if source == "الضمان" else "الضمان"
    row = {"المدخل": text, "الكود المقابل": "", "الاسم المقابل": "", "القسم/العينة": "", "النوع": "", "state": "not_found"}
    found = q(f"SELECT code FROM {TABLE[source]} WHERE norm=? OR lower(code)=lower(?) "
              "UNION SELECT code FROM test_aliases WHERE system=? AND alias_norm=?",
              (norm(text), text, source, norm(text)))
    if len(found) != 1:
        row["state"] = "manual_review" if found else "not_found"
        return row
    code = found[0]["code"]
    maps = q("SELECT * FROM test_mappings WHERE status!='deprecated'")
    hits = [m for m in maps if (m["ins_code"] == code if source == "الضمان" else code in m["his_codes"].split(","))]
    pick = [m for m in hits if m["status"] == "approved"] or hits
    if not pick:
        return row
    m = pick[0]
    codes = m["his_codes"].split(",") if target == "HIS" else [m["ins_code"]]
    tests = [t for c in codes for t in q(f"SELECT * FROM {TABLE[target]} WHERE code=?", (c,))]
    # تعدد الروابط، أو عنصر واحد من حزمة، يحتاج مراجعة بشرية
    part_of_bundle = source == "HIS" and "," in m["his_codes"]
    review = len(pick) > 1 or m["match_type"] == "manual_review" or part_of_bundle
    row.update({"الكود المقابل": " + ".join(codes), "الاسم المقابل": " + ".join(t["name"] for t in tests),
                "القسم/العينة": m["notes"], "النوع": m["match_type"],
                "state": "manual_review" if review else m["status"]})
    return row

# ---------- الشاشات ----------
def bulk_page():
    st.subheader("التحويل الجماعي")
    way = st.radio("الاتجاه", ["الضمان ← HIS", "HIS ← الضمان"], horizontal=True,
                   captions=["المدخل من الضمان", "المدخل من HIS"])
    source = "الضمان" if way == "الضمان ← HIS" else "HIS"
    example = {"الضمان": "CBC\nLipid Profile\nVitamin D\nElectrolytes\nVitamin B12",
               "HIS": "CBC\nTSH\nALT (GPT)\nHbA1c\nFerritin"}[source]
    st.button("إدراج مثال تجريبي", on_click=lambda: st.session_state.update(inp=example))
    text = st.text_area("تحليل واحد في كل سطر (Ctrl+Enter للتحويل)", key="inp", height=170)
    rows = [lookup(x.strip(), source) for x in text.splitlines() if x.strip()]
    if not rows:
        return
    df = pd.DataFrame(rows)
    ok = df[df.state == "approved"].drop(columns="state")
    a, b, c = st.columns(3)
    a.metric("الإجمالي", len(df)); b.metric("معتمد", len(ok)); c.metric("يحتاج متابعة", len(df) - len(ok))
    st.dataframe(df.assign(الحالة=df.state.map(BADGE)).drop(columns="state"), hide_index=True)
    if len(ok):
        st.caption("نسخ المعتمدة فقط: استخدم أيقونة النسخ أعلى المربع")
        st.code(ok.to_csv(sep="\t", index=False), language=None)
        st.download_button("تصدير CSV (المعتمدة فقط)", ok.to_csv(index=False).encode("utf-8-sig"), "approved.csv")
    bad = df[df.state != "approved"]["المدخل"].tolist()
    if bad and st.button("إبلاغ المختبر عن غير المطابقة"):
        log("report_unmatched", source, after=bad)
        st.success("وصل البلاغ إلى المختبر")

def set_mapping(m, status, typ=None):
    typ = typ or m["match_type"]
    ok = status == "approved"
    q("UPDATE test_mappings SET status=?,match_type=?,approved_by=?,approved_at=? WHERE id=?",
      (status, typ, st.session_state.user if ok else "", now() if ok else "", m["id"]))
    log(status, f"mapping:{m['id']}", m, {"status": status, "match_type": typ})
    st.rerun()

def lab_page():
    st.subheader("لوحة اعتماد المختبر")
    maps = q("SELECT * FROM test_mappings ORDER BY id")
    a, b, c = st.columns(3)
    fs = a.selectbox("الحالة", ["الكل", "draft", "approved", "deprecated"])
    ft = b.selectbox("نوع المطابقة", ["الكل"] + TYPES)
    find = c.text_input("بحث")
    names = {t["code"]: t["name"] for tb in TABLE.values() for t in q(f"SELECT * FROM {tb}")}
    view = [{**m, "الضمان": names.get(m["ins_code"]), "HIS": " + ".join(names.get(x, x) for x in m["his_codes"].split(","))} for m in maps]
    view = [m for m in view if fs in ("الكل", m["status"]) and ft in ("الكل", m["match_type"])
            and find.lower() in " ".join(map(str, m.values())).lower()]
    st.dataframe(pd.DataFrame(view), hide_index=True)
    sel = st.selectbox("اختر رابطاً (0 = رابط جديد)", [0] + [m["id"] for m in view])
    m = next((x for x in maps if x["id"] == sel), None)
    if m:
        a, b, c = st.columns(3)
        if a.button("✅ اعتماد", disabled=m["match_type"] == "manual_review"):
            set_mapping(m, "approved")
        if b.button("⚠️ مراجعة يدوية"):
            set_mapping(m, "draft", "manual_review")
        if c.button("⛔ رفض / إيقاف"):
            set_mapping(m, "deprecated")
    ins = [t["code"] for t in q("SELECT code FROM insurance_tests")]
    his = [t["code"] for t in q("SELECT code FROM his_tests")]
    label = lambda x: f"{x} — {names[x]}"
    with st.form(f"f{sel}"):
        i = st.selectbox("فحص الضمان", ins, ins.index(m["ins_code"]) if m else 0, format_func=label)
        h = st.multiselect("فحوص HIS", his, [x for x in m["his_codes"].split(",") if x in his] if m else [], format_func=label)
        t = st.selectbox("النوع", TYPES, TYPES.index(m["match_type"]) if m else 0)
        n = st.text_input("ملاحظات المختبر (القسم / العينة / الوحدة)", m["notes"] if m else "")
        if st.form_submit_button("حفظ كمسودة"):
            if not h:
                st.error("اختر فحصاً واحداً على الأقل من HIS")
                return
            vals = (i, ",".join(h), t, n)
            if m:
                q("UPDATE test_mappings SET ins_code=?,his_codes=?,match_type=?,notes=?,status='draft',approved_by='',approved_at='' WHERE id=?", vals + (sel,))
            else:
                q("INSERT INTO test_mappings(ins_code,his_codes,match_type,notes,status,approved_by,approved_at) VALUES(?,?,?,?,'draft','','')", vals)
            log("save_draft", f"mapping:{sel or 'new'}", m or "", vals)
            st.rerun()
    st.markdown("**بلاغات المحاسبين**")
    st.dataframe(pd.DataFrame(q("SELECT actor,entity,after,at FROM audit_logs WHERE action='report_unmatched' ORDER BY id DESC")), hide_index=True)

def admin_page():
    imp, users, audit = st.tabs(["استيراد القوائم", "المستخدمون", "سجل التدقيق"])
    with imp:
        kind = st.radio("القائمة", list(TABLE), horizontal=True)
        f = st.file_uploader("ملف CSV أو Excel بالأعمدة: code, name, section", ["csv", "xlsx"])
        if f:
            new = (pd.read_csv if f.name.endswith(".csv") else pd.read_excel)(f, dtype=str).fillna("")
            if not {"code", "name", "section"} <= set(new.columns) or new.code.duplicated().any():
                st.error("تأكد من الأعمدة code, name, section وعدم تكرار الأكواد")
            else:
                old = {r["code"]: r for r in q(f"SELECT * FROM {TABLE[kind]}")}
                new["الفرق"] = ["جديد" if r.code not in old else "تغير الاسم" if r["name"] != old[r.code]["name"] else "بلا تغيير في الاسم" for _, r in new.iterrows()]
                st.dataframe(new, hide_index=True)
                st.caption(f"غير موجودة في الملف (لن تُحذف): {', '.join(set(old) - set(new.code)) or 'لا يوجد'}")
                if st.button("حفظ الاستيراد"):
                    for _, r in new.iterrows():
                        q(f"INSERT OR REPLACE INTO {TABLE[kind]} VALUES(?,?,?,?)", (r.code, r["name"], norm(r["name"]), r.section))
                        if r["الفرق"] == "تغير الاسم":  # تغير الاسم يلغي اعتماد الرابط
                            col = "ins_code" if kind == "الضمان" else "his_codes"
                            q(f"UPDATE test_mappings SET status='draft',approved_by='',approved_at='' WHERE status='approved' AND ','||{col}||',' LIKE ?", (f"%,{r.code},%",))
                            log("name_changed", r.code, old[r.code]["name"], r["name"])
                    log("import", kind, len(old), len(new))
                    st.success("تم الحفظ")
    with users:
        st.dataframe(pd.DataFrame(q("SELECT username,role FROM users")), hide_index=True)
        with st.form("new_user", clear_on_submit=True):
            u = st.text_input("اسم المستخدم")
            p = st.text_input("كلمة المرور (8 أحرف على الأقل)", type="password")
            r = st.selectbox("الدور", ["accountant", "lab_reviewer", "admin"])
            if st.form_submit_button("إضافة / تغيير كلمة المرور"):
                if not u or len(p) < 8:
                    st.error("اسم فارغ أو كلمة مرور قصيرة")
                else:
                    q("DELETE FROM users WHERE username=?", (u,)); add_user(u, p, r); log("save_user", u, after=r); st.rerun()
    with audit:
        st.dataframe(pd.DataFrame(q("SELECT * FROM audit_logs ORDER BY id DESC")), hide_index=True)

st.set_page_config("جسر مطابقة التحاليل", "🧪", layout="wide")
st.markdown("""<style>.stApp{direction:rtl;text-align:right}textarea,code,pre{direction:ltr;text-align:left}
h1{color:#0f6b6e;border-bottom:4px solid #0f6b6e}</style>""", unsafe_allow_html=True)
init()
st.title("🧪 جسر مطابقة التحاليل")
if "user" not in st.session_state:
    with st.form("login"):
        u = st.text_input("اسم المستخدم")
        p = st.text_input("كلمة المرور", type="password")
        if st.form_submit_button("دخول"):
            r = q("SELECT * FROM users WHERE username=?", (u,))
            if r and pw_hash(p, r[0]["salt"]) == r[0]["pw"]:
                st.session_state.update(user=u, role=r[0]["role"])
                st.rerun()
            st.error("اسم المستخدم أو كلمة المرور غير صحيحة")
else:
    st.sidebar.write(f"👤 {st.session_state.user} ({st.session_state.role})")
    if st.sidebar.button("تسجيل الخروج"):
        st.session_state.clear()
        st.rerun()
    {"accountant": bulk_page, "lab_reviewer": lab_page, "admin": admin_page}[st.session_state.role]()
