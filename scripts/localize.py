import csv
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def build():
    with (DATA / "tag_ru.tsv").open(encoding="utf-8-sig") as src:
        pairs = [(key.casefold(), val) for key, val in csv.reader(src, delimiter="\t")]
    lookup = dict(pairs)
    assert len(lookup) == len(pairs)
    changed = total = 0
    with (DATA / "games_source.csv").open(encoding="utf-8-sig",newline="") as src, (
        DATA / "games_steam.csv").open("w",encoding="utf-8",newline="") as dst:
        reader = csv.DictReader(src)
        writer = csv.DictWriter(dst,fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            original = row["tags"].split(";")
            seen = {tag.casefold() for tag in original}
            extra = []
            for tag in original:
                ru = lookup.get(tag.casefold())
                if ru and ru not in seen:
                    extra.append(ru)
                    seen.add(ru)
            row["tags"] = ";".join(original + extra)
            total += len(extra)
            changed += bool(extra)
            writer.writerow(row)
    print(changed, "games,", total, "translations")


if __name__ == "__main__":
    build()
