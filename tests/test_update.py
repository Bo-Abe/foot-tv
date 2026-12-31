"""update.py de bout en bout, avec une fausse API : python -m unittest discover tests"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
import update

NOW = datetime.now(timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
team = lambda n: {"id": abs(hash(n)) % 9999, "name": n + " FC", "shortName": n}


def api_match(day, home, away, hg=None, ag=None, status="TIMED", mid=1):
    return {"id": mid, "utcDate": iso(day), "status": status, "homeTeam": team(home), "awayTeam": team(away),
            "score": {"fullTime": {"home": hg, "away": ag}}}


class Doublons(unittest.TestCase):
    def e(self, utc, match, teams, comp="X", **k):
        return dict(utc=utc, match=match, teams=teams, comp=comp, **k)

    def test_extras_gagnent_sur_le_calendrier_espn(self):
        extras = [self.e("2027-01-09T17:15:00Z", "Nottingham Forest – Liverpool", ["liv"], "FA Cup", uk=["TNT Sports 1"])]
        cups = [self.e("2027-01-09T17:15:00Z", "Nottm Forest – Liverpool", ["liv"], "Coupe d'Angleterre"),   # même match, autre graphie
                self.e("2027-01-13T20:00:00Z", "Milan – Monza", ["mil"], "Coupe d'Italie")]                  # vraie nouveauté
        out = update.merge_extras([], extras, cups, datetime(2027, 1, 1).date(), datetime(2027, 2, 1).date())
        self.assertEqual([m["match"] for m in out], ["Nottingham Forest – Liverpool", "Milan – Monza"])

    def test_pas_de_doublon_avec_les_matchs_de_l_api(self):
        api = [self.e("2027-01-09T17:00:00Z", "Lens – Auxerre", ["rcl"])]
        cups = [self.e("2027-01-09T17:00:00Z", "Lens – Auxerre", ["rcl"])]
        self.assertEqual(update.merge_extras(api, [], cups, datetime(2027, 1, 1).date(), datetime(2027, 2, 1).date()), [])

    def test_fenetre_de_dates(self):
        cups = [self.e("2027-03-09T17:00:00Z", "Lens – Auxerre", ["rcl"])]
        self.assertEqual(update.merge_extras([], [], cups, datetime(2027, 1, 1).date(), datetime(2027, 2, 1).date()), [])


def tzdata():
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo("Europe/London")
        return True
    except Exception:
        return False


@unittest.skipUnless(tzdata(), "pas de base de fuseaux horaires sur cette machine (Windows) : à lancer dans l'image Docker")
class DeBoutEnBout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (update.DATA_FILE, update.PAUSE, update.get, os.getcwd(), os.environ.get("FOOTBALL_DATA_TOKEN"), sys.argv)
        update.DATA_FILE = os.path.join(self.tmp.name, "data.json")
        update.PAUSE = 0
        os.environ["FOOTBALL_DATA_TOKEN"] = "factice"
        sys.argv = ["update.py"]
        os.chdir(ROOT)
        self.kick = NOW + timedelta(days=2)

    def tearDown(self):
        update.DATA_FILE, update.PAUSE, update.get, cwd, tok, sys.argv = self.old
        os.chdir(cwd)
        os.environ.pop("FOOTBALL_DATA_TOKEN", None) if tok is None else os.environ.__setitem__("FOOTBALL_DATA_TOKEN", tok)
        self.tmp.cleanup()

    def api(self, fail_standings=False):
        past = NOW - timedelta(days=30)
        def get(url, headers=None):
            if "epgshare" in url:
                raise OSError("hors ligne")
            if "/standings" in url:
                if fail_standings:
                    raise OSError("429")
                row = lambda n, pos, pts: {"position": pos, "points": pts, "playedGames": 18, "won": 12, "draw": 4, "lost": 2,
                                           "goalsFor": 30, "goalsAgainst": 10, "team": {"id": abs(hash(n)) % 9999, "name": n + " FC", "shortName": n}}
                return json.dumps({"standings": [{"type": "TOTAL", "table": [row("Arsenal", 1, 40), row("Chelsea", 4, 31)]}]}).encode()
            if "status=FINISHED" in url:
                return json.dumps({"matches": [api_match(past, "Arsenal", "Chelsea", 2, 1, "FINISHED", 7),
                                               api_match(past + timedelta(days=9), "Spurs", "Arsenal", 0, 0, "FINISHED", 8)]}).encode()
            if "/PL/matches" in url:
                return json.dumps({"matches": [api_match(self.kick, "Arsenal", "Chelsea", mid=99),
                                               api_match(self.kick, "Fulham", "Brentford", mid=98)]}).encode()
            if "/CL/matches" in url:
                return json.dumps({"matches": [api_match(self.kick, "Arsenal", "Ajax", mid=97),
                                               api_match(self.kick, "Ajax", "Benfica", mid=96),
                                               api_match(self.kick, "Fulham", "Ajax", mid=95)]}).encode()
            return json.dumps({"matches": []}).encode()
        return get

    def run_main(self, **kw):
        update.get = self.api(**kw)
        update.main()
        with open(update.DATA_FILE, encoding="utf8") as f:
            return json.load(f)

    def test_donnees_agenda_et_saison(self):
        doc = self.run_main()
        m = next(x for x in doc["matches"] if x["match"] == "Arsenal – Chelsea")
        self.assertEqual(m["uid"], "fd99")
        self.assertEqual("".join(x[0] for x in m["form"][0]), "VN")
        self.assertEqual(m["rank"], [[1, 40, 18], [4, 31, 18]])
        self.assertEqual(len(m["h2h"]), 1)
        ics_dir = os.path.join(self.tmp.name, "ics")
        self.assertIn("fd99.ics", os.listdir(ics_dir))
        self.assertIn("club-ars.ics", os.listdir(ics_dir))

    def test_tous_les_clubs_des_championnats(self):
        doc = self.run_main()
        # « Fulham » ne figure pas dans config.json : il apparaît quand même, avec une clé t<nombre>
        self.assertIn("Fulham – Brentford", [m["match"] for m in doc["matches"]])
        m = next(x for x in doc["matches"] if x["match"] == "Fulham – Brentford")
        self.assertTrue(all(t.startswith("t") and t[1:].isdigit() for t in m["teams"]))
        for t in m["teams"]:
            self.assertIn(t, doc["teams"])
            self.assertIn(t, doc["groups"]["Angleterre"])
        self.assertEqual(doc["groups"]["Angleterre"], sorted(doc["groups"]["Angleterre"], key=lambda k: doc["teams"][k]))
        self.assertIn("club-" + m["teams"][0] + ".ics", os.listdir(os.path.join(self.tmp.name, "ics")))

    def test_ligue_des_champions_tous_les_matchs(self):
        doc = self.run_main()
        names = [m["match"] for m in doc["matches"]]
        self.assertIn("Ajax – Benfica", names)                                     # aucun club de config.json
        self.assertIn("Arsenal – Ajax", names)
        ajax = next(m for m in doc["matches"] if m["match"] == "Ajax – Benfica")
        for t in ajax["teams"]:
            self.assertIn(t, doc["groups"]["Europe"])
        # un club de championnat garde son pays, même en Ligue des champions
        fulham_cl = next(m for m in doc["matches"] if m["match"] == "Fulham – Ajax")
        fulham = next(t for t in fulham_cl["teams"] if doc["teams"][t] == "Fulham")
        self.assertIn(fulham, doc["groups"]["Angleterre"])
        self.assertNotIn(fulham, doc["groups"]["Europe"])

    def test_classement_complet(self):
        doc = self.run_main()
        (table,) = doc["standings"]["Premier League"]
        self.assertIsNone(table["g"])
        first = table["rows"][0]
        self.assertEqual(first[:3], [1, "ars", "Arsenal"])                    # clé de config.json pour un club suivi
        self.assertEqual(first[3:], [18, 12, 4, 2, 30, 10, 40])

    def test_classement_conserve_si_l_api_tombe(self):
        self.run_main()
        again = self.run_main(fail_standings=True)
        self.assertIn("Premier League", again["standings"])

    def test_classement_en_panne_n_empeche_pas_la_forme(self):
        m = next(x for x in self.run_main(fail_standings=True)["matches"] if x["match"] == "Arsenal – Chelsea")
        self.assertIn("form", m)
        self.assertNotIn("rank", m)

    def test_coupes_fusionnees_et_dedoublonnees(self):
        cup = {"utc": iso(self.kick), "match": "Jagiellonia – Lyon", "teams": ["lyo"], "comp": "Ligue Europa", "timeTbc": False,
               "fr": [], "uk": [], "es": [], "it": [], "us": [], "blackout": False, "confirmed": []}
        with open(os.path.join(self.tmp.name, "coupes.json"), "w", encoding="utf8") as f:
            json.dump({"matches": [cup, cup]}, f)
        doc = self.run_main()
        found = [x for x in doc["matches"] if x["comp"] == "Ligue Europa"]
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["uid"].startswith("x"))                              # identifiant stable calculé
        self.assertIn(found[0]["uid"] + ".ics", os.listdir(os.path.join(self.tmp.name, "ics")))


if __name__ == "__main__":
    unittest.main()
