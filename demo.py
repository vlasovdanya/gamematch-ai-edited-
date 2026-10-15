import os
import sys
LOCAL="--local-llm" in sys.argv
os.environ.update(GAMEMATCH_OFFLINE="0" if LOCAL else "1",GAMEMATCH_CLARIFY="auto",OPENBLAS_NUM_THREADS="1")
import json
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote
from gamematch.agent import GameMatchAgent
from gamematch.explain import describe_game
from gamematch.service import save_feedback

ROOT=Path(__file__).resolve().parent
os.environ['GAMEMATCH_DATA']=str(ROOT/'data/games_steam.csv')
WEB=ROOT/'gamematch/web'


class Demo(BaseHTTPRequestHandler):
    def respond(self,obj,status=200):
        html=isinstance(obj,bytes)
        data=obj if html else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path=self.path.split('?')[0]
        if path in ('/','/metrics'):
            return self.respond((WEB/('index.html' if path=='/' else 'metrics.html')).read_bytes())
        if path=='/health':
            return self.respond(dict(status='ok',games=len(agent.catalog.games),llm=agent.llm.available,
                platforms=Counter(p for g in agent.catalog.games for p in g.platforms),
                index=agent.catalog.index.backend,embedder=agent.catalog.embedder.name))
        self.respond({},404)

    def do_POST(self):
        try:
            if self.path.startswith('/games/') and self.path.endswith('/describe'):
                g=agent.catalog.by_id[unquote(self.path.split('/')[2])]
                text,source=describe_game(agent.llm,g,agent.catalog.titles)
                return self.respond(dict(text=text,source=source))
            n=int(self.headers.get('Content-Length','0'))
            if not (0<n<=20000) or self.headers.get_content_type()!='application/json':
                return self.respond({},400)
            item=json.loads(self.rfile.read(n))
            sid=str(item['session_id'])[:100]
            if self.path=='/chat':
                return self.respond(agent.chat(sid,str(item['message'])[:2000],item.get('platform')).to_dict())
            if self.path=='/feedback' and item['rating'] in (1,2,3,4,5):
                save_feedback(sid,item['rating'],str(item.get('comment','')))
                return self.respond(dict(status='saved'))
            self.respond({},404)
        except (ValueError,TypeError,KeyError,AttributeError):
            self.respond({'detail':'Проверьте параметры запроса'},400)

    def do_DELETE(self):
        if not self.path.startswith('/sessions/'):
            return self.respond({},404)
        agent.sessions.pop(self.path.split('/')[-1],None)
        self.respond({'status':'reset'})


if __name__=='__main__':
    print("Загрузка каталога…",flush=True)
    if LOCAL:
        os.environ.update(GAMEMATCH_LLM_PROVIDER="ollama",GAMEMATCH_LLM_MODEL="qwen2.5:3b",
                          GAMEMATCH_LLM_BASE_URL="http://127.0.0.1:11434",OPENAI_API_KEY="",GAMEMATCH_LLM_API_KEY="")
    agent=GameMatchAgent()
    if LOCAL and not agent.llm.available:
        sys.exit("Сначала запустите Check-LLM.cmd для установки модели.")
    with HTTPServer(('127.0.0.1',int(os.getenv('PORT','0'))),Demo) as server:
        url='http://127.0.0.1:'+str(server.server_port)
        print(url,flush=True)
        if os.getenv('NO_BROWSER')!='1':
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
