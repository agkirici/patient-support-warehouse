import csv, os, re, tempfile, unittest

import generate, warehouse

KEY = b"test-key-only-0123456789"
FILES = [("patients", "patients_1.csv"), ("patients", "patients_2.csv"), ("contacts", "contacts.csv")]


class WarehouseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        generate.main(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, order, name):
        path = os.path.join(self.tmp.name, name)
        db = warehouse.connect(path)
        self.addCleanup(db.close)
        for i in order:
            source, file = FILES[i]
            warehouse.load(db, source, os.path.join(self.tmp.name, file), KEY)
        return db, path

    def snapshot(self, db):
        return {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
                for t in ("dim_patient", "fact_contact", "quarantine")}

    def test_files_can_arrive_in_any_order(self):
        first, _ = self.build([0, 1, 2], "a.db")
        second, _ = self.build([2, 1, 0], "b.db")
        self.assertEqual(self.snapshot(first), self.snapshot(second))

    def test_loading_a_file_twice_changes_nothing(self):
        db, _ = self.build([0, 1, 2], "c.db")
        before = self.snapshot(db)
        path = os.path.join(self.tmp.name, "contacts.csv")
        self.assertEqual(warehouse.load(db, "contacts", path, KEY), (0, 0))
        self.assertEqual(before, self.snapshot(db))

    def test_history_has_no_gaps_or_overlaps(self):
        db, _ = self.build([0, 1, 2], "d.db")
        rows = db.execute("SELECT patient_key, valid_from, valid_to FROM dim_patient ORDER BY 1, 2").fetchall()
        for (key, _, end), (next_key, start, _) in zip(rows, rows[1:]):
            self.assertEqual(end, start if key == next_key else "9999-12-31")

    def test_bad_rows_are_quarantined(self):
        db, _ = self.build([0, 1, 2], "e.db")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM fact_contact").fetchone()[0], 5000)

    def test_no_health_card_number_is_stored(self):
        db, path = self.build([0, 1, 2], "f.db")
        db.close()
        with open(os.path.join(self.tmp.name, "patients_1.csv"), newline="") as f:
            cards = {row["health_card"].encode() for row in csv.DictReader(f) if len(row["health_card"]) == 10}
        with open(path, "rb") as f:
            stored = f.read()
        self.assertFalse([c for c in cards if c in stored])

    def test_a_failed_load_leaves_nothing_behind(self):
        db, _ = self.build([], "g.db")
        original = warehouse.rebuild_history
        warehouse.rebuild_history = lambda *a: 1 / 0
        try:
            with self.assertRaises(ZeroDivisionError):
                self.build([0], "g.db")
        finally:
            warehouse.rebuild_history = original
        self.assertEqual(db.execute("SELECT COUNT(*) FROM patient_version").fetchone()[0], 0)

    def test_catalog_matches_the_tables(self):
        db, _ = self.build([], "h.db")
        for table, columns in warehouse.MODEL.items():
            self.assertEqual([c[1] for c in db.execute(f"PRAGMA table_info({table})")], list(columns))


if __name__ == "__main__":
    unittest.main()
