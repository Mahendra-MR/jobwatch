#!/usr/bin/env python3
"""Checks company career sites for new roles that match a profile and emails them. Runs on GitHub Actions."""
import json
import os
import re
import smtplib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from pathlib import Path

import yaml

ROOT = Path(__file__).parent
STATE = ROOT / "state" / "seen.json"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"
BENGALURU_ONLY = "Bengaluru"


def get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(15 * 2 ** attempt)


def city_regex(cities):
    parts = []
    for c in cities:
        parts.append("Bengaluru|Bangalore" if c.lower() in ("bengaluru", "bangalore") else re.escape(c))
    return "|".join(parts)


def load_profile():
    text = os.environ.get("PROFILE_YAML")
    if text:
        return yaml.safe_load(text)
    for name in ("profile.yml", "profile.example.yml"):
        path = ROOT / name
        if path.exists():
            return yaml.safe_load(path.read_text())
    raise SystemExit("No profile found")


def compile_any(patterns):
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I) if patterns else None


def title_ok(title, include, exclude):
    return bool(include and include.search(title)) and not (exclude and exclude.search(title))


def required_years(text):
    nums = [int(m.group(1)) for m in re.finditer(r"(\d+)\s*(?:\+|-|–|to)?\s*(?:\d+\s*)?(?:\+\s*)?years?", text, re.I)]
    return max(nums) if nums else None


def experience_ok(job, max_years):
    if max_years is None or "detail" not in job:
        return True
    try:
        html = get(job["detail"])
    except Exception:
        return True
    text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>", " ", html)
    start = text.lower().find("minimum qualifications")
    text = text[start:start + 1500] if start >= 0 else text[:6000]
    years = required_years(text)
    return years is None or years <= max_years


def fetch_workday(cfg, cities, terms):
    jobs = {}
    base = f"https://{cfg['host']}/wday/cxs/{cfg['tenant']}/{cfg['site']}/jobs"
    pattern = city_regex(cities)
    for term in terms[:2]:
        for offset in (0, 20):
            body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term}).encode()
            data = json.loads(get(base, body, {"content-type": "application/json"}))
            time.sleep(4)
            postings = data.get("jobPostings", [])
            for p in postings:
                path = p.get("externalPath", "")
                if re.search(pattern, path + " " + p.get("locationsText", ""), re.I):
                    jobs[f"{cfg['name']}:{path}"] = {
                        "company": cfg["name"], "title": p["title"],
                        "url": f"https://{cfg['host']}/en-US/{cfg['site']}{path}"}
            if len(postings) < 20:
                break
    return jobs


def fetch_oracle(cfg, cities, terms):
    jobs = {}
    pattern = cfg.get("location_regex") or city_regex(cities)
    location_ids = cfg.get("location_ids", {})
    for term in terms:
        finder = f"findReqs;siteNumber={cfg['site']},limit=50,keyword={urllib.parse.quote(term)}"
        for city in cities:
            if city in location_ids:
                finder += f",locationId={location_ids[city]}"
                break
        url = (f"https://{cfg['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
               f"?onlyData=true&expand=requisitionList&finder={finder}")
        data = json.loads(get(url))
        time.sleep(1)
        for r in data["items"][0].get("requisitionList", []):
            if re.search(pattern, r.get("PrimaryLocation") or "", re.I):
                jobs[f"{cfg['name']}:{r['Id']}"] = {
                    "company": cfg["name"], "title": r["Title"],
                    "url": f"{cfg.get('job_url_base') or 'https://' + cfg['host'] + '/hcmUI/CandidateExperience/en/sites/' + cfg['site'] + '/job'}/{r['Id']}"}
    return jobs


def fetch_ibm(cfg, cities, terms):
    jobs = {}
    pattern = city_regex(cities)
    for term in terms[:2]:
        body = json.dumps({
            "appId": "careers", "scopes": ["careers2"],
            "query": {"bool": {"must": [
                {"simple_query_string": {"query": term, "fields": ["title^3", "description^2", "body^1"]}},
                {"match": {"field_keyword_05": cfg.get("country", "India")}}]}},
            "size": 100, "from": 0, "sort": [{"dcdate": "desc"}],
            "_source": ["title", "url", "field_keyword_19"], "lang": "zz", "all": False}).encode()
        data = json.loads(get("https://www-api.ibm.com/search/api/v2", body, {"content-type": "application/json"}))
        for h in data.get("hits", {}).get("hits", []):
            src = h.get("_source", {})
            if src.get("url") and re.search(pattern, src.get("field_keyword_19") or "", re.I):
                jobs[f"{cfg['name']}:{src['url']}"] = {"company": cfg["name"], "title": src["title"], "url": src["url"]}
        time.sleep(1)
    return jobs


def fetch_greenhouse(cfg, cities, terms):
    jobs = {}
    pattern = city_regex(cities)
    data = json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{cfg['board']}/jobs"))
    for p in data.get("jobs", []):
        if re.search(pattern, (p.get("location") or {}).get("name", ""), re.I):
            jobs[f"{cfg['name']}:{p['id']}"] = {"company": cfg["name"], "title": p["title"], "url": p["absolute_url"]}
    return jobs


def fetch_google(cfg, cities, terms):
    jobs = {}
    for term in terms:
        for page in (1, 2):
            url = ("https://www.google.com/about/careers/applications/jobs/results/?location=Bengaluru%2C%20Karnataka%2C%20India"
                   f"&q={urllib.parse.quote(term)}&target_level=EARLY&target_level=MID&page={page}")
            for jid, slug in re.findall(r"jobs/results/(\d+)-([a-z0-9-]+)\?", get(url)):
                link = f"https://www.google.com/about/careers/applications/jobs/results/{jid}-{slug}"
                jobs[f"google:{jid}"] = {"company": "Google", "title": slug.replace("-", " ").title(), "url": link, "detail": link}
            time.sleep(1)
    return jobs


def fetch_deloitte(cfg, cities, terms):
    jobs = {}
    for term in terms:
        url = f"https://southasiacareers.deloitte.com/search/?q={urllib.parse.quote(term)}&locationsearch=Bengaluru&startrow=0"
        for m in re.finditer(r'class="jobTitle-link"\s+href="([^"]+)">([^<]+)<', get(url)):
            href, title = m.group(1), m.group(2).strip()
            full = "https://southasiacareers.deloitte.com" + href
            jobs[f"deloitte:{href.rstrip('/').split('/')[-1]}"] = {"company": "Deloitte", "title": title, "url": full, "detail": full}
        time.sleep(1)
    return jobs


def fetch_goldman(cfg, cities, terms):
    jobs = {}
    query = ("query GetRoles($searchQueryInput: RoleSearchQueryInput!) { roleSearch(searchQueryInput: $searchQueryInput) "
             "{ totalCount items { roleId jobTitle locations { city country } } } }")
    wanted = {c.lower() for c in cities}
    for page in (0, 1):
        body = {"operationName": "GetRoles", "query": query, "variables": {"searchQueryInput": {
            "page": {"pageSize": 100, "pageNumber": page}, "sort": {"sortStrategy": "RELEVANCE", "sortOrder": "DESC"},
            "filters": [], "experiences": ["PROFESSIONAL", "EARLY_CAREER"], "searchTerm": terms[0]}}}
        data = json.loads(get("https://api-higher.gs.com/gateway/api/v1/graphql", json.dumps(body).encode(),
                              {"content-type": "application/json"}))
        for it in data["data"]["roleSearch"]["items"]:
            if any((l["city"] or "").lower() in wanted for l in it["locations"]):
                jobs[f"gs:{it['roleId']}"] = {"company": "Goldman Sachs", "title": it["jobTitle"],
                                              "url": f"https://higher.gs.com/roles/{it['roleId'].split('_')[0]}"}
        time.sleep(1)
    return jobs


def fetch_apple(cfg, cities, terms):
    jobs = {}
    for term in terms:
        for page in (1, 2):
            url = f"https://jobs.apple.com/en-in/search?location=bangalore-BGS&search={urllib.parse.quote(term)}&page={page}"
            m = re.search(r'__staticRouterHydrationData = JSON.parse\("(.*?)"\);', get(url), re.S)
            if not m:
                continue
            loader = json.loads(json.loads('"' + m.group(1) + '"'))["loaderData"]
            for v in loader.values():
                if isinstance(v, dict) and "searchResults" in v:
                    for r in v["searchResults"]:
                        jobs[f"apple:{r['positionId']}"] = {
                            "company": "Apple", "title": r["postingTitle"],
                            "url": f"https://jobs.apple.com/en-in/details/{r['positionId']}/{r['transformedPostingTitle']}"}
            time.sleep(1)
    return jobs


FETCHERS = {"workday": fetch_workday, "greenhouse": fetch_greenhouse, "oracle": fetch_oracle, "google": fetch_google,
            "ibm": fetch_ibm, "deloitte": fetch_deloitte, "goldman": fetch_goldman, "apple": fetch_apple}
BENGALURU_ONLY_TYPES = {"google", "deloitte", "apple"}


def collect(companies, profile):
    cities = profile.get("cities", [BENGALURU_ONLY])
    terms = profile.get("search_terms", ["software engineer"])
    wanted = {c.lower() for c in profile.get("companies", [])}
    jobs, errors = {}, []
    for cfg in companies:
        name = cfg["name"]
        if wanted and name.lower() not in wanted:
            continue
        if cfg["type"] in BENGALURU_ONLY_TYPES and not any(c.lower() in ("bengaluru", "bangalore") for c in cities):
            errors.append(f"{name}: only Bengaluru is supported, skipped")
            continue
        try:
            jobs.update(FETCHERS[cfg["type"]](cfg, cities, terms))
        except Exception as e:
            errors.append(f"{name}: {e}")
        time.sleep(1)
    return jobs, errors


def find_matches(jobs, seen, profile):
    include = compile_any(profile.get("include", []))
    exclude = compile_any(profile.get("exclude", []))
    max_years = profile.get("max_years_required")
    return [j for k, j in jobs.items()
            if k not in seen and title_ok(j["title"], include, exclude) and experience_ok(j, max_years)]


def build_email(matches):
    lines = [f"{j['company']}: {j['title']}\n{j['url']}" for j in matches]
    html = "".join(f"<p><b>{j['company']}</b>: <a href=\"{j['url']}\">{j['title']}</a></p>" for j in matches)
    return "\n\n".join(lines), html


def send_email(matches):
    user, password, to = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD"), os.environ.get("NOTIFY_EMAIL")
    user, to = (user or "").strip(), (to or "").strip()
    password = "".join((password or "").split())
    if not (user and password and to):
        print("Email not configured (SMTP_USER, SMTP_PASSWORD, NOTIFY_EMAIL). Matches:")
        for j in matches:
            print(f"  {j['company']} | {j['title']} | {j['url']}")
        return False
    text, html = build_email(matches)
    msg = EmailMessage()
    msg["Subject"] = f"{len(matches)} new job{'s' if len(matches) != 1 else ''}: " + ", ".join(sorted({j['company'] for j in matches}))
    msg["From"], msg["To"] = user, to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    if host == "smtp.gmail.com" and len(password) != 16:
        raise SystemExit(f"SMTP_PASSWORD has {len(password)} characters but a Gmail app password has exactly 16 letters. Create a new one and paste only those 16 letters.")
    with smtplib.SMTP_SSL(host, 465, timeout=30) as s:
        s.login(user, password)
        s.send_message(msg)
    return True


def load_state():
    if not STATE.exists():
        return set(), set()
    data = json.loads(STATE.read_text())
    return set(data["seen"]), set(data["baselined"])


def save_state(seen, baselined):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"baselined": sorted(baselined), "seen": sorted(seen)}, indent=0))


def send_test():
    sample = [{"company": "jobwatch", "title": "Test alert: email is working", "url": "https://github.com/Mahendra-MR/jobwatch"}]
    print(f"test email sent={send_email(sample)}")


def main():
    if os.environ.get("SEND_TEST") == "1":
        return send_test()
    profile = load_profile()
    companies = yaml.safe_load((ROOT / "companies.yml").read_text())["companies"]
    seen, baselined = load_state()
    jobs, errors = collect(companies, profile)
    fetched = {j["company"] for j in jobs.values()}
    quiet = {k for k, j in jobs.items() if j["company"] not in baselined}
    matches = find_matches({k: j for k, j in jobs.items() if k not in quiet}, seen, profile)
    delivered = bool(matches) and send_email(matches)
    match_keys = {k for k, j in jobs.items() if j in matches}
    seen |= (set(jobs) - match_keys) | (match_keys if delivered else set())
    save_state(seen, baselined | fetched)
    print(f"seen={len(seen)} new_matches={len(matches)} emailed={delivered} errors={errors or 'none'}")


if __name__ == "__main__":
    sys.exit(main())
