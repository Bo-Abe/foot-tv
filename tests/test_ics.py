"""Tests de l'agenda : python -m unittest discover tests"""
import os, sys, tempfile, unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ics

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
M = {"uid": "fd123", "utc": "2026-12-31T19:00:00Z", "match": "Arsenal – Chelsea", "comp": "Premier League", "timeTbc": False,
     "teams": ["ars", "che"], "fr": ["Canal+"], "uk": ["Sky Sports", "TNT"], "es": [], "it": [], "us": []}


class Agenda(unittest.TestCase):
    def test_evenement(self):
        text = ics.calendar("Test", [M], "https://foot-tv.sabaibo.com/", NOW)
        self.assertIn("\r\nUID:fd123@foot-tv\r\n", text)
        self.assertIn("DTSTART:20261231T190000Z", text)
        self.assertIn("DTEND:20261231T210000Z", text)
        self.assertIn("TRIGGER:-PT15M", text)
        self.assertIn("France : Canal+", text.replace("\r\n ", ""))
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))     # uniquement des CRLF

    def test_echappement(self):
        self.assertEqual(ics.esc("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne")

    def test_lignes_pliees_sans_couper_un_caractere(self):
        line = "DESCRIPTION:" + "é" * 80
        folded = ics.fold(line)
        parts = folded.split("\r\n ")
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p.encode("utf8")) <= 75 for p in parts))
        self.assertEqual("".join(parts), line)

    def test_heure_a_confirmer_omise(self):
        self.assertFalse(ics.schedulable(dict(M, timeTbc=True)))
        self.assertFalse(ics.schedulable({k: v for k, v in M.items() if k != "uid"}))

    def test_fichiers_par_match_et_par_club_et_nettoyage(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "ancien.ics"), "w").close()
            open(os.path.join(d, "note.txt"), "w").close()
            n = ics.write_all([M, dict(M, uid="fd9", timeTbc=True)], {"ars": "Arsenal", "psg": "Paris"}, d, "", NOW)
            self.assertEqual(sorted(os.listdir(d)), ["club-ars.ics", "fd123.ics", "note.txt"])
            self.assertEqual(n, 2)
            with open(os.path.join(d, "club-ars.ics"), encoding="utf8", newline="") as f:
                self.assertIn("X-WR-CALNAME:Foot TV · Arsenal", f.read())


if __name__ == "__main__":
    unittest.main()
