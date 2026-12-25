# Patient support warehouse

An incremental data warehouse for a patient support programme, in Python and SQLite with no other packages.
**All data is made up** by `generate.py`.

The question it answers: *what coverage and province did a patient have on the day they contacted us?*
A table that only holds today's values gets this wrong.

## What it does
- **History (slowly changing dimension, type 2).** Each patient has one row per period. Contacts are linked
  to the period in force on the contact date.
- **Late data.** Files can arrive in any order; a patient's periods are rebuilt and their contacts re-linked.
- **Safe to re-run.** A file that was already loaded is skipped. Each load is one transaction.
- **Privacy.** Health card numbers are replaced with a keyed hash (HMAC-SHA256) before anything is stored.
  Full birth dates are reduced to the year. Rejected rows are stored only as a hash and a reason.
- **Data quality.** Rows that break a rule go to a quarantine table instead of the warehouse.
- **Catalog and lineage.** [CATALOG.md](CATALOG.md) is generated from the same model that creates the tables.

## Model
```
patient_version  ->  dim_patient  <-  fact_contact
(what arrived)       (periods)        (one row per contact)
```

## Run it
```
python3 generate.py
export PSEUDONYM_KEY=change-me-to-a-long-secret
python3 warehouse.py patients patients_1.csv warehouse.db
python3 warehouse.py patients patients_2.csv warehouse.db
python3 warehouse.py contacts contacts.csv warehouse.db
sqlite3 warehouse.db < queries.sql
python3 -m unittest
```

On the generated data: 500 patients, 778 periods, 5,000 contacts, 4 rows quarantined.

## Tests
Seven tests check that load order does not change the result, reloading changes nothing, periods have no gaps
or overlaps, bad rows are quarantined, no health card number appears in the database file, a failed load
leaves nothing behind, and the model matches the tables.

## Limits
- If two files give different values for the same patient and effective date, the one loaded last wins.
- A keyed hash is pseudonymization, not anonymization: whoever has the key can test a known number.
- This is a small demonstration on SQLite, not a production system, and is not a PIPEDA or PHIPA assessment.
