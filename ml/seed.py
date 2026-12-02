import os
import hashlib
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
engine = create_engine(
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{quote_plus(os.getenv('MYSQL_PASSWORD'))}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)

def hash_password(password, salt):
    # store salt + hash, never the plain password
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 100_000)
    return f"{salt}${h.hex()}"

# SIMULATED DATA: the Azure dataset has no users or spare parts.
# All demo accounts use the password "demo123".
users = [
    ("r.sharma", "supervisor", None),
    ("t.rao", "technician", "free"),
    ("a.nair", "technician", "free"),
    ("s.iyer", "technician", "free"),
    ("m.khan", "technician", "free"),
    ("p.das", "technician", "free"),
]
# small stock on purpose, so the booking conflict can be demonstrated
stock = {"comp1": 3, "comp2": 3, "comp3": 2, "comp4": 3}

with engine.begin() as conn:
    if conn.execute(text("SELECT COUNT(*) FROM users")).scalar():
        print("Already seeded, skipping.")
    else:
        for i, (name, role, status) in enumerate(users):
            salt = f"{i + 1:032x}"  # fixed salts so the seed is repeatable (demo only)
            conn.execute(
                text("INSERT INTO users (username, password_hash, role, availability_status) "
                     "VALUES (:u, :p, :r, :s)"),
                {"u": name, "p": hash_password("demo123", salt), "r": role, "s": status},
            )
        for comp, qty in stock.items():
            conn.execute(
                text("INSERT INTO spare_parts_inventory (component_id, quantity_available) "
                     "VALUES (:c, :q)"),
                {"c": comp, "q": qty},
            )
        print("Seeded users and spare parts.")

    print("users:", conn.execute(text("SELECT COUNT(*) FROM users")).scalar())
    print("technicians free:", conn.execute(text(
        "SELECT COUNT(*) FROM users WHERE role='technician' AND availability_status='free'")).scalar())
    print("spare parts rows:", conn.execute(text("SELECT COUNT(*) FROM spare_parts_inventory")).scalar())