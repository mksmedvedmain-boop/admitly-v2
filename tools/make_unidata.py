#!/usr/bin/env python3
"""Собирает frontend/unidata.js из data/universities.json.

Файл unidata.js руками не правим: меняем universities.json и запускаем

    python3 tools/make_unidata.py

Генератор держит тот же формат, что и раньше: по одной константе на строку,
компактный JSON, порядок ключей как в исходном файле.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "universities.json")
META = os.path.join(ROOT, "data", "catalog_meta.json")
OUT = os.path.join(ROOT, "frontend", "unidata.js")


def js(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def main():
    with open(DATA, encoding="utf-8") as f:
        rows = json.load(f)
    with open(META, encoding="utf-8") as f:
        updated = json.load(f).get("updated_at", "")

    universities = []
    extra = {}
    desc_ru = {}
    facts = {}
    photos = {}
    data = {}
    for u in rows:
        universities.append({
            "id": u["id"],
            "name": u["name"],
            "city": u["city"],
            "country": u["country"],
            "continent": u["continent"],
            "cost": u["cost"],
            "acceptance": u["acceptance"],
            "gpa25": u["gpa25"],
            "gpa75": u["gpa75"],
            "sat25": u["sat25"],
            "sat75": u["sat75"],
            "size": u["size"],
            "setting": u["setting"],
            "climate": u["climate"],
            "research": u["research"],
            "cs": u["cs"],
            "tags": u["tags"],
            "photo": u["photo"],
            "website": u["website"],
            "desc": u["desc_en"],
            "desc_ru": u["desc_ru"],
            "aid": {
                "level": u["aid_level"],
                "merit": u["aid_merit"],
                "note": u["aid_note"],
            },
        })
        key = str(u["id"])
        extra[key] = {
            "website": u["website"],
            "desc": u["desc_en"],
            "desc_ru": u["desc_ru"],
            "teach_langs": u.get("teach_langs") or [],
        }
        desc_ru[key] = u["desc_ru"]
        facts[key] = {
            "founded": u["founded"],
            "students": u["students"],
            "type": u["type"],
            "wiki": u["wiki"],
            "wiki_ru": u.get("wiki_ru"),
        }
        photos[key] = u["photo"]
        data[key] = [
            u["tuition"],
            u["living"],
            u["aid"],
            ",".join(str(x) for x in u["strengths"]),
            u["tag_ru"],
            u["tag_en"],
            u["pros_ru"],
            u["pros_en"],
            u["con_ru"],
            u["con_en"],
            u["aidnote_ru"],
            u["aidnote_en"],
        ]

    continent_counts = {}
    countries = {}
    for u in rows:
        continent_counts[u["continent"]] = continent_counts.get(u["continent"], 0) + 1
        bucket = countries.setdefault(u["continent"], [])
        if u["country"] not in bucket:
            bucket.append(u["country"])

    parts = [
        "/* Сгенерировано tools/make_unidata.py из backend/data/universities.json.",
        "   Не редактировать руками — правь universities.json и перегенерируй:",
        "   python3 tools/make_unidata.py */",
        "",
        f'const CATALOG_UPDATED = {js(updated)};',
        "",
        f'const UNIVERSITIES = {js(universities)};',
        "",
        f'const UNI_EXTRA = {js(extra)};',
        "",
        f'const UNI_DESC_RU = {js(desc_ru)};',
        "",
        f'const UNI_FACTS = {js(facts)};',
        "",
        f'const UNI_PHOTO_EXTRA = {js(photos)};',
        "",
        f'const UNI_DATA = {js(data)};',
        "",
        f'const TOTAL_UNIVERSITIES_COUNT = {len(rows)};',
        "",
        f'const REAL_CONTINENT_COUNTS = {js(continent_counts)};',
        "",
        f'const REAL_COUNTRIES_BY_CONTINENT = {js(countries)};',
        "",
    ]
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    print(f"unidata.js: {len(rows)} universities, catalog updated {updated}")


if __name__ == "__main__":
    main()
