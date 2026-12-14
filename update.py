"""Met à jour docs/data.json : matchs (football-data.org) + chaînes (règles + programmes TV XMLTV)."""
import gzip, io, json, os, re, sys, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "foot-tv-famille", **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def norm(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()

# Mots qui désignent chaque équipe dans les grilles TV
ALIASES = {"Manchester United": ["man utd", "manchester united", "man united"], "Manchester City": ["man city", "manchester city"],
           "Paris Saint-Germain": ["psg", "paris saint-germain", "paris sg"], "Olympique de Marseille": ["marseille"],
           "Olympique Lyonnais": ["lyon"], "Racing Club de Lens": ["lens"], "Atlético de Madrid": ["atletico"],
           "FC Barcelona": ["barcelon", "barca"], "Arsenal FC": ["arsenal"], "Liverpool FC": ["liverpool"],
           "Chelsea": ["chelsea"],
           "Tottenham": ["tottenham", "spurs"],
           "Newcastle United": ["newcastle"],
           "Aston Villa": ["aston villa"],
           "Monaco": ["monaco"],
           "Lille": ["lille"],
           "Sevilla": ["sevilla", "seville"],
           "Athletic Club": ["athletic"],
           "Villarreal": ["villarreal"],
           "Borussia Dortmund": ["dortmund", "bvb"],
           "Leverkusen": ["leverkusen"],
           "RB Leipzig": ["leipzig"],
           "Eintracht Frankfurt": ["frankfurt", "francfort"],
           "Juventus": ["juventus", "juve"],
           "AC Milan": ["milan"],
           "Internazionale": ["inter"],
           "Napoli": ["napoli"],
           "AS Roma": ["roma"],
           "Lazio": ["lazio"],
           "Atalanta": ["atalanta"],
           "Real Sociedad": ["sociedad"]}

def parse(u):
    return datetime.strptime(u, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

def fixtures(cfg, token, start, end):
    out = []
    for code, comp in cfg["competitions"].items():
        url = f"https://api.football-data.org/v4/competitions/{code}/matches?dateFrom={start}&dateTo={end}"
        for m in json.loads(get(url, {"X-Auth-Token": token}))["matches"]:
            home, away = m["homeTeam"], m["awayTeam"]
            names = [home.get("name") or "", away.get("name") or ""]
            ids = [k for k, v in cfg["teams"].items() if any(v in n for n in names)]
            if not ids or m["status"] in ("POSTPONED", "CANCELLED"):
                continue
            local = parse(m["utcDate"]).astimezone(ZoneInfo("Europe/London"))
            blackout = code == "PL" and local.weekday() == 5 and local.hour == 15
            out.append(dict(utc=m["utcDate"], timeTbc=m["status"] == "SCHEDULED",
                match=f'{home.get("shortName") or names[0]} – {away.get("shortName") or names[1]}',
                teams=ids, comp=comp["name"], fr=comp["fr"], uk=[] if blackout else comp["uk"],
                es=comp["es"], it=comp.get("it", []), us=comp.get("us", []), blackout=blackout, confirmed=[]))
    return out

def enrich(matches, cfg, country, xml):
    """Remplace la chaîne probable par celle du programme TV quand les deux équipes y figurent."""
    root = ET.fromstring(xml)
    names = {c.get("id"): c.findtext("display-name") or c.get("id") for c in root.findall("channel")}
    wanted = re.compile(cfg["sportChannels"], re.I)
    progs = []
    for p in root.findall("programme"):
        ch = names.get(p.get("channel"), p.get("channel"))
        if not wanted.search(ch):
            continue
        start = datetime.strptime(p.get("start"), "%Y%m%d%H%M%S %z")
        progs.append((start, ch, norm(f'{p.findtext("title") or ""} {p.findtext("sub-title") or ""}')))
    for m in matches:
        sides = [s.strip() for s in m["match"].split(" – ")]
        if len(sides) != 2:
            continue
        def words(side):
            for full, al in ALIASES.items():
                if any(a in norm(side) for a in al) or norm(side) in norm(full):
                    return al
            return [norm(side)]
        a, b = words(sides[0]), words(sides[1])
        kick = parse(m["utc"])
        found = sorted({ch for start, ch, txt in progs
                        if abs(start - kick) <= timedelta(minutes=45)
                        and any(w in txt for w in a) and any(w in txt for w in b)})
        if found:
            m[country] = found[:3]
            m.setdefault("confirmed", []).append(country)

def main():
    cfg = json.load(open("config.json", encoding="utf8"))
    token = os.environ.get("FOOTBALL_DATA_TOKEN")
    if not token:
        sys.exit("FOOTBALL_DATA_TOKEN manquant")
    now = datetime.now(timezone.utc)
    start, end = now.date(), (now + timedelta(days=31)).date()
    matches = fixtures(cfg, token, start, end)  # en cas d'erreur, l'ancien data.json reste en place
    extras = json.load(open("extras.json", encoding="utf8"))
    matches += [e for e in extras if start <= parse(e["utc"]).date() <= end]
    for country, url in cfg["epg"].items():
        try:
            enrich(matches, cfg, country, gzip.decompress(get(url)))
        except Exception as e:
            print(f"Programme TV {country} indisponible : {e}")
    matches.sort(key=lambda m: m["utc"])
    json.dump(dict(updated=str(start), teams=cfg["names"], matches=matches),
              open("docs/data.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print(len(matches), "matchs")

if __name__ == "__main__":
    main()
