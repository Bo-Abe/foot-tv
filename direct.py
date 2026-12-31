"""Direct : scores, buteurs et compositions pendant les matchs, via l'API publique d'ESPN.

API non officielle et non documentée : elle peut changer sans préavis. Ce module est donc
facultatif. Si ESPN ne répond pas ou change de forme, data.json (football-data.org) reste la
source du site et rien d'autre n'est touché. Il écrit live.json à côté de data.json ; la page
superpose ses champs (status, score, goals, clock, lineups) à ceux du match de même clé.

  python direct.py            service permanent : dort hors des matchs, interroge toutes les 2 min pendant
  python direct.py --once     un seul passage
  python direct.py --check    les clubs de config.json sont-ils reconnus par ESPN ?
  python direct.py --cups     un passage sur le calendrier des coupes et de la Ligue Europa

Politesse envers ESPN : aucune requête hors de la fenêtre d'un match, une par compétition active et par
passage, une composition par match toutes les 5 min jusqu'à sa publication, arrêt de 10 min sur un 429.
"""
import json, os, re, sys, time, urllib.error
from datetime import datetime, timedelta, timezone

import update

DATA_FILE = update.DATA_FILE
LIVE_FILE = os.environ.get("LIVE_FILE") or os.path.join(os.path.dirname(DATA_FILE) or ".", "live.json")
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
# Nom de la compétition dans data.json -> code ESPN. Les coupes saisies à la main n'y figurent pas.
LEAGUES = {"Premier League": "eng.1", "Liga": "esp.1", "Bundesliga": "ger.1", "Ligue 1": "fra.1",
           "Serie A": "ita.1", "Ligue des champions": "uefa.champions"}
BEFORE = timedelta(minutes=75)    # les compositions sortent environ une heure avant
AFTER = timedelta(hours=3, minutes=30)
KEEP = timedelta(hours=36)        # un match reste dans live.json tant qu'il est récent
SUMMARY_EVERY = timedelta(minutes=5)
INTERVAL_ACTIVE = int(os.environ.get("DIRECT_ACTIVE_SECONDS", "120"))
INTERVAL_IDLE = int(os.environ.get("DIRECT_IDLE_SECONDS", "300"))
RATE_PAUSE = timedelta(minutes=10)
# Coupes et Ligue Europa, absentes de football-data.org (offre gratuite) : le calendrier vient d'ESPN, dans coupes.json,
# que update.py fusionne à data.json. Nom affiché dans la page -> code ESPN.
CUPS = {"Ligue Europa": "uefa.europa", "Ligue Conférence": "uefa.europa.conf", "Coupe d'Angleterre": "eng.fa",
        "Coupe de la Ligue anglaise": "eng.league_cup", "Coupe de France": "fra.coupe_de_france", "Coupe du Roi": "esp.copa_del_rey",
        "Coupe d'Allemagne": "ger.dfb_pokal", "Coupe d'Italie": "ita.coppa_italia", "Supercoupe d'Europe": "uefa.super_cup"}
LEAGUES.update(CUPS)      # le direct et les compositions s'appliquent aussi aux coupes
COUPES_FILE = os.environ.get("COUPES_FILE") or os.path.join(os.path.dirname(DATA_FILE) or ".", "coupes.json")
CUPS_EVERY = timedelta(hours=6)
CUPS_RETRY = timedelta(minutes=30)
NOT_PLAYED = ("POSTPONED", "CANCELED", "CANCELLED", "ABANDONED", "SUSPENDED", "FORFEIT")

_attempts = {}     # clé de match -> dernière demande de composition
_pause_until = [None]
_cups_at = [None]  # dernière actualisation du calendrier des coupes


def key(m):
    return f'{m["utc"]}|{m["match"]}'


def espn_time(s):
    for fmt in ("%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    raise ValueError(f"date ESPN illisible : {s}")


def fetch_json(url):
    return json.loads(update.get(url))


def same_team(side, names):
    """`side` (nom de data.json, parfois abrégé) désigne-t-il l'une de ces appellations ESPN ?"""
    a = update.norm(side)
    for name in names:
        b = update.norm(name or "")
        if not b:
            continue
        if a == b or a in b or b in a:
            return True
        for al in update.ALIASES.values():
            if any(x in a for x in al) and any(re.search(r"\b" + re.escape(x) + r"\b", b) for x in al):
                return True
    return False


def team_names(competitor):
    t = competitor.get("team") or {}
    return [t.get("displayName"), t.get("shortDisplayName"), t.get("name"), t.get("location")]


def orient(sides, competitors):
    """(nombre de côtés reconnus, concurrents rangés dans l'ordre de nos deux côtés) ; essaie les deux sens."""
    best = (0, None)
    for order in ((0, 1), (1, 0)):
        ours = [competitors[order[0]], competitors[order[1]]]
        n = sum(same_team(sides[i], team_names(ours[i])) for i in (0, 1))
        if n > best[0]:
            best = (n, ours)
    return best


def find_event(m, events):
    """L'évènement ESPN correspondant à un match de data.json, ou None si l'identification est douteuse."""
    sides = [s.strip() for s in m["match"].split(" – ")]
    if len(sides) != 2:
        return None
    kick = update.parse(m["utc"])
    found = []
    for ev in events:
        comp = (ev.get("competitions") or [{}])[0]
        cs = comp.get("competitors") or []
        if len(cs) != 2:
            continue
        gap = abs(espn_time(ev["date"]) - kick)
        if gap > timedelta(hours=3):
            continue
        n, ours = orient(sides, cs)
        if n:
            found.append((n, gap, ev, ours))
    if not found:
        return None
    found.sort(key=lambda f: (-f[0], f[1]))
    n, gap, ev, ours = found[0]
    # Un seul côté reconnu : accepté seulement si rien d'autre ne ressemble à ce match au même moment.
    if n == 1 and sum(1 for f in found if f[1] <= timedelta(minutes=30)) > 1:
        return None
    return ev, ours


def status_of(ev):
    st = ev.get("status") or {}
    t = st.get("type") or {}
    name = (t.get("name") or "").upper()
    if any(x in name for x in NOT_PLAYED):
        return None
    if t.get("state") == "in":
        return "PAUSED" if "HALFTIME" in name else "IN_PLAY"
    if t.get("state") == "post" and t.get("completed"):
        return "FINISHED"
    return None


def followed(m):
    """Le match concerne-t-il un club de config.json ? Les autres clubs des championnats portent une clé « t<nombre> » :
    leur score et leurs buteurs viennent du tableau de bord (un appel par championnat et par jour) ; compositions et
    remplacements, eux, coûtent un appel par match : réservés à vos clubs."""
    return any(not re.fullmatch(r"t\d+", t) for t in m.get("teams") or [])


def minute_of(clock):
    """« 90'+6' » -> « 90+6 » (le format de data.json)."""
    return ((clock or {}).get("displayValue") or "").replace("'+", "+").replace("'", "")


def minute_key(m):
    a, _, b = (m.get("min") or "").partition("+")
    try:
        return float(a or 0) + (float(b) / 100 if b else 0)
    except ValueError:
        return 0.0


def cards_of(ev, ids):
    """Cartons : {t: côté du joueur, k: yc|rc, p, min}."""
    out = []
    for d in ((ev.get("competitions") or [{}])[0].get("details") or []):
        kind = "rc" if d.get("redCard") else "yc" if d.get("yellowCard") else None
        who = (d.get("athletesInvolved") or [{}])[0].get("displayName")
        tid = (d.get("team") or {}).get("id")
        if kind and who and tid in ids and not d.get("shootout"):
            out.append(dict(t=ids.index(tid), k=kind, p=who, min=minute_of(d.get("clock"))))
    return out


def subs_of(summary, ids):
    """Remplacements : {t, k: sub, p: entrant, o: sortant, min}."""
    out = []
    for k in summary.get("keyEvents") or []:
        tid = (k.get("team") or {}).get("id")
        if (k.get("type") or {}).get("text") != "Substitution" or tid not in ids:
            continue
        names = [(x.get("athlete") or {}).get("displayName") for x in k.get("participants") or []]
        if len(names) < 2 or not all(names[:2]):
            continue
        inn, off = names[0], names[1]
        if f"{names[1]} replaces {names[0]}" in (k.get("text") or ""):   # le texte tranche si l'ordre des participants varie
            inn, off = names[1], names[0]
        out.append(dict(t=ids.index(tid), k="sub", p=inn, o=off, min=minute_of(k.get("clock"))))
    return out


def goals_of(ev, ids):
    """Buteurs au format de data.json : {t: côté qui marque (0 = premier nommé), p, min, k?}."""
    out = []
    for d in ((ev.get("competitions") or [{}])[0].get("details") or []):
        if not d.get("scoringPlay") or d.get("shootout"):
            continue
        who = (d.get("athletesInvolved") or [{}])[0]
        name = who.get("displayName")
        if not name:
            continue
        if d.get("ownGoal"):
            # Le but est crédité à l'adversaire du club du joueur.
            club = (who.get("team") or {}).get("id")
            if club not in ids:
                continue
            side = 1 - ids.index(club)
        else:
            tid = (d.get("team") or {}).get("id")
            if tid not in ids:
                continue
            side = ids.index(tid)
        g = dict(t=side, p=name, min=minute_of(d.get("clock")))
        if d.get("ownGoal"):
            g["k"] = "og"
        elif d.get("penaltyKick"):
            g["k"] = "pen"
        out.append(g)
    return out


def entry_of(ev, ours, now):
    ids = [c["team"]["id"] for c in ours]
    status = status_of(ev)
    e = {"upd": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    if status:
        e["status"] = status
        try:
            e["score"] = [int(ours[0]["score"]), int(ours[1]["score"])]
        except (KeyError, TypeError, ValueError):
            pass
        clock = (ev.get("status") or {}).get("displayClock")
        if clock and status != "FINISHED":
            e["clock"] = clock
        e["goals"] = goals_of(ev, ids)
        e["ev"] = cards_of(ev, ids)
    return e, ids


def parse_lineups(summary, ids):
    """[domicile, extérieur] -> {f: système, xi: [[n°, nom, poste]], sub: [[n°, nom]]} ; None tant que la composition n'est pas publiée."""
    def place(p):
        try:
            return int(p.get("formationPlace"))
        except (TypeError, ValueError):
            return 99
    sides = {}
    for r in summary.get("rosters") or []:
        tid = (r.get("team") or {}).get("id")
        if tid not in ids:
            continue
        players = r.get("roster") or []
        xi = sorted((p for p in players if p.get("starter")), key=place)
        if len(xi) < 11:
            return None
        name = lambda p: (p.get("athlete") or {}).get("displayName") or "?"
        sides[ids.index(tid)] = {
            "f": r.get("formation") or "",
            "xi": [[p.get("jersey") or "", name(p), (p.get("position") or {}).get("abbreviation") or ""] for p in xi],
            "sub": [[p.get("jersey") or "", name(p)] for p in players if not p.get("starter")]}
    return [sides[0], sides[1]] if len(sides) == 2 else None


def month_keys(now):
    """Les mois (AAAAMM) qui couvrent hier -> dans 31 jours : ESPN accepte un mois entier dans `dates`."""
    d, last, out = (now - timedelta(days=1)).replace(day=1), now + timedelta(days=31), []
    while d <= last:
        out.append(d.strftime("%Y%m"))
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


DOMESTIC = ("eng.1", "esp.1", "ger.1", "fra.1", "ita.1")


def resolve_club(name, teams, usual=""):
    """L'équipe ESPN de `name` parmi `teams` : nom identique, puis nom d'usage (config.json, « Lens »), puis inclusion, puis alias.
    None si aucune ou ambiguë. L'inclusion seule se trompe : « racing » (Racing Santander) est contenu dans « Racing Club de Lens »."""
    a, u = update.norm(name), update.norm(usual)
    names = lambda t: [update.norm(x) for x in (t.get("displayName"), t.get("shortDisplayName"), t.get("name"), t.get("location")) if x]
    for test in (lambda t: a in names(t),
                 lambda t: bool(u) and u in names(t),
                 lambda t: any(a in b or b in a for b in names(t)),
                 lambda t: same_team(name, [t.get("displayName"), t.get("shortDisplayName"), t.get("name"), t.get("location")])):
        hit = [t for t in teams if test(t)]
        if len(hit) == 1:
            return hit[0]["id"]
        if len(hit) > 1:
            return None
    return None


def club_ids(cfg, fetch=fetch_json):
    """{identifiant d'équipe ESPN: clé du club dans config.json}. Un club garde le même identifiant dans toutes les compétitions ;
    son nom, lui, prête à confusion en coupe (« US Marseille » n'est pas l'OM, « Lillestrom » n'est pas Lille)."""
    teams = []
    for code in DOMESTIC:
        teams += [t["team"] for t in fetch(f"{BASE}/{code}/teams")["sports"][0]["leagues"][0]["teams"]]
    found = {resolve_club(v, teams, cfg.get("names", {}).get(k, "")): k for k, v in cfg["teams"].items()}
    found.pop(None, None)
    return found


def cup_entry(cfg, name, ev, idmap):
    """Un match de coupe, au format de data.json, s'il concerne un club de config.json (reconnu par son identifiant ESPN)."""
    comp = (ev.get("competitions") or [{}])[0]
    cs = comp.get("competitors") or []
    if len(cs) != 2:
        return None
    ids = list(dict.fromkeys(idmap[c["team"]["id"]] for c in cs if (c.get("team") or {}).get("id") in idmap))
    if not ids:
        return None
    cs = sorted(cs, key=lambda c: c.get("homeAway") != "home")      # domicile en premier, comme football-data
    nm = lambda c: ((c.get("team") or {}).get("shortDisplayName") or (c.get("team") or {}).get("displayName") or "?").strip()
    return dict(utc=espn_time(ev["date"]).strftime("%Y-%m-%dT%H:%M:%SZ"), timeTbc=comp.get("timeValid") is False,
                match=f"{nm(cs[0])} – {nm(cs[1])}", teams=ids, comp=name, fr=[], uk=[], es=[], it=[], us=[],
                blackout=False, confirmed=[])


def cup_calendar(cfg, now=None, fetch=fetch_json):
    """(matchs, complet) : les matchs de coupe de vos clubs, hier -> +31 jours. Complet vaut False si un appel a échoué :
    on ne remplace alors pas coupes.json, qui perdrait des matchs."""
    now = now or datetime.now(timezone.utc)
    lo, hi, seen, out, complete = now - timedelta(days=1), now + timedelta(days=31), set(), [], True
    try:
        idmap = club_ids(cfg, fetch)
    except Exception as e:
        print(f"Clubs ESPN indisponibles : {e}")
        return [], False
    for name, code in CUPS.items():
        for month in month_keys(now):
            try:
                events = fetch(f"{BASE}/{code}/scoreboard?dates={month}&limit=300").get("events") or []
            except Exception as e:
                print(f"Calendrier {name} {month} indisponible : {e}")
                complete = False
                continue
            for ev in events:
                m = cup_entry(cfg, name, ev, idmap)
                if m and lo <= update.parse(m["utc"]) <= hi and (m["utc"], m["match"]) not in seen:
                    seen.add((m["utc"], m["match"]))
                    out.append(m)
    return sorted(out, key=lambda m: m["utc"]), complete


def refresh_cups(now, fetch=fetch_json):
    """Actualise coupes.json toutes les 6 h (30 min après un échec). Renvoie True si le fichier a été réécrit."""
    if _cups_at[0] is not None and now - _cups_at[0] < CUPS_EVERY:
        return False
    cfg = read_json("config.json", None)
    if not cfg:
        return False
    matches, complete = cup_calendar(cfg, now, fetch)
    _cups_at[0] = now if complete else now - CUPS_EVERY + CUPS_RETRY
    if complete:
        save(COUPES_FILE, {"generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "matches": matches})
    return complete


def read_json(path, default):
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def run_once(now=None, fetch=fetch_json):
    """Un passage. Renvoie True s'il y avait un match à suivre (le service s'accélère alors)."""
    now = now or datetime.now(timezone.utc)
    matches = (read_json(DATA_FILE, {}) or {}).get("matches") or []
    prev = (read_json(LIVE_FILE, {}) or {}).get("matches") or {}
    live = {k: v for k, v in prev.items()
            if now - update.parse(k.split("|")[0]) <= KEEP}

    paused = _pause_until[0] is not None and now < _pause_until[0]
    active = [m for m in matches
              if m.get("comp") in LEAGUES and not m.get("timeTbc")
              and update.parse(m["utc"]) - BEFORE <= now <= update.parse(m["utc"]) + AFTER
              and live.get(key(m), {}).get("status") != "FINISHED"]

    if active and not paused:
        try:
            events = {}   # code ESPN -> évènements des jours utiles
            for m in active:
                code, kick = LEAGUES[m["comp"]], update.parse(m["utc"])
                days = {kick.strftime("%Y%m%d")}
                if kick.hour < 8:
                    days.add((kick - timedelta(days=1)).strftime("%Y%m%d"))
                for day in sorted(days):
                    if (code, day) not in events:
                        events[(code, day)] = fetch(f"{BASE}/{code}/scoreboard?dates={day}").get("events") or []
            for m in active:
                code = LEAGUES[m["comp"]]
                pool = [ev for (c, _), evs in events.items() if c == code for ev in evs]
                hit = find_event(m, pool)
                if not hit:
                    continue
                ev, ours = hit
                entry, ids = entry_of(ev, ours, now)
                k = key(m)
                old = live.get(k, {})
                if "lineups" in old:
                    entry["lineups"] = old["lineups"]
                subs = [x for x in old.get("ev", []) if x.get("k") == "sub"]
                # Le résumé donne les compositions (une fois publiées) et les remplacements (pendant le match, et une dernière fois à la fin).
                waiting = followed(m) and "lineups" not in entry and now - _attempts.get(k, datetime.min.replace(tzinfo=timezone.utc)) >= SUMMARY_EVERY
                if waiting or (followed(m) and entry.get("status") in ("IN_PLAY", "PAUSED", "FINISHED")):
                    _attempts[k] = now
                    try:
                        summary = fetch(f"{BASE}/{code}/summary?event={ev['id']}")
                        if "lineups" not in entry:
                            lu = parse_lineups(summary, ids)
                            if lu:
                                entry["lineups"] = lu
                        subs = subs_of(summary, ids) or subs
                    except Exception as e:
                        print(f"Résumé indisponible pour {m['match']} : {e}")
                events = sorted(entry.get("ev", []) + subs, key=minute_key)
                if events:
                    entry["ev"] = events
                else:
                    entry.pop("ev", None)
                live[k] = entry
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _pause_until[0] = now + RATE_PAUSE
            print(f"ESPN : HTTP {e.code}")
        except Exception as e:
            print(f"ESPN indisponible : {e}")

    save(LIVE_FILE, {"generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "matches": live})
    return bool(active)


def check_teams():
    """Chaque club de config.json est-il reconnu par ESPN, et sans ambiguïté dans sa compétition ? (python direct.py --check)"""
    cfg = json.load(open("config.json", encoding="utf8"))
    seen = {k: [] for k in cfg["teams"]}
    for code in sorted(set(LEAGUES.values()) - set(CUPS.values())):
        teams = [t["team"] for t in fetch_json(f"{BASE}/{code}/teams")["sports"][0]["leagues"][0]["teams"]]
        for k, v in cfg["teams"].items():
            hit = [t["displayName"] for t in teams if same_team(v, [t.get("displayName"), t.get("shortDisplayName"), t.get("name"), t.get("location")])]
            if len(hit) > 1:
                print(f"AMBIGU  {k} ({v}) dans {code} : {hit}")
            seen[k] += hit
    missing = [k for k, v in seen.items() if not v]
    for k in missing:
        print(f"ABSENT  {k} ({cfg['teams'][k]}) : aucun club reconnu par ESPN")
    print(f"{len(seen) - len(missing)}/{len(seen)} clubs reconnus")
    return not missing


def main():
    if "--check" in sys.argv:
        sys.exit(0 if check_teams() else 1)
    if "--cups" in sys.argv:
        _cups_at[0] = None
        print("coupes : calendrier écrit" if refresh_cups(datetime.now(timezone.utc)) else "coupes : incomplet, fichier inchangé")
        return
    if "--once" in sys.argv:
        print("actif" if run_once() else "rien à suivre")
        return
    print("direct : démarré", flush=True)
    while True:
        try:
            refresh_cups(datetime.now(timezone.utc))
            active = run_once()
        except Exception as e:  # un passage raté ne doit jamais arrêter le service
            print(f"passage raté : {e}", flush=True)
            active = False
        time.sleep(INTERVAL_ACTIVE if active else INTERVAL_IDLE)


if __name__ == "__main__":
    main()
