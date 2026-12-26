"""Generate the static publication catalog using Python 3.10+."""
import argparse
import html
import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from import_bibtex import import_records

ROOT = Path(__file__).resolve().parent
OWNER = "Alexandre dos Santos Roque"
TYPES = {
    "journal": "Journal article", "conference": "Conference paper",
    "chapter": "Book chapter", "preprint": "Preprint", "thesis": "Thesis",
    "other": "Research work", "dataset": "Dataset",
}


def escape(value):
    return html.escape(str(value), quote=True)


def meta(name, value, attribute="name"):
    return f'<meta {attribute}="{escape(name)}" content="{escape(value)}">'


def link(url, label, css=""):
    classes = f' class="{css}"' if css else ""
    return f'<a{classes} href="{escape(url)}">{escape(label)}</a>'


def url_is_public(value, *, allow_http=False):
    parsed = urlsplit(value)
    allowed_schemes = {"http", "https"} if allow_http else {"https"}
    return parsed.scheme in allowed_schemes and bool(parsed.netloc)


def publication_url_is_public(record_id, url):
    senid_http_links = {
        "http://senid.upf.br/2016/images/pdf/151429.pdf",
        "http://senid.upf.br/2016/index.php/anais-do-evento/artigos-completos",
    }
    allow_http = record_id == "santosconversor" and url in senid_http_links
    return url_is_public(url, allow_http=allow_http)


def read_records():
    records = []
    for path in sorted((ROOT / "publication-data").glob("*.json"), reverse=True):
        for record in json.loads(path.read_text(encoding="utf-8")):
            record_id = record["id"]
            if not re.fullmatch(r"[a-z0-9-]+", record_id):
                raise ValueError(f"Invalid publication ID {record_id}")
            if (record.get("year") or "undated") != path.stem:
                raise ValueError(f"Year mismatch for {record_id} in {path.name}")
            if not all(record.get(field) for field in ("title", "summary", "authors")):
                raise ValueError(f"Missing required metadata for {record_id}")
            for url in [record.get("url"), record.get("pdf"),
                        *(item["url"] for item in record.get("resources", []))]:
                if url and not publication_url_is_public(record_id, url):
                    raise ValueError(f"Invalid publication URL for {record_id}: {url}")
            records.append(record)
    duplicates = [key for key, count in Counter(r["id"] for r in records).items() if count > 1]
    if duplicates:
        raise ValueError(f"Duplicate publication IDs: {duplicates}")
    import_records(records, ROOT / "bibtex")
    for record in records:
        urls = [record.get("url"), record.get("pdf"), *(item["url"] for item in record.get("resources", []))]
        if any(url and not publication_url_is_public(record["id"], url) for url in urls):
            raise ValueError(f'Invalid public URL in {record["id"]}')
    records.sort(key=lambda record: record.get("year") or "", reverse=True)
    return records


def filename(record):
    return f'publications/{record["id"]}.html'


def metadata(record, canonical):
    title = record["title"]
    year = record.get("year")
    page = record.get("pages", "").split("–")
    venue = record.get("venue")
    description = record.get("summary") or record.get("abstract") or formatted_reference(record) or title
    tags = [
        f'<link rel="canonical" href="{escape(canonical)}">',
        meta("description", description), meta("og:type", "article", "property"),
        meta("og:title", title, "property"), meta("og:description", description, "property"),
        meta("og:url", canonical, "property"), meta("twitter:card", "summary"),
        meta("citation_title", title),
        *(meta("citation_author", author) for author in record["authors"] if author != "et al."),
        meta("citation_language", record.get("language", "en")),
    ]
    if year:
        tags.append(meta("citation_publication_date", year))
    venue_meta = {"journal": "citation_journal_title", "conference": "citation_conference_title",
                  "chapter": "citation_book_title"}.get(record["type"])
    if venue and venue_meta:
        tags.append(meta(venue_meta, venue))
    for key, name in [("doi", "doi"), ("volume", "volume"), ("issue", "issue"), ("pdf", "pdf_url")]:
        if record.get(key):
            tags.append(meta(f"citation_{name}", record[key]))
    if page[0]:
        tags.extend([meta("citation_firstpage", page[0]), meta("citation_lastpage", page[-1])])
    structured = {
        "@context": "https://schema.org", "@type": "ScholarlyArticle" if record["type"] in
        {"journal", "conference", "preprint", "chapter"} else {"thesis": "Thesis", "dataset": "Dataset"}.get(record["type"], "CreativeWork"),
        "headline": title, "url": canonical, "description": description,
        "inLanguage": record.get("language", "en"),
        "author": [{"@type": "Person", "name": name} for name in record["authors"] if name != "et al."],
    }
    if year:
        structured["datePublished"] = year
    if venue:
        structured["isPartOf"] = {"@type": "CreativeWork", "name": venue}
    if record.get("doi"):
        structured["identifier"] = {"@type": "PropertyValue", "propertyID": "DOI", "value": record["doi"]}
        structured["sameAs"] = f'https://doi.org/{record["doi"]}'
    if record.get("abstract"):
        structured["abstract"] = record["abstract"]
    if record.get("resources"):
        resource_types = {"Dataset": "Dataset", "Dataset used": "Dataset", "Code": "SoftwareSourceCode",
                          "Software used": "SoftwareApplication"}
        structured["subjectOf"] = [
            {"@type": resource_types.get(item["kind"], "CreativeWork"),
             "name": item["label"], "url": item["url"]} for item in record["resources"]
        ]
    payload = json.dumps(structured, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    tags.append(f'<script type="application/ld+json">\n{payload}\n</script>')
    return "\n  ".join(tags)


def publication_links(record):
    links = []
    if record.get("doi"):
        links.append(link(f'https://doi.org/{record["doi"]}', "Publisher record (DOI)", "primary"))
    elif record.get("doi_pending"):
        links.append('<span>DOI number soon</span>')
    if record.get("url"):
        links.append(link(record["url"], "Bibliographic record"))
    if record.get("pdf"):
        links.append(link(record["pdf"], "Read full text (PDF)"))
    return "\n    ".join(links)


def formatted_reference(record):
    date = " ".join(filter(None, (record.get("conference_date"), record.get("year"))))
    details = [record.get("venue", ""), date]
    volume = record.get("volume")
    issue = record.get("issue")
    if volume:
        details.append(f"{volume}({issue})" if issue else volume)
    if record.get("pages"):
        details.append(f'pp. {record["pages"]}')
    return " · ".join(filter(None, details))


def article_page(record, canonical):
    title = escape(record["title"])
    title_lang = escape(record.get("language", "en"))
    authors = escape(", ".join(record["authors"]).replace(", et al.", " et al."))
    summary = escape(record.get("summary", ""))
    citation = formatted_reference(record)
    type_label = TYPES[record["type"]]
    links = publication_links(record)
    actions = f'<div class="quick-links">{links}</div>' if links else ""
    resources = ""
    if record.get("resources"):
        items = []
        for item in record["resources"]:
            label = f'<strong>{escape(item["kind"])}</strong> · {link(item["url"], item["label"])}'
            description = item.get("description")
            details = f"<p>{escape(description)}</p>" if description else ""
            items.append(f"<li>{label}{details}</li>")
        items = "\n".join(items)
        resources = f'<section aria-labelledby="resources"><h2 id="resources">Data and code</h2><ul>{items}</ul></section>'
    abstract = ""
    if record.get("abstract"):
        language = escape(record.get("abstract_language", record.get("language", "en")))
        paragraphs = "\n".join(f"<p>{escape(p)}</p>" for p in record["abstract"].split("\n\n"))
        abstract = f'<section lang="{language}" aria-labelledby="abstract"><h2 id="abstract">Abstract</h2>{paragraphs}</section>'
    summary_section = ""
    if summary:
        summary_section = f'<section aria-labelledby="summary"><h2 id="summary">Research summary</h2><p>{summary}</p></section>'
    cite = f"{authors}. <cite lang=\"{title_lang}\">{title}</cite>."
    if citation:
        cite += f" {escape(citation)}."
    if record.get("doi"):
        cite += f' DOI {link("https://doi.org/" + record["doi"], record["doi"])}.'
    elif record.get("doi_pending"):
        cite += " DOI number soon."
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} | {OWNER}</title>
  <link rel="stylesheet" href="../styles.css">
  {metadata(record, canonical)}
</head>
<body>
  <a class="skip-link" href="#paper">Skip to publication</a>
  <header class="site-header"><div class="container nav-wrap">
    <a class="brand" href="../" aria-label="{OWNER} home">AR</a>
    <nav aria-label="Primary navigation"><a href="../#publications">All publications</a></nav>
  </div></header>
  <main class="container paper" id="paper">
    <article>
      <header class="paper-heading">
        <p class="eyebrow">{escape(type_label)}</p>
        <h1 lang="{title_lang}">{title}</h1>
        <p class="paper-authors">{authors}</p>
        <p class="affiliation">{escape(citation)}</p>
        {actions}
      </header>
      {abstract}
      {summary_section}
      {resources}
      <section aria-labelledby="citation"><h2 id="citation">Suggested citation</h2><p>{cite}</p></section>
    </article>
    <a href="../#publications">Back to all publications</a>
  </main>
  <footer><div class="container footer-inner"><p>{OWNER}</p><p>Research publications</p></div></footer>
</body>
</html>
"""


def publication_catalog(records):
    years = list(dict.fromkeys(record.get("year") or "undated" for record in records))
    year_links = " ".join(link(f"#publications-{year}", "Undated" if year == "undated" else year) for year in years)
    sections = [f'<nav class="year-links" aria-label="Publication years">{year_links}</nav>']
    for year in years:
        heading = "Undated works" if year == "undated" else year
        parts = [f'<section class="publication-year" id="publications-{year}" aria-labelledby="year-{year}">',
                 f'<h3 id="year-{year}">{heading}</h3>', '<ul class="publication-list">']
        for record in (record for record in records if (record.get("year") or "undated") == year):
            category = record["type"]
            publication_label = TYPES[category] + (f" · {year}" if year != "undated" else "")
            tags = " · ".join(record.get("tags", []))
            venue = formatted_reference(record)
            extras = " · Data and code" if record.get("resources") else ""
            title = escape(record["title"])
            authors = escape(", ".join(record["authors"]).replace(", et al.", " et al."))
            desc = f'{authors}. <em>{escape(venue)}</em>'
            if record.get("doi_pending") and not record.get("doi"):
                desc += ' · <span>DOI number soon</span>'
            language = escape(record.get("language", "en"))
            parts.extend([
                f'<li class="publication" data-type="{category}" data-year="{year}"><article>',
                f'  <span class="pub-meta">{escape(publication_label + extras)}</span>',
                f'  <h4 lang="{language}"><a href="{filename(record)}">{title}</a></h4>',
                f'  <p>{desc}</p>',
                f'  <span class="tags">{escape(tags)}</span>' if tags else '',
                '</article></li>',
            ])
        parts.extend(['</ul>', '</section>'])
        sections.append("\n".join(parts))
    return "\n".join(sections)


def build(base_url, output):
    records = read_records()
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in [base_url, *(base_url + filename(record) for record in records)]:
        node = ET.SubElement(sitemap, "url")
        ET.SubElement(node, "loc").text = url
    ET.indent(sitemap)
    (output / "publications").mkdir(parents=True, exist_ok=True)
    for record in records:
        path = filename(record)
        (output / path).write_text(article_page(record, base_url + path), encoding="utf-8")
    stale = set((output / "publications").glob("*.html")) - {output / filename(r) for r in records}
    if stale:
        print("Review obsolete pages before deploying:", ", ".join(sorted(p.name for p in stale)))
    template = (ROOT / "templates/home.html").read_text(encoding="utf-8")
    canonical = f'<link rel="canonical" href="{escape(base_url)}">\n  ' + meta("og:url", base_url, "property")
    if (ROOT / "profile-photo.jpg").is_file():
        canonical += "\n  " + meta("og:image", base_url + "profile-photo.jpg", "property")
    else:
        template = re.sub(r'\s*<img class="profile-photo"[^>]+>', "", template, count=1)
        template = template.replace('class="hero container"', 'class="hero hero-without-photo container"', 1)
    if not (ROOT / "favicon.svg").is_file():
        template = re.sub(r'^  <link rel="icon"[^>]+>\n', "", template, count=1, flags=re.M)
    home = template.replace("<!-- CANONICAL -->", canonical)
    home = home.replace("<!-- PUBLICATION_CATALOG -->", publication_catalog(records))
    (output / "index.html").write_text(home, encoding="utf-8")
    ET.ElementTree(sitemap).write(output / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base_url}sitemap.xml\n", encoding="utf-8")
    if output.resolve() != ROOT:
        for name in ("styles.css", "scripts.js", ".nojekyll", "profile-photo.jpg", "favicon.svg"):
            asset = ROOT / name
            if asset.is_file():
                shutil.copy2(asset, output / name)
        for verification in ROOT.glob("google*.html"):
            shutil.copy2(verification, output / verification.name)
    print(f"Generated {len(records)} publication pages and a sitemap with {len(records) + 1} URLs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("PUBLIC_SITE_URL") or
                        (ROOT / "site-url.txt").read_text(encoding="utf-8").strip())
    parser.add_argument("--output", type=Path, default=ROOT)
    options = parser.parse_args()
    base = options.base_url.rstrip("/") + "/"
    parsed = urlsplit(base)
    if not url_is_public(base) or parsed.query or parsed.fragment or parsed.username:
        parser.error("Use the public HTTPS site root or GitHub Pages project URL.")
    build(base, options.output)
