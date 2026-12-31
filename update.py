"""Met à jour docs/data.json : matchs (football-data.org) + chaînes (règles + programmes TV XMLTV)."""
import gzip, io, json, os, re, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# Où lire et écrire data.json : docs/data.json par défaut (GitHub Pages), un volume sur le VPS.
DATA_FILE = os.environ.get("DATA_FILE", "docs/data.json")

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
            entry = dict(utc=m["utcDate"], timeTbc=m["status"] == "SCHEDULED",
                match=f'{home.get("shortName") or names[0]} – {away.get("shortName") or names[1]}',
                teams=ids, comp=comp["name"], fr=comp["fr"], uk=[] if blackout else comp["uk"],
                es=comp["es"], it=comp.get("it", []), us=comp.get("us", []), blackout=blackout, confirmed=[])
            if m["status"] in ("FINISHED", "IN_PLAY", "PAUSED"):
                ft = (m.get("score") or {}).get("fullTime") or {}
                if ft.get("home") is not None and ft.get("away") is not None:
                    entry.update(status=m["status"], score=[ft["home"], ft["away"]], _id=m["id"], _home=home.get("id"))
            out.append(entry)
    return out

def add_goals(matches, token, old, limit=8):
    """Buteurs des matchs terminés (1 appel par match, réutilise l'ancien data.json). Facultatif : une erreur est ignorée."""
    done = 0
    for m in matches:
        if m.get("status") != "FINISHED" or "_id" not in m:
            continue
        cached = old.get((m["utc"], m["match"]))
        if cached is not None:
            m["goals"] = cached
            continue
        if done >= limit:
            continue
        done += 1
        try:
            time.sleep(6.5)  # offre gratuite : 10 appels par minute
            detail = json.loads(get(f"https://api.football-data.org/v4/matches/{m['_id']}", {"X-Auth-Token": token}))
            goals = []
            for g in detail.get("goals") or []:
                who = (g.get("scorer") or {}).get("name")
                if not who:
                    continue
                minute = f'{g.get("minute")}' + (f'+{g["injuryTime"]}' if g.get("injuryTime") else "")
                kind = {"PENALTY": "pen", "OWN": "og"}.get(g.get("type"))
                goals.append(dict(t=0 if (g.get("team") or {}).get("id") == m.get("_home") else 1,
                                  p=who, min=minute, **({"k": kind} if kind else {})))
            m["goals"] = goals
        except Exception as e:
            print(f"Buteurs indisponibles pour {m['match']} : {e}")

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
        hits = [(start, ch) for start, ch, txt in progs
                if abs(start - kick) <= timedelta(minutes=45)
                and any(w in txt for w in a) and any(w in txt for w in b)]
        found = sorted({ch for _, ch in hits})
        if found:
            m[country] = found[:3]
            m.setdefault("confirmed", []).append(country)
            # heure réelle du programme (UTC), affichée dans la bulle des chaînes
            m.setdefault("at", {})[country] = min(s for s, _ in hits).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def check_teams(cfg, token):
    """Contrôle : chaque club de config.json est-il reconnu, et une seule fois par compétition ? (python update.py --check)"""
    seen = {k: [] for k in cfg["teams"]}
    for code in cfg["competitions"]:
        time.sleep(6.5)  # offre gratuite : 10 appels par minute
        teams = json.loads(get(f"https://api.football-data.org/v4/competitions/{code}/teams", {"X-Auth-Token": token}))["teams"]
        for k, v in cfg["teams"].items():
            hit = [t["name"] for t in teams if v in (t.get("name") or "")]
            if len(hit) > 1:
                print(f"AMBIGU  {k} ({v}) dans {code} : {hit}")
            seen[k] += hit
    missing = [k for k, v in seen.items() if not v]
    for k in missing:
        print(f"ABSENT  {k} ({cfg['teams'][k]}) : aucun club reconnu, corriger config.json")
    print(f"{len(seen) - len(missing)}/{len(seen)} clubs reconnus")
    return not missing

def main():
    cfg = json.load(open("config.json", encoding="utf8"))
    token = os.environ.get("FOOTBALL_DATA_TOKEN")
    if not token:
        sys.exit("FOOTBALL_DATA_TOKEN manquant")
    if "--check" in sys.argv:
        sys.exit(0 if check_teams(cfg, token) else 1)
    now = datetime.now(timezone.utc)
    start, end = now.date(), (now + timedelta(days=31)).date()
    matches = fixtures(cfg, token, start - timedelta(days=1), end)  # en cas d'erreur, l'ancien data.json reste en place
    try:
        old = {(o["utc"], o["match"]): o["goals"] for o in json.load(open(DATA_FILE, encoding="utf8"))["matches"] if "goals" in o}
    except Exception:
        old = {}
    if cfg.get("goals"):  # buteurs : offre payante de football-data.org uniquement (désactivé par défaut)
        add_goals(matches, token, old)
    for m in matches:
        m.pop("_id", None)
        m.pop("_home", None)
    extras = json.load(open("extras.json", encoding="utf8"))
    matches += [e for e in extras if start <= parse(e["utc"]).date() <= end]
    for country, url in cfg["epg"].items():
        try:
            enrich(matches, cfg, country, gzip.decompress(get(url)))
        except Exception as e:
            print(f"Programme TV {country} indisponible : {e}")
    matches.sort(key=lambda m: m["utc"])
    doc = dict(updated=str(start), teams=cfg["names"], matches=matches)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:  # l'horodatage ne change que si les données changent (évite un commit à chaque exécution)
        previous = json.load(open(DATA_FILE, encoding="utf8"))
        if {k: v for k, v in previous.items() if k != "generatedAt"} == doc:
            stamp = previous.get("generatedAt", stamp)
    except Exception:
        pass
    # Écriture atomique : le serveur web lit ce fichier pendant qu'on le remplace.
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump({**doc, "generatedAt": stamp}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)
    print(len(matches), "matchs")

if __name__ == "__main__":
    main()
