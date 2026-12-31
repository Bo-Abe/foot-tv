"""Met à jour docs/data.json : matchs (football-data.org) + chaînes (règles + programmes TV XMLTV)."""
import gzip, hashlib, io, json, os, re, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import ics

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
           "Real Sociedad": ["sociedad"],
           "1. FC Köln": ["koln", "cologne"], "Hamburger SV": ["hsv", "hamburg"]}

def parse(u):
    return datetime.strptime(u, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

PAUSE = 6.5  # offre gratuite de football-data.org : 10 appels par minute

def team_key(cfg, t):
    """La clé d'un club : celle de config.json s'il y figure, sinon « t<identifiant football-data> ». None si l'API n'en donne pas."""
    for k, v in cfg["teams"].items():
        if v in (t.get("name") or ""):
            return k
    return f't{t["id"]}' if t.get("id") is not None else None

def fixtures(cfg, token, start, end, clubs=None):
    """Les matchs à afficher. Compétitions marquées `all` (les 5 championnats et la Ligue des champions) : tous les matchs, et tous
    les clubs (clés « t123 » pour ceux qui ne sont pas dans config.json). Les autres : seulement les matchs d'un club de config.json.
    `clubs`, s'il est donné, se remplit de {clé: (nom court, pays)} pour les clubs hors config.json."""
    out = []
    for n, (code, comp) in enumerate(cfg["competitions"].items()):
        if n:
            time.sleep(PAUSE)
        url = f"https://api.football-data.org/v4/competitions/{code}/matches?dateFrom={start}&dateTo={end}"
        for m in json.loads(get(url, {"X-Auth-Token": token}))["matches"]:
            home, away = m["homeTeam"], m["awayTeam"]
            names = [home.get("name") or "", away.get("name") or ""]
            keys = [team_key(cfg, home), team_key(cfg, away)]
            if comp.get("all"):
                ids = [k for k in keys if k]
                if clubs is not None:
                    for t, k in ((home, keys[0]), (away, keys[1])):
                        if k and k.startswith("t") and k not in cfg["teams"]:
                            clubs.setdefault(k, (team_name(t) or t.get("name") or k, comp.get("group") or comp["name"]))  # 1er groupe : le pays
            else:
                ids = [k for k in keys if k and k in cfg["teams"]]
            if not ids or m["status"] in ("POSTPONED", "CANCELLED"):
                continue
            local = parse(m["utcDate"]).astimezone(ZoneInfo("Europe/London"))
            blackout = code == "PL" and local.weekday() == 5 and local.hour == 15
            entry = dict(uid=f'fd{m["id"]}', utc=m["utcDate"], timeTbc=m["status"] == "SCHEDULED",
                match=f'{home.get("shortName") or names[0]} – {away.get("shortName") or names[1]}',
                teams=ids, comp=comp["name"], fr=comp["fr"], uk=[] if blackout else comp["uk"],
                es=comp["es"], it=comp.get("it", []), us=comp.get("us", []), blackout=blackout, confirmed=[])
            if m["status"] in ("FINISHED", "IN_PLAY", "PAUSED"):
                ft = (m.get("score") or {}).get("fullTime") or {}
                if ft.get("home") is not None and ft.get("away") is not None:
                    entry.update(status=m["status"], score=[ft["home"], ft["away"]], _id=m["id"], _home=home.get("id"))
            out.append(entry)
    return out

def team_name(t):
    """Le nom qui sert à la fois dans « Équipe – Équipe » (match) et dans la forme : les deux doivent coïncider."""
    return t.get("shortName") or t.get("name") or ""

def form_by_team(finished, last=5):
    """{équipe: [[V|N|D, adversaire, buts pour, buts contre, d|e, date], ...]} : ses `last` derniers matchs terminés,
    du plus ancien au plus récent. d = à domicile, e = à l'extérieur. Résultat à la fin du temps de jeu (hors tirs au but)."""
    games = {}
    for m in finished:
        ft = (m.get("score") or {}).get("fullTime") or {}
        if m.get("status") != "FINISHED" or ft.get("home") is None or ft.get("away") is None:
            continue
        h, a, day = team_name(m["homeTeam"]), team_name(m["awayTeam"]), m["utcDate"][:10]
        for me, opp, gf, ga, loc in ((h, a, ft["home"], ft["away"], "d"), (a, h, ft["away"], ft["home"], "e")):
            games.setdefault(me, []).append((m["utcDate"], ["V" if gf > ga else "D" if gf < ga else "N", opp, gf, ga, loc, day]))
    return {t: [g for _, g in sorted(v, key=lambda x: x[0])[-last:]] for t, v in games.items()}

def rank_by_team(standings):
    """{équipe: [rang, points, matchs joués]} depuis /standings (tableaux TOTAL : le classement général)."""
    out = {}
    for st in standings.get("standings") or []:
        if st.get("type") != "TOTAL":
            continue
        for row in st.get("table") or []:
            out[team_name(row["team"])] = [row["position"], row["points"], row["playedGames"]]
    return out

def table_rows(standings, cfg):
    """Le classement complet : [{g: groupe ou None, rows: [[rang, clé, nom, joués, V, N, D, buts pour, buts contre, points]]}].
    La clé relie la ligne à la sélection d'équipes de la page ; elle manque pour un club qui ne joue pas dans nos championnats."""
    tables = [st for st in standings.get("standings") or [] if st.get("type") == "TOTAL"]
    out = []
    for st in tables:
        rows = [[r["position"], team_key(cfg, r["team"]), team_name(r["team"]), r.get("playedGames", 0), r.get("won", 0), r.get("draw", 0),
                 r.get("lost", 0), r.get("goalsFor", 0), r.get("goalsAgainst", 0), r.get("points", 0)] for r in st.get("table") or []]
        if rows:
            out.append({"g": (st.get("group") or None) if len(tables) > 1 else None, "rows": rows})
    return out

def h2h_between(finished, a, b, last=3):
    """Les `last` derniers matchs terminés entre a et b cette saison, du plus ancien au plus récent : [date, domicile, extérieur, buts dom., buts ext.]."""
    games = []
    for m in finished:
        ft = (m.get("score") or {}).get("fullTime") or {}
        if m.get("status") != "FINISHED" or ft.get("home") is None or ft.get("away") is None:
            continue
        h, x = team_name(m["homeTeam"]), team_name(m["awayTeam"])
        if {h, x} == {a, b}:
            games.append((m["utcDate"], [m["utcDate"][:10], h, x, ft["home"], ft["away"]]))
    return [g for _, g in sorted(games)[-last:]]

def merge_extras(matches, extras, cups, start, end):
    """Les matchs à ajouter à `matches` : ceux de extras.json (saisis à la main, avec leurs chaînes), puis ceux du calendrier ESPN
    (coupes.json). Un club ne joue qu'un match par jour : un match ESPN du même jour et du même club qu'un match déjà connu est
    un doublon (« Nottingham Forest » dans extras.json, « Nottm Forest » chez ESPN), il est écarté."""
    day = lambda m: (m["utc"][:10], tuple(sorted(m.get("teams") or [])))
    known = {(x["utc"], x["match"]) for x in matches}
    taken = {day(x) for x in matches if x.get("teams")}
    out = []
    for source in (extras, cups):
        gained = set()
        for e in source:
            if not start - timedelta(days=1) <= parse(e["utc"]).date() <= end or (e["utc"], e["match"]) in known:
                continue
            if source is cups and day(e) in taken:
                continue
            out.append(e)
            known.add((e["utc"], e["match"]))        # le même match deux fois dans une source : une seule entrée
            if e.get("teams"):
                gained.add(day(e))
        taken |= gained
    return out


def fetch_season(cfg, token, comps):
    """{compétition: {finished, form, table}} : un appel pour les matchs terminés (forme et face-à-face), un pour le classement.
    Une compétition en erreur vaut None (on garde alors les anciennes données) ; le classement est facultatif."""
    out = {}
    for code, comp in cfg["competitions"].items():
        if comp["name"] not in comps:
            continue
        base = f"https://api.football-data.org/v4/competitions/{code}"
        try:
            time.sleep(PAUSE)
            finished = json.loads(get(base + "/matches?status=FINISHED", {"X-Auth-Token": token}))["matches"]
        except Exception as e:
            print(f"Saison indisponible pour {comp['name']} : {e}")
            out[comp["name"]] = None
            continue
        table, tables = {}, []
        try:
            time.sleep(PAUSE)
            standings = json.loads(get(base + "/standings", {"X-Auth-Token": token}))
            table = rank_by_team(standings)
            tables = table_rows(standings, cfg)
        except Exception as e:
            print(f"Classement indisponible pour {comp['name']} : {e}")
        out[comp["name"]] = dict(finished=finished, form=form_by_team(finished), table=table, tables=tables)
    return out

SEASON_FIELDS = ("form", "rank", "h2h")

def attach_season(matches, season, old):
    """Ajoute form (5 derniers matchs), rank (rang, points, joués) et h2h (face-à-face) : une entrée par équipe, dans l'ordre du match.
    Pour une compétition dont l'API a échoué (ou si season vaut None), reprend les données de la mise à jour précédente."""
    for m in matches:
        sides = [x.strip() for x in m["match"].split(" – ")]
        s = (season or {}).get(m["comp"])
        if s is not None and len(sides) == 2:
            got = {"form": [s["form"].get(x, []) for x in sides],
                   "rank": [s["table"].get(x) for x in sides],
                   "h2h": h2h_between(s["finished"], sides[0], sides[1])}
            got["form"] = got["form"] if any(got["form"]) else None
            got["rank"] = got["rank"] if any(got["rank"]) else None
            got["h2h"] = got["h2h"] or None
        else:
            got = old.get((m["utc"], m["match"])) or {}
        for k in SEASON_FIELDS:
            if got.get(k):
                m[k] = got[k]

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
    clubs = {}
    matches = fixtures(cfg, token, start - timedelta(days=1), end, clubs)  # en cas d'erreur, l'ancien data.json reste en place
    old_standings = {}
    try:
        previous_doc = json.load(open(DATA_FILE, encoding="utf8"))
        old_standings = previous_doc.get("standings") or {}
        previous_matches = previous_doc["matches"]
        old = {(o["utc"], o["match"]): o["goals"] for o in previous_matches if "goals" in o}
        old_season = {(o["utc"], o["match"]): {k: o[k] for k in SEASON_FIELDS if k in o} for o in previous_matches}
    except Exception:
        old, old_season = {}, {}
    try:  # facultatif : une erreur garde les anciennes données, la mise à jour continue
        season = fetch_season(cfg, token, {m["comp"] for m in matches})
    except Exception as e:
        print(f"Saison indisponible : {e}")
        season = None
    attach_season(matches, season, old_season)
    if cfg.get("goals"):  # buteurs : offre payante de football-data.org uniquement (désactivé par défaut)
        add_goals(matches, token, old)
    for m in matches:
        m.pop("_id", None)
        m.pop("_home", None)
    extras = json.load(open("extras.json", encoding="utf8"))
    # Coupes et Ligue Europa : calendrier tenu par direct.py (ESPN), dans coupes.json à côté de data.json.
    try:
        with open(os.path.join(os.path.dirname(DATA_FILE) or ".", "coupes.json"), encoding="utf8") as f:
            cups = json.load(f).get("matches") or []
    except Exception:
        cups = []
    matches += merge_extras(matches, extras, cups, start, end)
    for m in matches:  # identifiant stable de l'agenda pour les matchs saisis à la main
        m.setdefault("uid", "x" + hashlib.sha1(f'{m["utc"]}|{m["match"]}'.encode()).hexdigest()[:10])
    for country, url in cfg["epg"].items():
        try:
            enrich(matches, cfg, country, gzip.decompress(get(url)))
        except Exception as e:
            print(f"Programme TV {country} indisponible : {e}")
    matches.sort(key=lambda m: m["utc"])
    names = {**{k: v[0] for k, v in clubs.items()}, **cfg["names"]}
    groups = {}
    for k, (name, group) in clubs.items():
        groups.setdefault(group, []).append(k)
    groups = {g: sorted(ks, key=lambda k: norm(names[k])) for g, ks in sorted(groups.items())}
    standings = {}
    for comp in cfg["competitions"].values():   # classement complet : celui de la mise à jour précédente si l'API a échoué
        got = ((season or {}).get(comp["name"]) or {}).get("tables") or old_standings.get(comp["name"])
        if got:
            standings[comp["name"]] = got
    doc = dict(updated=str(start), teams=names, groups=groups, standings=standings, matches=matches)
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
    try:  # agenda : un fichier par match et par club (facultatif)
        n = ics.write_all(matches, names, os.environ.get("ICS_DIR") or os.path.join(os.path.dirname(DATA_FILE) or ".", "ics"),
                          os.environ.get("SITE_URL", "https://foot.sabaibo.com/"))
        print(n, "fichiers d'agenda")
    except Exception as e:
        print(f"Agenda indisponible : {e}")

if __name__ == "__main__":
    main()
