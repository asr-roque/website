"""Import annual additions while preserving existing publication URLs."""
import re
import unicodedata
from urllib.parse import urlsplit

ENTRY_TYPES = {
    "article": "journal", "inproceedings": "conference", "conference": "conference",
    "incollection": "chapter", "inbook": "chapter", "phdthesis": "thesis",
    "mastersthesis": "thesis", "unpublished": "preprint", "dataset": "dataset",
}


def normalized(value):
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_text.lower())


def doi_value(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I)
    return value if re.fullmatch(r"10\.\d{4,9}/\S+", value) else ""


def import_records(records, directory):
    files = sorted((*directory.glob("*.bib"), *directory.glob("*.bibtex")))
    if not files:
        return records

    import bibtexparser
    from bibtexparser.bparser import BibTexParser
    from bibtexparser.customization import splitname
    from pylatexenc.latex2text import LatexNodes2Text

    converter = LatexNodes2Text()

    def decode(value):
        return " ".join(converter.latex_to_text(value).split())

    by_id = {r["id"]: r for r in records}
    for path in files:
        parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
        source = path.read_text(encoding="utf-8-sig")
        entries = bibtexparser.loads(source, parser=parser).entries
        expected = re.findall(r"(?im)^\s*@(?!comment\b|string\b|preamble\b)[a-z]+\s*[{(]", source)
        if len(entries) < len(expected) or not entries:
            raise ValueError(f"{path.name}: invalid or empty BibTeX file")
        for entry in entries:
            record_id = re.sub(r"[^a-z0-9-]+", "-", entry["ID"].lower()).strip("-")
            context = f'{path.name}, {entry["ID"]}'
            title = decode(entry.get("title", ""))
            year = decode(entry.get("year", ""))
            if not record_id or not title or not entry.get("author"):
                raise ValueError(f"{context}: a key, title and author are required")
            if year and not re.fullmatch(r"\d{4}", year):
                raise ValueError(f"{context}: year must contain four digits")
            authors = []
            for value in re.split(r"\s+and\s+(?=[^{}]*(?:\{|$))", entry["author"], flags=re.I):
                if value.lower() == "others":
                    authors.append("et al.")
                    continue
                name = splitname(value, strict_mode=False)
                author = decode(" ".join(name["first"] + name["von"] + name["last"]))
                if name["jr"]:
                    author += ", " + decode(" ".join(name["jr"]))
                authors.append(author)
            url = entry.get("url", "").strip()
            doi = doi_value(entry.get("doi", "")) or doi_value(url)
            if entry.get("doi") and not doi:
                raise ValueError(f"{context}: invalid DOI")
            if doi_value(url):
                url = ""
            if urlsplit(url).scheme == "http":
                url = "https://" + url[7:]
            fields = {
                "doi": doi,
                "url": url,
                "venue": decode(entry.get("journal") or entry.get("journaltitle") or
                                entry.get("booktitle") or entry.get("school") or entry.get("publisher", "")),
                "pages": decode(entry.get("pages", "")).replace("--", "–"),
                "volume": decode(entry.get("volume", "")),
                "issue": decode(entry.get("number", "")),
                "abstract": decode(entry.get("abstract", "")),
                "pdf": entry.get("pdf", "").strip(),
            }
            resources = [
                {"kind": kind, "label": label, "url": entry[key].strip(), "description": ""}
                for key, kind, label in [("dataseturl", "Dataset", "Dataset"), ("codeurl", "Code", "Code repository")]
                if entry.get(key, "").strip()
            ]
            same_id = by_id.get(record_id)
            same_doi = next((r for r in records if doi and r.get("doi", "").lower() == doi.lower()), None)
            same_title = [
                r for r in records if normalized(r["title"]) == normalized(title)
                and (not doi or not r.get("doi") or r["doi"].lower() == doi.lower())
                and (not year or not r.get("year") or r["year"] == year)
            ]
            if same_id and ((same_doi and same_id is not same_doi) or
                            (not same_doi and normalized(same_id["title"]) != normalized(title))):
                raise ValueError(f"{context}: key already belongs to a different publication")
            if same_id and doi and same_id.get("doi") and same_id["doi"].lower() != doi.lower():
                raise ValueError(f"{context}: DOI differs from the existing publication")
            match = same_doi or same_id or (same_title[0] if len(same_title) == 1 else None)
            if match is None:
                match = dict(id=record_id, title=title, authors=authors, year=year,
                             type=ENTRY_TYPES.get(entry["ENTRYTYPE"], "other"),
                             language=decode(entry.get("language") or "en").lower())
                by_id[record_id] = match
                records.append(match)
            for key, value in fields.items():
                if value and not match.get(key):
                    match[key] = value
            if resources:
                existing = match.setdefault("resources", [])
                existing.extend(item for item in resources if all(r["url"] != item["url"] for r in existing))
    return records
