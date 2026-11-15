import json
import tempfile
import unittest
from pathlib import Path
from evaluation.survey import ratings

class FeedbackTests(unittest.TestCase):
    def test_latest_valid_response_per_session(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"answers.jsonl"
            self.assertEqual(ratings(p),[])
            items=[("a",5,"thumbs up"),("b",2,"csat-v6"),("b",4,"csat-v6"),("c",5,"csat-v6"),("x",8,"csat-v6")]
            p.write_text("\n".join(json.dumps(dict(session_id=i,rating=n,comment=c)) for i,n,c in items),encoding="utf-8")
            self.assertEqual(sorted(ratings(p)),[4,5])

    def test_published_results(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/"evaluation/challenge_summary.json").read_text(encoding="utf-8"))
        rows=data["rows"]
        self.assertEqual(len(set(r["query"] for r in rows)),105)
        self.assertEqual(sum(r["hits"] for r in rows),data["hits"])
        self.assertAlmostEqual(sum(r["hits"]>0 for r in rows)/105,data["hit5"])
        self.assertAlmostEqual(sum(min(5,r["available"]) for r in rows)/525,data["ceiling"])
        html=(root/"gamematch/web/metrics.html").read_text(encoding="utf-8")
        self.assertEqual(json.loads(html.split("const data=",1)[1].split(",el=id=>",1)[0]),rows)
