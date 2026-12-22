import os


os.environ["GAMEMATCH_OFFLINE"] = "1"
os.environ["GAMEMATCH_CLARIFY"] = "always"

from pathlib import Path

os.environ["GAMEMATCH_DATA"] = str(Path(__file__).resolve().parent.parent / "data" / "games.csv")
