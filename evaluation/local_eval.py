import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0,str(HERE))
os.environ["RAGAS_DO_NOT_TRACK"] = "true"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"
from gamematch.config import get_settings
from gamematch.llm import OllamaLLM
from gamematch.agent import GameMatchAgent
from defense import check

METRICS = ("faithfulness","response_relevancy","context_precision","context_recall")

AGENT_ROLES = ("planner", "retrieval", "ranking", "quality")


def classify_agent(system):
    """Identify a specialist from its own system prompt, not from its JSON payload."""
    if system.startswith("Ты — модуль понимания запросов"):
        return "planner"
    if system.startswith("Ты — Retrieval Agent"):
        return "retrieval"
    if system.startswith("Ты — Ranking Agent"):
        return "ranking"
    if "Quality Agent Ангелины" in system:
        return "quality"
    return "unknown"


def valid_agent_response(agent, response):
    if not isinstance(response, dict):
        return False
    if agent == "planner":
        return response.get("intent") in {"search", "game_info", "compare", "chat"}
    if agent == "retrieval":
        queries = response.get("queries")
        return (isinstance(queries, list) and bool(queries)
                and all(isinstance(q, str) and 4 <= len(q.strip()) <= 180 for q in queries))
    if agent == "ranking":
        ids = response.get("ordered_ids")
        return (isinstance(ids, list) and bool(ids)
                and all(isinstance(value, str) and value for value in ids)
                and len(ids) == len(set(ids)))
    if agent == "quality":
        explanations = response.get("explanations")
        return (isinstance(explanations, dict) and bool(explanations)
                and all(isinstance(value, str) and 10 <= len(value.strip()) <= 600
                        for value in explanations.values()))
    return False


def validate_agent_calls(calls, agent_sources, expected_planner_calls=1):
    """Require successful, schema-valid calls and LLM-backed outputs from all specialists."""
    by_agent = {role: [] for role in AGENT_ROLES}
    unclassified = []
    for call in calls:
        role = call.get("agent")
        if role in by_agent:
            by_agent[role].append(call)
        else:
            unclassified.append(call)

    def valid_call(role, call):
        meta = call.get("meta")
        return (
            isinstance(meta, dict)
            and meta.get("done") is True
            and not call.get("error")
            and valid_agent_response(role, call.get("response"))
        )

    result = {}
    for role in AGENT_ROLES:
        role_calls = by_agent[role]
        enough_calls = (
            len(role_calls) == expected_planner_calls if role == "planner"
            else bool(role_calls)
        )
        result[role] = (
            enough_calls
            and all(valid_call(role, call) for call in role_calls)
            and agent_sources.get(role) == "llm"
        )
    result["unclassified_calls"] = not unclassified
    return result

AGENT = os.getenv("LOCAL_AGENT","qwen2.5:3b")
JUDGE = os.getenv("LOCAL_JUDGE","qwen2.5:7b")
EMBED = os.getenv("LOCAL_EMBED","bge-m3")
BASE = os.getenv("OLLAMA_URL","http://127.0.0.1:11434").rstrip("/")
CASES = HERE/"unseen.tsv"
SOURCE = ROOT/"data/games_source.csv"
DB = ROOT/"data/games_steam.csv"


def reference(case):
    def describe(rule):
        if rule.startswith("~"):
            return "Исключить игру-образец "+rule[1:]
        if rule.startswith("!"):
            return "Не допускаются признаки "+rule[1:].replace("|",", ")
        if rule.startswith("h") and rule[1:].isdigit():
            return "Длительность до "+rule[1:]+" часов"
        if rule in ("PC","Xbox","Switch","PlayStation","Mobile"):
            return "Платформа "+rule
        return {"free":"Бесплатная игра","coop":"Есть кооператив","easy":"Лёгкая сложность"}.get(
            rule,"Жанр или свойство игры — "+" или ".join(rule.split("|")))
    return ". ".join(describe(t) for t in case["criteria"].split(";"))+"."


def build_metrics():
    from langchain_ollama import ChatOllama, OllamaEmbeddings
    from ragas.metrics import Faithfulness, ResponseRelevancy, LLMContextRecall, LLMContextPrecisionWithReference
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.run_config import RunConfig
    cfg=RunConfig(timeout=900,max_retries=2,max_wait=10,max_workers=1)
    judge=LangchainLLMWrapper(ChatOllama(model=JUDGE,base_url=BASE,temperature=0,seed=42,
          num_ctx=16384,num_predict=4096,client_kwargs={"timeout":900}),run_config=cfg)
    emb=LangchainEmbeddingsWrapper(OllamaEmbeddings(model=EMBED,base_url=BASE),run_config=cfg)
    return dict(zip(METRICS,[Faithfulness(llm=judge),ResponseRelevancy(llm=judge,embeddings=emb),
           LLMContextPrecisionWithReference(llm=judge),LLMContextRecall(llm=judge)],strict=True))


class Recorder:
    repair_explanations=True
    def __init__(self,llm):
        self.llm=llm
        self.calls=[]

    @property
    def available(self):
        return self.llm.available

    def json(self,system,user):
        start=time.perf_counter()
        data=self.llm.json(system,user)
        request=json.loads(user)
        role=classify_agent(system)
        self.calls.append(dict(agent=role,kind=role,
             request=request,response=data,meta=dict(self.llm.last_meta),
             seconds=round(time.perf_counter()-start,3),error=self.llm.last_error))
        return data


def collect(agent,case,rec,db):
    rec.calls.clear()
    started=time.perf_counter()
    messages=case["query"].split(" // ")
    for msg in messages:
        reply=agent.chat(case["id"],msg)
    agent_status=validate_agent_calls(
        rec.calls, reply.diagnostics.get("agents", {}), expected_planner_calls=len(messages)
    )
    valid=all(agent_status.values()) and len({g["id"] for g in reply.results})==5
    contexts=[]
    quality_calls=[c for c in rec.calls if c["agent"]=="quality"]
    if quality_calls:
        last_planner=max((i for i,c in enumerate(rec.calls) if c["agent"]=="planner"),default=-1)
        full_request=next((c for c in rec.calls[last_planner+1:] if c["agent"]=="quality"),None)
        for record in full_request["request"]["games"] if full_request else []:
            game=agent.catalog.by_id[record["id"]]
            contexts.append(json.dumps(dict(record,year=game.year,platforms=game.platforms,
                              price_tier=game.price_tier),ensure_ascii=False))
    ids=[g["id"] for g in reply.results[:5]]
    hits=sum(all(check(db[gid],cond) for cond in case["criteria"].split(";")) for gid in set(ids))
    return dict(id=case["id"],user_input=case["query"].replace(" // ","\n"),reference=reference(case),
        response=reply.reply,retrieved_contexts=contexts,ids=ids,precision_at_5=hits/5,
        diagnostics=reply.diagnostics,trace=reply.trace,all_llm=valid,agent_status=agent_status,
        explanation_source=reply.explain_source,calls=list(rec.calls),
        agent_seconds=round(time.perf_counter()-started,3),scores={},errors={})


def collect_safely(agent,case,rec,db):
    """Turn a scenario-level exception into a saved failed row instead of aborting the batch."""
    started=time.perf_counter()
    try:
        return collect(agent,case,rec,db)
    except Exception as exc:
        messages=case.get("query","").split(" // ")
        status=validate_agent_calls(
            rec.calls,{},expected_planner_calls=max(1,len(messages))
        )
        try:
            expected=reference(case)
        except Exception:
            expected=""
        return dict(
            id=case.get("id","unknown"),
            user_input=case.get("query","").replace(" // ","\n"),
            reference=expected,response="",retrieved_contexts=[],ids=[],
            precision_at_5=None,diagnostics={},trace=[],all_llm=False,
            agent_status=status,explanation_source="error",calls=list(rec.calls),
            agent_seconds=round(time.perf_counter()-started,3),scores={},
            errors={"agent_pipeline":f"{type(exc).__name__}: {str(exc)[:500]}"},
        )


def summarize(rows,expected):
    completed=[r for r in rows if all(k in r.get("scores",{}) and math.isfinite(r["scores"][k]) for k in METRICS)]
    complete=len(completed)==len(rows)==expected
    full_llm=sum(bool(r.get("all_llm")) for r in rows)
    failed=[r for r in rows if not r.get("all_llm",False)]
    precision=[r.get("precision_at_5") for r in rows
               if isinstance(r.get("precision_at_5"),(int,float)) and math.isfinite(r["precision_at_5"])]
    timings=[r.get("agent_seconds") for r in rows
             if isinstance(r.get("agent_seconds"),(int,float)) and math.isfinite(r["agent_seconds"])]
    return dict(expected=expected,attempted=len(rows),full_llm=full_llm,
        failed_scenarios=len(failed),failed_case_ids=[r.get("id") for r in failed],
        input_tokens=sum(c.get("meta",{}).get("prompt_eval_count") or 0 for r in rows for c in r.get("calls",[])),
        output_tokens=sum(c.get("meta",{}).get("eval_count") or 0 for r in rows for c in r.get("calls",[])),
        calls=sum(len(r.get("calls",[])) for r in rows),
        agent_calls={role:sum(c.get("agent")==role for r in rows for c in r.get("calls",[])) for role in AGENT_ROLES},
        agent_scenarios={role:sum(bool(r.get("agent_status",{}).get(role)) for r in rows) for role in AGENT_ROLES},
        agent_p95_seconds=sorted(timings)[math.ceil(len(timings)*.95)-1] if timings else None,
        scored=len(completed),ragas_complete=complete,
        precision_at_5=mean(precision) if len(precision)==expected else None,
        ragas_mean={k:mean(r["scores"][k] for r in completed) for k in METRICS} if complete else None)


def save(path,report):
    report["summary"]=summarize(report["rows"],report["config"]["n"])
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    tmp.replace(path)
    totals=report["summary"]
    cfg=report["config"]
    lines=["GameMatch AI · Локальная проверка", "",
           f"Модель агента — {cfg['agent']}",f"Модель оценки — {cfg['judge']}",
           f"Версия RAGAS — {cfg['ragas']}",f"Обработано запросов — {totals['attempted']} из {totals['expected']}",
           f"Полностью модельные ответы — {totals['full_llm']}",
           f"Сценарии с ошибкой или резервным ответом — {totals['failed_scenarios']}",
           f"Вычислены все четыре метрики — {totals['scored']} из {totals['expected']}"]
    lines.extend([f"Вызовов к модели — {totals['calls']}",
        f"Входные и выходные токены по счётчикам Ollama — {totals['input_tokens']} / {totals['output_tokens']}",
        f"P95 полного диалога без судьи — {totals['agent_p95_seconds']} с",
        "Локальный запуск без тарифа API. Затраты на оборудование не измерялись."])
    labels={"planner":"Planner","retrieval":"Retrieval","ranking":"Ranking","quality":"Quality"}
    for role,label in labels.items():
        lines.append(f"{label}: {totals['agent_calls'][role]} вызовов; успешных сценариев — {totals['agent_scenarios'][role]} из {totals['attempted']}")
    if totals['precision_at_5'] is not None:
        lines.append(f"Precision@5 по каталогу — {totals['precision_at_5']:.1%}")
    if totals['ragas_complete']:
        lines.extend([f"{key} — {value:.4f}" for key,value in totals['ragas_mean'].items()])
    else:
        lines.append("Итоговые оценки RAGAS пока недоступны.")
    if totals["full_llm"] != totals["attempted"]:
        lines.append("Есть ответы с заменами или неполным протоколом. Это проверка всей системы.")
    for row in report["rows"]:
        for name,error in row.get("errors",{}).items():
            lines.append(f"{row.get('id','unknown')} · {name}: {error}")
    lines.append("Эталон задан условиями сценария. Ручной экспертной разметки нет.")
    path.with_suffix(".txt").write_text("\n".join(lines),encoding="utf-8-sig")


async def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--limit",type=int,default=1)
    ap.add_argument("--pull",action="store_true")
    ap.add_argument("--out",type=Path,default=ROOT/"results/local.json")
    ap.add_argument("--agent-only",action="store_true")
    args=ap.parse_args()
    settings=replace(get_settings(),llm_model=AGENT,llm_provider="ollama",llm_base_url=BASE,
                   force_offline=False,openai_api_key=None,llm_api_key=None,data_path=DB,clarify_mode="auto")
    with CASES.open(encoding="utf-8-sig") as file:
        cases=list(csv.DictReader(file,delimiter="\t"))
    with SOURCE.open(encoding="utf-8-sig") as file:
        db={g["id"]:g for g in csv.DictReader(file)}
    if not 1<=args.limit<=len(cases):
        sys.exit("Лимит вне диапазона")
    llm=OllamaLLM(settings)
    try:
        version=llm.request("/api/version",timeout=10)["version"]
    except Exception as exc:
        sys.exit("Ollama недоступна. Проверка не проведена. "+str(exc))
    models=[AGENT] if args.agent_only else [AGENT,JUDGE,EMBED]
    for name in models:
        try:
            llm.request("/api/show",{"model":name},timeout=30)
        except Exception:
            if not args.pull:
                sys.exit("Нет модели "+name)
            print("Загрузка",name,flush=True)
            llm.request("/api/pull",{"model":name,"stream":False},timeout=7200)
            llm.request("/api/show",{"model":name},timeout=30)
    if not llm.probe():
        sys.exit(llm.last_error)
    tags=llm.request("/api/tags")["models"]
    digests={n:next((m["digest"] for m in tags if m["name"] in (n,n+":latest")),None) for n in models}
    if not args.agent_only:
        from ragas import SingleTurnSample
        from importlib.metadata import version as pkg_version
        metrics=build_metrics()
    config=dict(n=args.limit,models=digests,server=version,agent=AGENT,
         judge=None if args.agent_only else JUDGE,embeddings=None if args.agent_only else EMBED,
         ragas=None if args.agent_only else pkg_version("ragas"),
         hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (SOURCE,CASES,DB,Path(__file__),*sorted((ROOT/"gamematch").rglob("*.py")))})
    path=args.out
    print("Отчёт",path,flush=True)
    path.parent.mkdir(parents=True,exist_ok=True)
    report=json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(config=config,rows=[])
    if report["config"]!=config:
        sys.exit("Конфигурация изменилась. Выберите новый --out для независимого запуска.")
    rec=Recorder(llm)
    agent=GameMatchAgent(llm=rec,settings=settings)
    for i,case in enumerate(cases[:args.limit]):
        case["id"]=f"test-{i+1:02}"
        previous=report["rows"][i] if len(report["rows"])>i else None
        if previous is not None and previous.get("all_llm",False):
            row=previous
        else:
            row=collect_safely(agent,case,rec,db)
            row["attempt"]=int((previous or {}).get("attempt",0))+1
            if previous is None:
                report["rows"].append(row)
            else:
                row["previous_errors"]=previous.get("errors",{})
                report["rows"][i]=row
            save(path,report)
        print(row["id"],row["explanation_source"],row["all_llm"],flush=True)
        print("Проверка",row.get("diagnostics",{}),"игры",row.get("ids",[]),
              "Precision@5",row.get("precision_at_5"),flush=True)
        for call in row.get("calls",[]):
            meta=call.get("meta",{})
            response=call.get("response") or {}
            print(call.get("agent"),meta,list(response.keys()) if isinstance(response,dict) else [],
                  call.get("error"),flush=True)
        if not row["all_llm"]:
            failed=[role for role,ok in row.get("agent_status",{}).items()
                    if not ok and role!="unclassified_calls"]
            reason=row.get("errors",{}).get("agent_pipeline")
            print("Сценарий не пройден; перехожу к следующему.",
                  "Роли:",", ".join(failed),reason or "",flush=True)
    if not args.agent_only:
        for row in report["rows"]:
            if not row["retrieved_contexts"] or not row["response"]:
                row["errors"]["input"]="Нет контекстов или ответа"
                save(path,report)
                continue
            sample=SingleTurnSample(**{k:row[k] for k in ("user_input","reference","response","retrieved_contexts")})
            for name,metric in metrics.items():
                if name in row["scores"]:
                    continue
                try:
                    score=float(await metric.single_turn_ascore(sample))
                    if not math.isfinite(score):
                        raise ValueError("Non-finite result")
                    row["scores"][name]=score
                    row["errors"].pop(name,None)
                except Exception as exc:
                    row["errors"][name]=type(exc).__name__+": "+str(exc)[:300]
                save(path,report)
                print(row["id"],name,row["scores"].get(name,"FAILED"),flush=True)
    save(path,report)
    print(report["summary"],flush=True)
    if not args.agent_only and not report["summary"]["ragas_complete"]:
        sys.exit("Неполная оценка. Повторите запуск для пропущенных метрик.")
    if report["summary"]["full_llm"]<args.limit:
        sys.exit("Есть ответы с заменами. Отдельно укажите долю полностью модельных ответов.")


if __name__=="__main__":
    asyncio.run(main())
