import argparse
import uuid
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from urllib.error import HTTPError
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent
RUNTIME=ROOT/".local-runtime"
ENV=RUNTIME/"py311"
PY=ENV/"Scripts/python.exe"
BASE="http://127.0.0.1:11434"
HIDDEN=getattr(subprocess,"CREATE_NO_WINDOW",0)


def run(*cmd,env=None):
    subprocess.run([str(x) for x in cmd],cwd=ROOT,env=env,check=True)


def ready():
    try:
        with urllib.request.urlopen(BASE+"/api/version",timeout=2) as res:
            return bool(json.load(res).get("version"))
    except (ValueError,OSError):
        return False


def find_uv():
    system=shutil.which("uv")
    if system:
        return Path(system)
    folder=RUNTIME/"tools"
    options=[folder/"bin/uv.exe",folder/"Scripts/uv.exe",folder/"uv.exe"]
    for attempt in range(2):
        for exe in options:
            try:
                exe.stat()
                return exe
            except FileNotFoundError:
                continue
        if not attempt:
            run(sys.executable,"-m","pip","install","--target",folder,"uv")
    raise FileNotFoundError("Не найден uv.exe после установки")


def portable_python():
    if platform.machine().lower() not in ("amd64","x86_64"):
        raise RuntimeError("Для этой платформы нужен установленный Python 3.11.")
    home=RUNTIME/"nuget-python-3.11.9"
    exe=home/"tools/python.exe"
    if exe.is_file():
        return exe
    print("Загрузка Python 3.11.9 для проекта из NuGet…",flush=True)
    url="https://api.nuget.org/v3-flatcontainer/python/3.11.9/python.3.11.9.nupkg"
    tmp=RUNTIME/("nuget-download-"+uuid.uuid4().hex)
    tmp.mkdir()
    try:
        package=Path(tmp)/"python.nupkg"
        with urllib.request.urlopen(url,timeout=90) as response, package.open("wb") as target:
            if not response.geturl().startswith("https://"):
                raise RuntimeError("Требуется защищённое соединение с NuGet.")
            shutil.copyfileobj(response,target)
        stage=Path(tmp)/"python"
        with zipfile.ZipFile(package) as z:
            if "tools/python.exe" not in z.namelist() or z.testzip() is not None:
                raise RuntimeError("В NuGet получен неполный пакет Python.")
            z.extractall(stage,[entry for entry in z.namelist() if entry.startswith("tools/")])
        stage.rename(home)
    finally:
        shutil.rmtree(tmp,ignore_errors=True)
    return exe


def prepare():
    RUNTIME.mkdir(exist_ok=True)
    uv=find_uv()
    env=dict(os.environ,UV_SYSTEM_CERTS="true")
    if not PY.is_file():
        print("Подготовка Python 3.11…",flush=True)
        try:
            run(uv,"venv","--python","3.11",ENV,env=env)
        except subprocess.CalledProcessError:
            print("Основная установка не удалась. Пробую официальный пакет NuGet.",flush=True)
            python=portable_python()
            run(uv,"venv","--no-python-downloads","--python",python,ENV,env=env)
    run(uv,"pip","install","--python",PY,"-r","requirements-local.txt",env=env)
    run(uv,"pip","check","--python",PY,env=env)
    run(PY,"-c","from evaluation.local_eval import build_metrics; from ragas import SingleTurnSample; assert len(build_metrics())==4")


def start_server():
    if ready():
        return None
    exe=shutil.which("ollama")
    if not exe:
        install=RUNTIME/"ollama"
        exe=install/"ollama.exe"
        if not exe.is_file():
            if platform.machine().lower() not in ("amd64","x86_64"):
                raise RuntimeError("Установите Ollama для своей архитектуры.")
            archive=RUNTIME/"ollama-windows-amd64.zip"
            print("Загрузка портативной Ollama с официального сайта",flush=True)
            urllib.request.urlretrieve("https://ollama.com/download/ollama-windows-amd64.zip",archive)
            with zipfile.ZipFile(archive) as z:
                if z.testzip() is not None:
                    raise RuntimeError("Архив повреждён")
                z.extractall(install)
        if not exe.is_file():
            raise RuntimeError("Не найден исполняемый файл Ollama")
    env=dict(os.environ,OLLAMA_HOST="127.0.0.1:11434",OLLAMA_NUM_PARALLEL="1")
    proc=subprocess.Popen([str(exe),"serve"],cwd=ROOT,env=env,creationflags=HIDDEN)
    for i in range(60):
        if ready():
            return proc
        if proc.poll() is not None:
            break
        time.sleep(1)
    if proc.poll() is None:
        proc.terminate()
    raise RuntimeError("Не удалось запустить Ollama")


def ensure_model(name):
    """Download only the chat model required by the demo and verify it is installed."""
    payload = json.dumps({"model": name}).encode()
    request = urllib.request.Request(
        BASE + "/api/show", data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            json.load(response)
        print(f"Модель {name} уже установлена.", flush=True)
        return
    except HTTPError as exc:
        if exc.code != 404:
            raise

    print(f"Загрузка модели {name} через Ollama…", flush=True)
    pull_payload = json.dumps({"model": name, "stream": False}).encode()
    pull_request = urllib.request.Request(
        BASE + "/api/pull", data=pull_payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(pull_request, timeout=7200) as response:
        result = json.load(response)
    if result.get("status") != "success":
        raise RuntimeError(f"Ollama не подтвердила установку модели {name}: {result}")
    with urllib.request.urlopen(request, timeout=30) as response:
        json.load(response)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--pilot-only",action="store_true")
    parser.add_argument("--chat",action="store_true")
    parser.add_argument("--agent-only",action="store_true")
    args=parser.parse_args()
    if sys.platform!="win32":
        sys.exit("Для Linux используйте compose.ragas.yml")
    RUNTIME.mkdir(exist_ok=True)
    quick=args.agent_only or args.chat
    if quick:
        import importlib.util
        sys.path.insert(0,str(RUNTIME/"quick"))
        if importlib.util.find_spec("numpy") is None:
            run(sys.executable,"-m","pip","install","--target",RUNTIME/"quick","numpy")
    else:
        prepare()
    server=start_server()
    env=dict(os.environ,OLLAMA_URL=BASE,OPENBLAS_NUM_THREADS="1")
    try:
        if args.chat:
            model="qwen2.5:3b"
            ensure_model(model)
            env.update(GAMEMATCH_LLM_PROVIDER="ollama",GAMEMATCH_LLM_MODEL=model,
                       GAMEMATCH_LLM_BASE_URL=BASE,GAMEMATCH_OFFLINE="0",OPENAI_API_KEY="",
                       GAMEMATCH_LLM_API_KEY="",GAMEMATCH_DATA=str(ROOT/"data/games_steam.csv"))
            run(sys.executable,"demo.py","--local-llm",env=env)
        elif args.agent_only:
            env["PYTHONPATH"]=str(RUNTIME/"quick")+os.pathsep+env.get("PYTHONPATH","")
            run(sys.executable,"-u","evaluation/local_eval.py","--pull","--agent-only","--limit","1",
                "--out",f"results/agent-{time.time_ns()}.json",env=env)
        else:
            run(PY,"-u","evaluation/local_eval.py","--pull","--limit","1","--out","results/pilot.json",env=env)
            if not args.pilot_only:
                run(PY,"-u","evaluation/local_eval.py","--pull","--limit","60","--out","results/full.json",env=env)
    finally:
        if server and server.poll() is None:
            server.terminate()
            server.wait(timeout=15)


if __name__=="__main__":
    try:
        main()
    except (OSError,RuntimeError,zipfile.BadZipFile,subprocess.CalledProcessError) as exc:
        sys.exit(f"Проверка остановлена. {exc}")
