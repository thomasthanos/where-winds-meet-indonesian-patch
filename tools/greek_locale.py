"""Εισαγωγή ελληνικών κειμένων στο fork με βάση το σταθερό idx του αγγλικού αρχείου."""

import argparse
from contextlib import closing
import itertools
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

import profiles
import qa_check


ROOT = Path(profiles.ROOT)
GREEK = ROOT / "locale-el"
SOURCE = Path(profiles.GLOBAL.unique)
PHASES = profiles.GLOBAL.phases
GREEK_TEXT = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")


def load_project(project):
    """Χρησιμοποιεί τους κανόνες του ελληνικού project και διαβάζει μόνο τη βάση."""
    import sqlite3

    sys.path.insert(0, str(project))
    import wwm_data

    db = project / "translations" / "greek.sqlite3"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        rows = connection.execute("SELECT source, greek FROM translations WHERE greek IS NOT NULL")
        translations = {en: el for en, el in rows
                        if wwm_data.is_candidate(en) and not wwm_data.translation_issue(en, el)}
    for en, el in wwm_data.QUEST_LABELS.values():
        translations[en] = el
    return translations


def validate(source, value, idx):
    if not isinstance(value, str) or qa_check.check_pair(source, value):
        raise ValueError(f"idx {idx}: μη έγκυρο κείμενο ή αλλαγή σε ετικέτα/μεταβλητή.")
    if value != source and not GREEK_TEXT.search(value):
        raise ValueError(f"idx {idx}: η γραμμή πρέπει να είναι ελληνική ή η αρχική αγγλική.")


def sync(translations, destination, temporary, phase=None):
    """Διατήρησε τις τοπικές διορθώσεις και γέμισε μόνο τις αγγλικές γραμμές."""
    total = done = rejected = 0
    with SOURCE.open(encoding="utf-8") as english:
        for _, name, first, last in PHASES:
            if phase and name != phase:
                continue
            source_lines = itertools.islice(english, first if phase else 0, None)
            path = destination / name
            previous = iter(qa_check.iter_jsonl(path)) if path.exists() else None
            phase_done = 0
            with (temporary / name).open("w", encoding="utf-8", newline="\n") as out:
                for idx in range(first, last + 1):
                    source = json.loads(next(source_lines))
                    row = next(previous) if previous is not None else {"idx": idx, "v": source["v"]}
                    if source["idx"] != idx or row["idx"] != idx:
                        raise ValueError(f"Ασυμφωνία του idx {idx} στο {name}.")
                    en = source["v"]
                    value = row["v"]
                    if value == en and en in translations:
                        candidate = translations[en]
                        if qa_check.check_pair(en, candidate) or not GREEK_TEXT.search(candidate):
                            rejected += 1
                        else:
                            value = candidate
                    validate(en, value, idx)
                    row["v"] = value
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    phase_done += value != en
                if previous is not None and next(previous, None) is not None:
                    raise ValueError(f"Πλεονάζουσες γραμμές στο {name}.")
            done += phase_done
            total += last - first + 1
            if name == "update5.jsonl":
                print(f"Jiangnan: {phase_done:,} / {last - first + 1:,}")
        if not phase and next(english, None) is not None:
            raise ValueError("Το αγγλικό αρχείο περιέχει επιπλέον φάσεις.")
    print(f"Ελληνικά: {done:,} / {total:,} ({done / total:.2%}). Απορρίψεις: {rejected:,}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="Φάκελος του Where_Winds_Meet_Greek_Mod")
    parser.add_argument("--check", action="store_true", help="Έλεγχος χωρίς αλλαγές στα αρχεία")
    parser.add_argument("--phase", choices=[name for _, name, _, _ in PHASES],
                        help="Ενημέρωση μόνο του συγκεκριμένου αρχείου JSONL")
    args = parser.parse_args()
    if args.check and args.project:
        parser.error("Χρησιμοποίησε μόνο μία επιλογή.")
    if args.check and not all((GREEK / name).is_file() for _, name, _, _ in PHASES):
        parser.error("Λείπουν αρχεία από το locale-el.")
    translations = load_project(args.project.resolve()) if args.project else {}
    with tempfile.TemporaryDirectory() as temp:
        staging = Path(temp)
        sync(translations, GREEK, staging, args.phase)
        if not args.check:
            GREEK.mkdir(exist_ok=True)
            # Ο προσωρινός φάκελος μπορεί να είναι σε διαφορετικό δίσκο.
            for path in staging.glob("*.jsonl"):
                destination = GREEK / path.name
                if not destination.exists() or path.read_bytes() != destination.read_bytes():
                    shutil.copyfile(path, destination)


if __name__ == "__main__":
    main()
