"""Write made-up patient and contact files. No real people or numbers."""
import csv, random
from datetime import date, timedelta

random.seed(7)
START = date(2025, 1, 1)


def day(n):
    return (START + timedelta(days=n)).isoformat()


def write(name, header, rows):
    with open(name, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def main(folder="."):
    cards = [f"{9000000000 + i}" for i in range(500)]
    patients = []
    for card in cards:
        born = date(random.randint(1940, 2005), random.randint(1, 12), 15).isoformat()
        for change in range(random.choice([1, 1, 1, 2, 3])):
            patients.append([card, day(change * 120), random.choice(["ON", "on", "BC", "QC"]), born,
                             random.choice(["public", "private", "none"])])
    patients += [["123", day(0), "ON", "1970-01-01", "public"], [cards[0], "not a date", "ON", "1970-01-01", "none"]]
    random.shuffle(patients)
    contacts = [[f"C{i:05}", random.choice(cards), day(random.randrange(365)),
                 random.choice(["phone", "email", "portal"]), random.randint(1, 90)] for i in range(5000)]
    contacts += [["BAD1", cards[1], day(3), "fax", 5], ["BAD2", cards[2], day(4), "phone", 900]]
    header = ["health_card", "effective_date", "province", "birth_date", "coverage"]
    half = len(patients) // 2
    write(f"{folder}/patients_1.csv", header, patients[:half])
    write(f"{folder}/patients_2.csv", header, patients[half:])
    write(f"{folder}/contacts.csv", ["contact_id", "health_card", "contact_date", "channel", "minutes"], contacts)


if __name__ == "__main__":
    main()
