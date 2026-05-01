import csv
import os
from datetime import datetime
from pathlib import Path

import requests

EXPECTED_HEADERS = ["id", "datetime", "temperature", "hygro", "vbat", "bat"]

def load_dotenv(dotenv_path):
    if not dotenv_path.exists():
        return

    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv(Path(__file__).with_name(".env"))

# Configuration chargee depuis .env (ou variables d'environnement shell).
CSV_FILE = Path(os.getenv("CSV_FILE", str(Path(__file__).with_name("DATA.CSV"))))
INFLUX_URL = os.getenv("INFLUX_URL")
TOKEN = os.getenv("INFLUX_TOKEN")
ORG = os.getenv("INFLUX_ORG")
BUCKET = os.getenv("INFLUX_BUCKET")
DEVICE = os.getenv("DEVICE_TAG", "logger1")
STATE_FILE = Path(os.getenv("STATE_FILE", str(Path(__file__).with_name(".import_state"))))


def to_timestamp(dt_str):
    dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    return int(dt.timestamp())


def to_float(value, field_name, line_number):
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(
            f"Valeur invalide pour '{field_name}' a la ligne {line_number}: {value!r}"
        ) from exc


def read_last_imported_id(state_file):
    if not state_file.exists():
        return None
    raw = state_file.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def write_last_imported_id(state_file, last_id):
    state_file.write_text(str(last_id), encoding="utf-8")


def extract_row_id(row):
    try:
        return int(row[0].strip())
    except (ValueError, IndexError, AttributeError):
        return None


def filter_rows_after_id(rows, last_id):
    filtered = []
    skipped_invalid_id = 0

    for line_number, row in rows:
        row_id = extract_row_id(row)
        if row_id is None:
            skipped_invalid_id += 1
            continue
        if row_id > last_id:
            filtered.append((line_number, row))

    return filtered, skipped_invalid_id


def find_max_row_id(rows):
    max_id = None
    for _, row in rows:
        row_id = extract_row_id(row)
        if row_id is None:
            continue
        if max_id is None or row_id > max_id:
            max_id = row_id
    return max_id


def build_line_protocol(rows):
    lines = []
    skipped = 0

    for line_number, row in rows:
        if len(row) != 6:
            skipped += 1
            continue

        _, dt_str, temperature, hygro, vbat, bat = [cell.strip() for cell in row]

        ts = to_timestamp(dt_str)
        temp_value = to_float(temperature, "temperature", line_number)
        hygro_value = to_float(hygro, "hygro", line_number)
        vbat_value = to_float(vbat, "vbat", line_number)
        bat_value = to_float(bat, "bat", line_number)

        line = (
            f"env,device={DEVICE} "
            f"temperature={temp_value},"
            f"hygro={hygro_value},"
            f"vbat={vbat_value},"
            f"bat={bat_value} "
            f"{ts}"
        )
        lines.append(line)

    return lines, skipped


def read_csv_rows(csv_path):
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        first_row = next(reader, None)

        if first_row is None:
            return []

        normalized = [cell.strip().lower() for cell in first_row]
        has_header = normalized == EXPECTED_HEADERS

        rows = []
        if not has_header:
            rows.append((1, first_row))

        start_line = 2 if has_header else 2
        for line_number, row in enumerate(reader, start=start_line):
            rows.append((line_number, row))

        return rows


def write_to_influx(payload):
    headers = {
        "Authorization": f"Token {TOKEN}",
        "Content-Type": "text/plain; charset=utf-8",
    }
    response = requests.post(
        f"{INFLUX_URL}?org={ORG}&bucket={BUCKET}&precision=s",
        headers=headers,
        data=payload,
        timeout=30,
    )
    response.raise_for_status()
    return response


def main():
    missing = [
        name
        for name, value in [
            ("INFLUX_URL", INFLUX_URL),
            ("INFLUX_TOKEN", TOKEN),
            ("INFLUX_ORG", ORG),
            ("INFLUX_BUCKET", BUCKET),
        ]
        if not value
    ]
    if missing:
        print("Variables manquantes dans .env: " + ", ".join(missing))
        return

    if not CSV_FILE.exists():
        raise FileNotFoundError(f"CSV introuvable: {CSV_FILE}")

    rows = read_csv_rows(CSV_FILE)
    max_id_in_csv = find_max_row_id(rows)
    last_imported_id = read_last_imported_id(STATE_FILE)

    # Protection anti-doublon: au premier lancement, on initialise le checkpoint
    # sur l'ID courant sans envoi, car un import complet a deja ete fait.
    if last_imported_id is None and max_id_in_csv is not None:
        write_last_imported_id(STATE_FILE, max_id_in_csv)
        print(
            "Checkpoint initialise a l'ID "
            f"{max_id_in_csv}. Aucun envoi effectue pour eviter les doublons."
        )
        return

    if last_imported_id is not None:
        rows, skipped_invalid_id = filter_rows_after_id(rows, last_imported_id)
    else:
        skipped_invalid_id = 0

    lines, skipped = build_line_protocol(rows)

    if not lines:
        if skipped_invalid_id:
            print(f"Lignes ignorees (id invalide): {skipped_invalid_id}")
        if last_imported_id is not None:
            print(f"Aucune nouvelle ligne a envoyer (dernier id importe: {last_imported_id}).")
        else:
            print("Aucune ligne valide a envoyer.")
        return

    payload = "\n".join(lines)
    try:
        response = write_to_influx(payload)
    except requests.RequestException as exc:
        print(f"Erreur reseau/API InfluxDB: {exc}")
        print(
            "Verifie INFLUX_URL, le port 8086, et que le service est joignable depuis cette machine."
        )
        return

    sent_max_id = find_max_row_id(rows)
    if sent_max_id is not None:
        write_last_imported_id(STATE_FILE, sent_max_id)

    print(f"Import OK: {len(lines)} points envoyes vers '{BUCKET}'.")
    if skipped:
        print(f"Lignes ignorees (format invalide): {skipped}")
    if skipped_invalid_id:
        print(f"Lignes ignorees (id invalide): {skipped_invalid_id}")
    print(f"HTTP {response.status_code}")


if __name__ == "__main__":
    main()