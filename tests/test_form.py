"""Tests de la forme (5 derniers matchs) de update.py : python -m unittest discover tests"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import update


def game(day, home, away, hg, ag, status="FINISHED"):
    t = lambda n: {"shortName": n, "name": n + " FC"}
    return {"utcDate": f"{day}T19:00:00Z", "status": status, "homeTeam": t(home), "awayTeam": t(away),
            "score": {"fullTime": {"home": hg, "away": ag}}}


class Forme(unittest.TestCase):
    def test_lettres_adversaire_et_lieu(self):
        f = update.form_by_team([game("2026-12-20", "Arsenal", "Chelsea", 2, 1), game("2026-12-27", "Everton", "Arsenal", 1, 1)])
        self.assertEqual(f["Arsenal"], [["V", "Chelsea", 2, 1, "d", "2026-12-20"], ["N", "Everton", 1, 1, "e", "2026-12-27"]])
        # le même match vu de l'autre côté : scores inversés, lieu inversé
        self.assertEqual(f["Chelsea"], [["D", "Arsenal", 1, 2, "e", "2026-12-20"]])

    def test_cinq_derniers_du_plus_ancien_au_plus_recent(self):
        games = [game(f"2026-12-{d:02d}", "Arsenal", "Chelsea", g, 0) for d, g in ((1, 1), (2, 0), (3, 2), (4, 0), (5, 3), (6, 1), (7, 0))]
        f = update.form_by_team(games)["Arsenal"]
        self.assertEqual([x[5] for x in f], [f"2026-12-0{d}" for d in (3, 4, 5, 6, 7)])
        self.assertEqual("".join(x[0] for x in f), "VNVVN")

    def test_ordre_independant_de_celui_de_l_api(self):
        a, b = game("2026-12-01", "Arsenal", "Chelsea", 1, 0), game("2026-12-09", "Arsenal", "Chelsea", 0, 3)
        self.assertEqual(update.form_by_team([b, a])["Arsenal"], update.form_by_team([a, b])["Arsenal"])

    def test_matchs_non_termines_ou_sans_score_ignores(self):
        games = [game("2026-12-01", "Arsenal", "Chelsea", None, None, "SCHEDULED"),
                 game("2026-12-02", "Arsenal", "Chelsea", 1, 0, "POSTPONED"),
                 game("2026-12-03", "Arsenal", "Chelsea", None, None)]
        self.assertEqual(update.form_by_team(games), {})

    def test_nom_court_sinon_nom(self):
        m = game("2026-12-01", "Arsenal", "Chelsea", 1, 0)
        m["homeTeam"] = {"name": "Manchester United FC"}
        self.assertIn("Manchester United FC", update.form_by_team([m]))


def season(form=None, table=None, finished=None):
    return {"Premier League": {"finished": finished or [], "form": form or {}, "table": table or {}}}


class Rattachement(unittest.TestCase):
    MATCH = lambda self: {"utc": "2026-12-31T19:00:00Z", "match": "Arsenal – Chelsea", "comp": "Premier League"}

    def test_forme_des_deux_equipes(self):
        form = {"Arsenal": [["V", "X", 1, 0, "d", "2026-12-01"]], "Chelsea": [["D", "Y", 0, 2, "e", "2026-12-02"]]}
        m = self.MATCH(); update.attach_season([m], season(form), {})
        self.assertEqual([len(x) for x in m["form"]], [1, 1])

    def test_une_equipe_sans_historique(self):
        m = self.MATCH(); update.attach_season([m], season({"Arsenal": [["V", "X", 1, 0, "d", "2026-12-01"]]}), {})
        self.assertEqual(m["form"][1], [])

    def test_api_en_panne_reprend_les_anciennes_donnees(self):
        m = self.MATCH(); old = {(m["utc"], m["match"]): {"form": [[["V"]], [["D"]]], "rank": [[1, 40, 18], [5, 30, 18]]}}
        update.attach_season([m], None, old)
        self.assertEqual((m["form"], m["rank"]), ([[["V"]], [["D"]]], [[1, 40, 18], [5, 30, 18]]))
        m2 = self.MATCH(); update.attach_season([m2], {"Premier League": None}, old)      # une seule compétition en erreur
        self.assertEqual(m2["rank"], [[1, 40, 18], [5, 30, 18]])

    def test_rien_si_aucune_donnee(self):
        m = self.MATCH(); update.attach_season([m], {"Liga": {}}, {})
        self.assertFalse(any(k in m for k in update.SEASON_FIELDS))
        m2 = {"utc": "x", "match": "Seule équipe", "comp": "Premier League"}; update.attach_season([m2], season(), {})
        self.assertFalse(any(k in m2 for k in update.SEASON_FIELDS))

    def test_classement_et_face_a_face(self):
        fin = [game("2026-08-20", "Arsenal", "Chelsea", 2, 1), game("2026-12-06", "Chelsea", "Arsenal", 0, 0), game("2026-10-01", "Arsenal", "Spurs", 1, 1)]
        m = self.MATCH(); update.attach_season([m], season(table={"Arsenal": [1, 40, 18]}, finished=fin), {})
        self.assertEqual(m["rank"], [[1, 40, 18], None])
        self.assertEqual([x[1:] for x in m["h2h"]], [["Arsenal", "Chelsea", 2, 1], ["Chelsea", "Arsenal", 0, 0]])    # du plus ancien au plus récent


class Classement(unittest.TestCase):
    def test_tableau_total_seulement(self):
        row = lambda n, pos, pts: {"position": pos, "points": pts, "playedGames": 10, "team": {"shortName": n}}
        api = {"standings": [{"type": "HOME", "table": [row("Arsenal", 9, 1)]}, {"type": "TOTAL", "table": [row("Arsenal", 1, 25), row("Chelsea", 2, 22)]}]}
        self.assertEqual(update.rank_by_team(api), {"Arsenal": [1, 25, 10], "Chelsea": [2, 22, 10]})

    def test_face_a_face_limite_a_trois(self):
        fin = [game(f"2026-0{d}-01", "Arsenal", "Chelsea", 1, 0) for d in range(1, 6)]
        self.assertEqual([x[0] for x in update.h2h_between(fin, "Chelsea", "Arsenal")], ["2026-03-01", "2026-04-01", "2026-05-01"])


if __name__ == "__main__":
    unittest.main()
