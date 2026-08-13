import sqlite3
from pathlib import Path
from datetime import datetime

DB = Path(__file__).resolve().parent / "hospilot.db"

conn = sqlite3.connect(DB)
cur = conn.cursor()

cur.executescript("""
DROP TABLE IF EXISTS beds;
DROP TABLE IF EXISTS staff_roster;
DROP TABLE IF EXISTS departments;
DROP TABLE IF EXISTS ipd_admissions;
DROP TABLE IF EXISTS supplies;
DROP TABLE IF EXISTS daily_collections;

CREATE TABLE beds (
    id TEXT PRIMARY KEY, branch_id TEXT, ward TEXT, bed_number TEXT,
    room_type TEXT, status TEXT NOT NULL, is_active INTEGER NOT NULL,
    synced_at TEXT, ventilation TEXT, room_sharing TEXT, proximity INTEGER,
    floor INTEGER, wing TEXT, natural_light INTEGER, noise_level TEXT, features TEXT
);

CREATE TABLE staff_roster (
    id TEXT PRIMARY KEY, area TEXT, area_label TEXT, role TEXT, shift TEXT,
    headcount INTEGER DEFAULT 0, assigned_load INTEGER DEFAULT 0,
    load_per_staff INTEGER DEFAULT 1, branch_id TEXT, synced_at TEXT
);

CREATE TABLE departments (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT, synced_at TEXT,
    capacity INTEGER, target_occupancy_pct INTEGER
);

CREATE TABLE ipd_admissions (
    id TEXT PRIMARY KEY, patient_token TEXT, bed_id TEXT, department_id TEXT,
    admitted_at TEXT, expected_discharge_at TEXT, status TEXT,
    synced_at TEXT, discharge_ready INTEGER, discharge_blocked_reason TEXT,
    transfer_pending INTEGER NOT NULL
);

CREATE TABLE supplies (
    id TEXT PRIMARY KEY, item_code TEXT, item_name TEXT, category TEXT,
    current_stock REAL, min_stock REAL, unit TEXT, unit_cost REAL,
    last_ordered_at TEXT, last_received_at TEXT, synced_at TEXT
);

CREATE TABLE daily_collections (
    id TEXT PRIMARY KEY, org_id TEXT, collection_date TEXT NOT NULL,
    cash_total REAL DEFAULT 0, upi_total REAL DEFAULT 0, card_total REAL DEFAULT 0,
    bank_transfer_total REAL DEFAULT 0, cheque_total REAL DEFAULT 0,
    total_collection REAL DEFAULT 0, invoice_count INTEGER DEFAULT 0,
    payment_count INTEGER DEFAULT 0, is_reconciled INTEGER DEFAULT 0,
    reconciled_by TEXT, reconciled_at TEXT, variance REAL DEFAULT 0,
    created_at TEXT, updated_at TEXT, synced_at TEXT
);
""")

# Seed bed counts matching the supplied example Q&A: 22 available, 40 occupied,
# 35 reserved, 4 dirty = 101 active beds.
counts = {
    "Cardiology": {"Available":2,"Occupied":2,"Reserved":4,"Dirty":0},
    "Emergency": {"Available":4,"Occupied":3,"Reserved":6,"Dirty":0},
    "General Ward": {"Available":4,"Occupied":6,"Reserved":9,"Dirty":0},
    "ICU": {"Available":6,"Occupied":17,"Reserved":3,"Dirty":4},
    "Orthopedics": {"Available":1,"Occupied":1,"Reserved":6,"Dirty":0},
    "Pediatrics": {"Available":2,"Occupied":2,"Reserved":4,"Dirty":0},
    "Private Ward": {"Available":2,"Occupied":4,"Reserved":2,"Dirty":0},
    "Semi-Private Ward": {"Available":1,"Occupied":5,"Reserved":1,"Dirty":0},
}
i = 1
for ward, statuses in counts.items():
    for status, n in statuses.items():
        for _ in range(n):
            cur.execute(
                "INSERT INTO beds VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"bed-{i}", "branch-1", ward, f"{ward[:3].upper()}-{i:03d}",
                 "standard", status, 1, datetime.now().isoformat(),
                 "standard", "single", 1, 1, "A", 1, "low", "wifi,monitor")
            )
            i += 1

# Staff data for "short-staffed tonight" style questions.
staff = [
    ("icu","ICU","Nurse","Night",6,17,4),
    ("icu","ICU","Doctor","Night",2,8,4),
    ("er","Emergency","Nurse","Night",8,24,4),
    ("er","Emergency","Doctor","Night",3,12,4),
    ("gen","General Ward","Nurse","Night",10,26,4),
    ("gen","General Ward","Doctor","Night",3,10,4),
    ("peds","Pediatrics","Nurse","Night",4,8,4),
]
for idx, row in enumerate(staff, 1):
    cur.execute(
        "INSERT INTO staff_roster(id,area,area_label,role,shift,headcount,assigned_load,load_per_staff,branch_id,synced_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (f"staff-{idx}", *row, "branch-1", datetime.now().isoformat())
    )

departments = [
    ("d1","ICU","inpatient",30,85), ("d2","General Ward","inpatient",19,85),
    ("d3","Private","inpatient",8,85), ("d4","Emergency","emergency",30,80),
    ("d5","Pediatrics","inpatient",36,90), ("d6","Cardiology","inpatient",8,85),
    ("d7","Orthopedics","inpatient",8,85), ("d8","Semi-Private Ward","inpatient",6,85)
]
departments = [(a,b,c,datetime.now().isoformat(),d,e) for a,b,c,d,e in departments]
cur.executemany("INSERT INTO departments VALUES (?,?,?,?,?,?)", departments)

# Link occupied beds to active admissions.
occupied = cur.execute("SELECT id, ward FROM beds WHERE status='Occupied'").fetchall()
for idx, (bed_id, ward) in enumerate(occupied, 1):
    dept_id = {"ICU":"d1","General Ward":"d2","Private Ward":"d3","Emergency":"d4",
               "Pediatrics":"d5","Cardiology":"d6","Orthopedics":"d7",
               "Semi-Private Ward":"d8"}.get(ward)
    cur.execute(
        "INSERT INTO ipd_admissions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (f"adm-{idx}", f"PT-{idx:04d}", bed_id, dept_id,
         datetime.now().isoformat(), None, "admitted", datetime.now().isoformat(), 0, None, 0)
    )

supplies = [
    ("s1","GLV-001","Surgical Gloves","PPE",120,200,"boxes",8.5),
    ("s2","MSK-001","Surgical Masks","PPE",850,500,"boxes",3.2),
    ("s3","SAL-001","Normal Saline","IV Fluids",90,150,"bottles",2.8),
    ("s4","SYR-001","Syringes","Consumables",500,300,"packs",4.1),
]
for idx, (sid, code, name, cat, stock, minimum, unit, cost) in enumerate(supplies,1):
    cur.execute(
        "INSERT INTO supplies VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (sid,code,name,cat,stock,minimum,unit,cost,None,None,datetime.now().isoformat())
    )

cur.execute(
    "INSERT INTO daily_collections VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
    ("dc1","org-1",datetime.now().date().isoformat(),125000,84000,65000,42000,5000,321000,76,118,1,
     "admin-1",datetime.now().isoformat(),0,datetime.now().isoformat(),datetime.now().isoformat(),datetime.now().isoformat())
)

conn.commit()
conn.close()
print(f"Created {DB} with {i-1} beds and sample operational data.")
