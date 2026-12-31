"""Tests de direct.py : python -m unittest discover tests"""
import copy, json, os, sys, tempfile, unittest, urllib.error
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import direct

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
def read(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)

def write(path, doc):
    with open(path, "w", encoding="utf8") as f:
        json.dump(doc, f)

def fixture(name):
    return read(os.path.join(FIX, name))

UTC = timezone.utc
KICK = "2026-12-27T16:30:00Z"                    # Manchester United 2-0 Nottingham Forest dans les fixtures
MATCH = {"utc": KICK, "match": "Man United – Nottingham", "comp": "Premier League", "timeTbc": False, "teams": ["mun"]}
NOW = datetime(2026, 12, 27, 17, 40, tzinfo=UTC)  # en plein match


def scoreboard(**status):
    sb = copy.deepcopy(fixture("espn_scoreboard.json"))
    if status:
        sb["events"][0]["status"]["type"].update(status)
    return sb


class Matching(unittest.TestCase):
    def test_noms_abreges(self):
        self.assertTrue(direct.same_team("Man United", ["Manchester United"]))
        self.assertTrue(direct.same_team("Nottingham", ["Nottingham Forest"]))
        self.assertFalse(direct.same_team("Arsenal", ["Chelsea"]))

    def test_milan_et_inter_ne_se_confondent_pas(self):
        # « Inter Milan » contient « milan » : seul le rapprochement des deux côtés tranche.
        comps = [{"team": {"displayName": "Inter Milan", "shortDisplayName": "Inter Milan", "name": "Inter Milan", "location": "Inter"}},
                 {"team": {"displayName": "AC Milan", "shortDisplayName": "AC Milan", "name": "AC Milan", "location": "AC Milan"}}]
        n, ours = direct.orient(["AC Milan", "Inter"], comps)
        self.assertEqual(n, 2)
        self.assertEqual(ours[0]["team"]["displayName"], "AC Milan")

    def test_evenement_trouve_dans_les_deux_sens(self):
        events = fixture("espn_scoreboard.json")["events"]
        ev, ours = direct.find_event(MATCH, events)
        self.assertEqual(ours[0]["team"]["displayName"], "Manchester United")
        swapped = dict(MATCH, match="Nottingham – Man United")
        ev, ours = direct.find_event(swapped, events)
        self.assertEqual(ours[0]["team"]["displayName"], "Nottingham Forest")

    def test_pas_d_evenement_si_l_heure_est_trop_loin(self):
        late = dict(MATCH, utc="2026-12-28T16:30:00Z")
        self.assertIsNone(direct.find_event(late, fixture("espn_scoreboard.json")["events"]))


class Contenu(unittest.TestCase):
    def test_statuts(self):
        ev = scoreboard()["events"][0]
        self.assertEqual(direct.status_of(ev), "FINISHED")
        for name, state, done, want in [("STATUS_FIRST_HALF", "in", False, "IN_PLAY"), ("STATUS_HALFTIME", "in", False, "PAUSED"),
                                        ("STATUS_SCHEDULED", "pre", False, None), ("STATUS_POSTPONED", "post", True, None)]:
            ev["status"]["type"].update(name=name, state=state, completed=done)
            self.assertEqual(direct.status_of(ev), want, name)

    def test_buteurs(self):
        ev = fixture("espn_scoreboard.json")["events"][0]
        goals = direct.goals_of(ev, ["360", "393"])
        self.assertEqual([(g["t"], g["p"], g["min"]) for g in goals], [(0, "Youri Tielemans", "47"), (0, "Marcus Rashford", "51")])

    def test_penalty_csc_arrets_de_jeu_et_tirs_au_but(self):
        def d(**k):
            base = {"scoringPlay": True, "shootout": False, "penaltyKick": False, "ownGoal": False, "team": {"id": "360"},
                    "clock": {"displayValue": "90'+6'"}, "athletesInvolved": [{"displayName": "X", "team": {"id": "360"}}]}
            base.update(k)
            return base
        ev = {"competitions": [{"details": [d(penaltyKick=True), d(ownGoal=True, team={"id": "360"}),
                                            d(shootout=True), d(scoringPlay=False)]}]}
        goals = direct.goals_of(ev, ["360", "393"])
        self.assertEqual(len(goals), 2)
        self.assertEqual((goals[0]["k"], goals[0]["min"], goals[0]["t"]), ("pen", "90+6", 0))
        # csc d'un joueur de 360 : crédité à l'autre côté
        self.assertEqual((goals[1]["k"], goals[1]["t"]), ("og", 1))

    def test_compositions(self):
        lu = direct.parse_lineups(fixture("espn_summary.json"), ["360", "393"])
        self.assertEqual([x["f"] for x in lu], ["4-2-3-1", "3-4-2-1"])
        self.assertTrue(all(len(x["xi"]) == 11 for x in lu))
        self.assertEqual(lu[0]["xi"][0][1:], ["Senne Lammens", "G"])    # le gardien d'abord
        self.assertGreaterEqual(len(lu[0]["sub"]), 5)

    def test_compositions_pas_encore_publiees(self):
        s = copy.deepcopy(fixture("espn_summary.json"))
        for r in s["rosters"]:
            r["roster"] = []
        self.assertIsNone(direct.parse_lineups(s, ["360", "393"]))


class Evenements(unittest.TestCase):
    def test_carton_rouge_et_jaune(self):
        d = lambda **k: dict({"clock": {"displayValue": "71'"}, "team": {"id": "393"}, "athletesInvolved": [{"displayName": "J"}],
                              "redCard": False, "yellowCard": False, "shootout": False}, **k)
        ev = {"competitions": [{"details": [d(redCard=True), d(yellowCard=True, clock={"displayValue": "90'+2'"}), d()]}]}
        out = direct.cards_of(ev, ["360", "393"])
        self.assertEqual([(c["k"], c["t"], c["min"]) for c in out], [("rc", 1, "71"), ("yc", 1, "90+2")])

    def test_remplacement_entrant_et_sortant(self):
        out = direct.subs_of(fixture("espn_summary.json"), ["360", "393"])
        self.assertEqual(len(out), 9)
        self.assertEqual((out[0]["p"], out[0]["o"]), ("Neco Williams", "Daniel Muñoz"))   # « Neco Williams replaces Daniel Muñoz »

    def test_minutes_dans_l_ordre(self):
        self.assertLess(direct.minute_key({"min": "45"}), direct.minute_key({"min": "45+2"}))
        self.assertLess(direct.minute_key({"min": "45+2"}), direct.minute_key({"min": "46"}))
        self.assertEqual(direct.minute_key({"min": ""}), 0.0)


class Coupes(unittest.TestCase):
    CFG = read(os.path.join(os.path.dirname(__file__), "..", "config.json"))
    NOW = datetime(2027, 1, 10, tzinfo=UTC)

    def feed(self, url, extra=()):
        if "/teams" in url:
            code = url.split("/soccer/")[1].split("/")[0]
            return {"sports": [{"leagues": [{"teams": [{"team": t} for t in fixture("espn_teams.json")[code]]}]}]}
        if "uefa.europa/" in url:
            board = fixture("espn_europa.json")
            board["events"] += list(extra)
            return board
        return {"events": []}

    def test_les_34_clubs_ont_un_identifiant_distinct(self):
        ids = direct.club_ids(self.CFG, self.feed)
        self.assertEqual(sorted(ids.values()), sorted(self.CFG["teams"]))
        self.assertEqual(len(ids), 34)

    def test_homonymes_de_petits_clubs_ecartes(self):
        # Les faux positifs vus sur le vrai ESPN : le nom d'un grand club est contenu dans celui d'un petit.
        def ev(a, b, ida, idb):
            t = lambda n, i: {"id": i, "displayName": n, "shortDisplayName": n, "name": n, "location": n}
            return {"id": "1", "date": "2027-01-20T20:00Z", "status": {"type": {"name": "STATUS_SCHEDULED"}},
                    "competitions": [{"timeValid": True, "competitors": [{"homeAway": "home", "team": t(a, ida)}, {"homeAway": "away", "team": t(b, idb)}]}]}
        fakes = [ev("Lillestrom", "Bournemouth", "9001", "9002"), ev("US Marseille", "Quevilly", "9003", "9004"),
                 ev("Wigan Athletic", "Leicester", "9005", "9006")]
        matches, _ = direct.cup_calendar(self.CFG, self.NOW, lambda u: self.feed(u, fakes))
        self.assertFalse([m for m in matches if any(x in m["match"] for x in ("Lillestrom", "US Marseille", "Wigan"))])
        self.assertTrue(any("Lyon" in m["match"] for m in matches))              # les vrais matchs sont toujours là

    def test_seulement_les_matchs_de_vos_clubs(self):
        matches, complete = direct.cup_calendar(self.CFG, self.NOW, self.feed)
        self.assertTrue(complete)
        # noms courts d'ESPN, nettoyés : « Jagiellonia » y arrive avec une espace finale
        self.assertEqual(sorted(m["match"] for m in matches),
                         ["Ferencvaros – Juventus", "Jagiellonia – Lyon", "Milan – Ararat-Armenia"])
        lyon = next(m for m in matches if "Lyon" in m["match"])
        self.assertEqual((lyon["teams"], lyon["comp"], lyon["timeTbc"]), (["lyo"], "Ligue Europa", False))
        self.assertTrue(lyon["utc"].startswith("2027-01-2") and lyon["utc"].endswith("Z"))
        self.assertEqual(lyon["match"], "Jagiellonia – Lyon")                          # domicile en premier, sans espace en trop

    def test_hors_fenetre_ignore(self):
        matches, _ = direct.cup_calendar(self.CFG, datetime(2027, 3, 10, tzinfo=UTC), self.feed)
        self.assertEqual(matches, [])

    def test_un_appel_en_echec_rend_le_calendrier_incomplet(self):
        def f(url):
            raise OSError("hors ligne")
        self.assertFalse(direct.cup_calendar(self.CFG, self.NOW, f)[1])

    def test_alias_en_mot_entier(self):
        self.assertTrue(direct.same_team("Internazionale", ["Inter Milan"]))
        self.assertFalse(direct.same_team("Internazionale", ["Interblock Ljubljana"]))

    def test_mois_couverts(self):
        self.assertEqual(direct.month_keys(datetime(2026, 12, 31, tzinfo=UTC)), ["202612", "202701"])
        self.assertEqual(direct.month_keys(datetime(2026, 12, 1, tzinfo=UTC)), ["202611", "202612", "202701"])

    def test_fichier_ecrit_seulement_si_complet_puis_toutes_les_6_h(self):
        with tempfile.TemporaryDirectory() as d:
            old = (direct.COUPES_FILE, os.getcwd())
            direct.COUPES_FILE = os.path.join(d, "coupes.json")
            direct._cups_at[0] = None
            os.chdir(os.path.join(os.path.dirname(__file__), ".."))
            try:
                def boom(url):
                    raise OSError("x")
                self.assertFalse(direct.refresh_cups(self.NOW, boom))
                self.assertFalse(os.path.exists(direct.COUPES_FILE))                     # rien d'écrit
                self.assertFalse(direct.refresh_cups(self.NOW + timedelta(minutes=10), self.feed))   # trop tôt pour réessayer
                self.assertTrue(direct.refresh_cups(self.NOW + timedelta(minutes=31), self.feed))     # nouvel essai après 30 min
                self.assertEqual(len(read(direct.COUPES_FILE)["matches"]), 3)
                self.assertFalse(direct.refresh_cups(self.NOW + timedelta(hours=2), self.feed))        # puis toutes les 6 h
            finally:
                direct.COUPES_FILE, cwd = old
                os.chdir(cwd)
                direct._cups_at[0] = None


class Passage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        direct.DATA_FILE = os.path.join(self.tmp.name, "data.json")
        direct.LIVE_FILE = os.path.join(self.tmp.name, "live.json")
        direct._attempts.clear()
        direct._pause_until[0] = None
        write(direct.DATA_FILE, {"matches": [MATCH]})
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def fetch(self, board=None, fail=None):
        def f(url):
            self.calls.append(url)
            if fail:
                raise fail
            return (board or scoreboard())  if "scoreboard" in url else fixture("espn_summary.json")
        return f

    def live(self):
        return read(direct.LIVE_FILE)

    def test_match_en_cours(self):
        board = scoreboard(name="STATUS_SECOND_HALF", state="in", completed=False)
        self.assertTrue(direct.run_once(NOW, self.fetch(board)))
        e = self.live()["matches"][f"{KICK}|{MATCH['match']}"]
        self.assertEqual((e["status"], e["score"], e["clock"]), ("IN_PLAY", [2, 0], "90'+6'"))
        self.assertEqual(len(e["goals"]), 2)
        self.assertEqual(e["lineups"][0]["f"], "4-2-3-1")

    def test_match_termine_n_est_plus_suivi(self):
        self.assertTrue(direct.run_once(NOW, self.fetch()))
        self.assertEqual(self.live()["matches"][f"{KICK}|{MATCH['match']}"]["status"], "FINISHED")
        self.calls.clear()
        self.assertFalse(direct.run_once(NOW + timedelta(minutes=2), self.fetch()))
        self.assertEqual(self.calls, [])

    def test_composition_gardee_et_resume_relu_pendant_le_match(self):
        board = scoreboard(name="STATUS_SECOND_HALF", state="in", completed=False)
        direct.run_once(NOW, self.fetch(board))
        direct.run_once(NOW + timedelta(minutes=2), self.fetch(board))
        self.assertEqual(sum("summary" in c for c in self.calls), 2)       # remplacements : à chaque passage
        self.assertIn("lineups", self.live()["matches"][f"{KICK}|{MATCH['match']}"])

    def test_avant_le_match_composition_demandee_toutes_les_5_minutes(self):
        pre = scoreboard(name="STATUS_SCHEDULED", state="pre", completed=False)
        empty = copy.deepcopy(fixture("espn_summary.json"))
        for r in empty["rosters"]:
            r["roster"] = []
        def f(url):
            self.calls.append(url)
            return pre if "scoreboard" in url else empty
        t0 = datetime(2026, 12, 27, 15, 30, tzinfo=UTC)                     # une heure avant le coup d'envoi
        for minutes in (0, 2, 4):
            direct.run_once(t0 + timedelta(minutes=minutes), f)
        self.assertEqual(sum("summary" in c for c in self.calls), 1)
        direct.run_once(t0 + timedelta(minutes=5), f)
        self.assertEqual(sum("summary" in c for c in self.calls), 2)

    def test_club_non_suivi_score_et_buteurs_sans_appel_de_resume(self):
        other = dict(MATCH, teams=["t123", "t456"])            # aucun club de config.json
        with open(direct.DATA_FILE, "w", encoding="utf8") as f:
            json.dump({"matches": [other]}, f)
        board = scoreboard(name="STATUS_SECOND_HALF", state="in", completed=False)
        direct.run_once(NOW, self.fetch(board))
        self.assertEqual(sum("summary" in c for c in self.calls), 0)
        e = self.live()["matches"][f"{KICK}|{MATCH['match']}"]
        self.assertEqual(e["status"], "IN_PLAY")
        self.assertTrue(e["goals"])                                # buteurs : ils viennent du tableau de bord
        self.assertNotIn("lineups", e)

    def test_clef_t_nombre_n_est_pas_un_club_suivi(self):
        self.assertFalse(direct.followed({"teams": ["t123"]}))
        self.assertTrue(direct.followed({"teams": ["tot", "t123"]}))                # « tot » (Tottenham) commence par t
        self.assertFalse(direct.followed({}))

    def test_cartons_et_remplacements_du_match(self):
        board = scoreboard(name="STATUS_SECOND_HALF", state="in", completed=False)
        direct.run_once(NOW, self.fetch(board))
        ev = self.live()["matches"][f"{KICK}|{MATCH['match']}"]["ev"]
        kinds = [e["k"] for e in ev]
        self.assertIn("yc", kinds)
        self.assertEqual(kinds.count("sub"), 9)
        self.assertEqual([e["min"] for e in ev], sorted((e["min"] for e in ev), key=lambda m: direct.minute_key({"min": m})))
        sub = next(e for e in ev if e["k"] == "sub")
        self.assertTrue(sub["p"] and sub["o"] and sub["p"] != sub["o"])

    def test_hors_fenetre_aucune_requete(self):
        for now in (datetime(2026, 12, 27, 14, 0, tzinfo=UTC), datetime(2026, 12, 27, 21, 0, tzinfo=UTC)):
            self.assertFalse(direct.run_once(now, self.fetch()))
        self.assertEqual(self.calls, [])
        self.assertIn("generatedAt", self.live())      # le signe de vie est écrit quand même

    def test_espn_en_panne_ne_casse_rien(self):
        direct.run_once(NOW, self.fetch(fail=OSError("hors ligne")))
        self.assertEqual(self.live()["matches"], {})

    def test_429_met_en_pause(self):
        err = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        direct.run_once(NOW, self.fetch(fail=err))
        self.calls.clear()
        direct.run_once(NOW + timedelta(minutes=2), self.fetch())
        self.assertEqual(self.calls, [])
        direct.run_once(NOW + timedelta(minutes=11), self.fetch())
        self.assertTrue(self.calls)

    def test_donnees_anciennes_effacees(self):
        write(direct.LIVE_FILE, {"generatedAt": "x", "matches": {"2026-12-01T20:00:00Z|A – B": {"status": "FINISHED"}}})
        direct.run_once(NOW, self.fetch())
        self.assertNotIn("2026-12-01T20:00:00Z|A – B", self.live()["matches"])


if __name__ == "__main__":
    unittest.main()
