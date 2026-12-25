"""Incremental warehouse for a (synthetic) patient support programme. Standard library only."""
import csv, hashlib, hmac, json, re, sqlite3, sys
from datetime import date

# table -> column -> (description, source). The catalog and lineage are generated from this.
MODEL = {
    "patient_version": {
        "patient_key": ("Keyed hash of the health card number", "patients.health_card (HMAC-SHA256)"),
        "effective_date": ("Date this version became true", "patients.effective_date"),
        "province": ("Two-letter province", "patients.province (upper-cased)"),
        "birth_year": ("Year only; the full birth date is not kept", "patients.birth_date"),
        "coverage": ("public, private or none", "patients.coverage (lower-cased)"),
    },
    "dim_patient": {
        "version_id": ("patient_key and valid_from", "derived"),
        "patient_key": ("Keyed hash of the health card number", "patient_version.patient_key"),
        "province": ("Province during this period", "patient_version.province"),
        "birth_year": ("Year of birth", "patient_version.birth_year"),
        "coverage": ("Coverage during this period", "patient_version.coverage"),
        "valid_from": ("First day of the period", "patient_version.effective_date"),
        "valid_to": ("Day the next period starts, or 9999-12-31", "derived from the next version"),
    },
    "fact_contact": {
        "contact_id": ("Source contact identifier", "contacts.contact_id"),
        "patient_key": ("Keyed hash of the health card number", "contacts.health_card (HMAC-SHA256)"),
        "version_id": ("Patient version in force on the contact date", "dim_patient (as-of join)"),
        "contact_date": ("Day of the contact", "contacts.contact_date"),
        "channel": ("phone, email or portal", "contacts.channel (lower-cased)"),
        "minutes": ("Length of the contact", "contacts.minutes"),
    },
}
PRIMARY = {"patient_version": "patient_key, effective_date", "dim_patient": "version_id",
           "fact_contact": "contact_id"}


def connect(path):
    db = sqlite3.connect(path)
    for table, columns in MODEL.items():
        db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(columns)}, PRIMARY KEY ({PRIMARY[table]}))")
    db.execute("CREATE TABLE IF NOT EXISTS quarantine (source, row_hash, reason, PRIMARY KEY (source, row_hash))")
    db.execute("CREATE TABLE IF NOT EXISTS loaded_file (sha256 PRIMARY KEY, source)")
    return db


def pseudonym(health_card, key):
    return hmac.new(key, health_card.encode(), hashlib.sha256).hexdigest()[:20]


def iso(text):
    return date.fromisoformat(text).isoformat()


def clean_patient(row, key):
    if not re.fullmatch(r"\d{10}", row["health_card"]):
        raise ValueError("health_card is not 10 digits")
    province, coverage = row["province"].strip().upper(), row["coverage"].strip().lower()
    if province not in {"ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE", "YT", "NT", "NU"}:
        raise ValueError("unknown province")
    if coverage not in {"public", "private", "none"}:
        raise ValueError("unknown coverage")
    return (pseudonym(row["health_card"], key), iso(row["effective_date"]), province,
            int(iso(row["birth_date"])[:4]), coverage)


def clean_contact(row, key):
    if not re.fullmatch(r"\d{10}", row["health_card"]):
        raise ValueError("health_card is not 10 digits")
    channel = row["channel"].strip().lower()
    if channel not in {"phone", "email", "portal"}:
        raise ValueError("unknown channel")
    if not row["minutes"].isdigit() or not 0 < int(row["minutes"]) <= 240:
        raise ValueError("minutes must be 1 to 240")
    return (row["contact_id"], pseudonym(row["health_card"], key), None,
            iso(row["contact_date"]), channel, int(row["minutes"]))


def rebuild_history(db, patient_key):
    """Recompute one patient's periods (type 2 history) and re-point their contacts."""
    db.execute("DELETE FROM dim_patient WHERE patient_key = ?", (patient_key,))
    db.execute("""
        INSERT INTO dim_patient
        SELECT patient_key || ':' || effective_date, patient_key, province, birth_year, coverage,
               effective_date,
               LEAD(effective_date, 1, '9999-12-31') OVER (ORDER BY effective_date)
        FROM patient_version WHERE patient_key = ?""", (patient_key,))
    db.execute("""
        UPDATE fact_contact SET version_id = (
            SELECT version_id FROM dim_patient d WHERE d.patient_key = fact_contact.patient_key
            AND fact_contact.contact_date >= d.valid_from AND fact_contact.contact_date < d.valid_to)
        WHERE patient_key = ?""", (patient_key,))


def load(db, source, path, key):
    """Load one file in a single transaction. Returns (accepted, rejected); (0, 0) if already loaded."""
    clean, table = {"patients": (clean_patient, "patient_version"),
                    "contacts": (clean_contact, "fact_contact")}[source]
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    if db.execute("SELECT 1 FROM loaded_file WHERE sha256 = ?", (digest,)).fetchone():
        return 0, 0
    accepted = rejected = 0
    touched = set()
    with db, open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                values = clean(row, key)
            except (ValueError, KeyError, AttributeError) as error:
                # Only a hash of the bad row is stored, so identifiers never enter the warehouse.
                row_hash = pseudonym(json.dumps(row, sort_keys=True), key)
                db.execute("INSERT OR IGNORE INTO quarantine VALUES (?, ?, ?)", (source, row_hash, str(error)))
                rejected += 1
                continue
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({','.join('?' * len(values))})", values)
            touched.add(values[0] if source == "patients" else values[1])
            accepted += 1
        for patient_key in touched:
            rebuild_history(db, patient_key)
        db.execute("INSERT INTO loaded_file VALUES (?, ?)", (digest, source))
    return accepted, rejected


def catalog():
    lines = ["# Data catalog and lineage", "", "Generated by `python3 warehouse.py catalog`. Do not edit."]
    for table, columns in MODEL.items():
        lines += ["", f"## {table}", "", "| Column | Meaning | Comes from |", "|---|---|---|"]
        lines += [f"| {name} | {meaning} | {origin} |" for name, (meaning, origin) in columns.items()]
    return "\n".join(lines) + "\n"


def main(argv):
    import os
    if argv[:1] == ["catalog"]:
        with open("CATALOG.md", "w") as f:
            f.write(catalog())
        return
    if len(argv) != 3 or argv[0] not in ("patients", "contacts"):
        sys.exit("usage: warehouse.py patients|contacts FILE.csv DB  |  warehouse.py catalog")
    key = os.environ.get("PSEUDONYM_KEY", "").encode()
    if len(key) < 16:
        sys.exit("Set PSEUDONYM_KEY to a secret of at least 16 characters.")
    print("accepted %d, rejected %d" % load(connect(argv[2]), argv[0], argv[1], key))


if __name__ == "__main__":
    main(sys.argv[1:])
