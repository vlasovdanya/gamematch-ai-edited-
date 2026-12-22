import os
import threading
import webbrowser

import uvicorn

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    if os.getenv("NO_BROWSER") != "1":
        threading.Timer(2.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    uvicorn.run("gamematch.api:app", host=os.getenv("HOST", "127.0.0.1"), port=port)
