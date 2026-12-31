"""Agenda iCalendar (.ics) : un fichier par match, et un flux par club auquel on peut s'abonner.

Les fichiers sont servis tels quels par nginx (/ics/). Chaque évènement porte une alarme 15 minutes avant
le coup d'envoi : c'est le rappel de match, fait par l'agenda du téléphone, sans serveur de notifications.
Les matchs dont l'heure n'est pas confirmée sont omis : on ne place pas dans un agenda une heure fausse.
"""
import os
from datetime import datetime, timedelta, timezone

COUNTRIES = {"fr": "France", "uk": "Royaume-Uni", "es": "Espagne", "it": "Italie", "us": "États-Unis"}
DURATION = timedelta(hours=2)
ALARM = "-PT15M"


def esc(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def fold(line):
    """RFC 5545 : 75 octets par ligne au plus, suites précédées d'une espace, sans couper un caractère UTF-8."""
    raw, out, limit = line.encode("utf8"), [], 75
    while len(raw) > limit:
        cut = limit
        while (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(raw[:cut].decode("utf8"))
        raw, limit = raw[cut:], 74
    out.append(raw.decode("utf8"))
    return "\r\n ".join(out)


def stamp(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def vevent(m, site, now):
    start = parse_utc(m["utc"])
    lines = [f'{label} : {", ".join(m[k])}' for k, label in COUNTRIES.items() if m.get(k)]
    description = "\n".join([m["comp"]] + lines + ([site] if site else []))
    out = ["BEGIN:VEVENT", f'UID:{m["uid"]}@foot-tv', f"DTSTAMP:{stamp(now)}", f"DTSTART:{stamp(start)}",
           f"DTEND:{stamp(start + DURATION)}", f'SUMMARY:{esc("⚽ " + m["match"])}', f"DESCRIPTION:{esc(description)}"]
    if site:
        out.append(f"URL:{site}")
    out += ["BEGIN:VALARM", f"TRIGGER:{ALARM}", "ACTION:DISPLAY", "DESCRIPTION:Coup d'envoi dans 15 minutes", "END:VALARM", "END:VEVENT"]
    return out


def calendar(name, matches, site, now):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Foot TV//FR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{esc(name)}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for m in matches:
        lines += vevent(m, site, now)
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(x) for x in lines) + "\r\n"


def schedulable(m):
    return bool(m.get("uid")) and not m.get("timeTbc")


def write_all(matches, names, outdir, site, now=None):
    """Écrit un fichier par match et un flux par club ; supprime les .ics devenus inutiles. Renvoie le nombre de fichiers."""
    now = now or datetime.now(timezone.utc)
    ok = sorted((m for m in matches if schedulable(m)), key=lambda m: m["utc"])
    files = {f'{m["uid"]}.ics': calendar("Foot TV · " + m["match"], [m], site, now) for m in ok}
    for club, name in names.items():
        mine = [m for m in ok if club in m.get("teams", [])]
        if mine:
            files[f"club-{club}.ics"] = calendar(f"Foot TV · {name}", mine, site, now)
    os.makedirs(outdir, exist_ok=True)
    for old in os.listdir(outdir):
        if old.endswith(".ics") and old not in files:
            os.remove(os.path.join(outdir, old))
    for fname, text in files.items():
        path = os.path.join(outdir, fname)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    return len(files)
