import argparse
import asyncio
import json
import math
import os
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gamematch.agent import GameMatchAgent
from gamematch.config import get_settings


def build_metrics():
    from ragas.metrics import Faithfulness, ResponseRelevancy, LLMContextRecall, LLMContextPrecisionWithReference
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings
    judge = LangchainLLMWrapper(ChatOpenAI(model=os.environ.get("RAGAS_JUDGE","gpt-4o"),temperature=0))
    emb = LangchainEmbeddingsWrapper(OpenAIEmbeddings(model="text-embedding-3-small"))
    return [Faithfulness(llm=judge), ResponseRelevancy(llm=judge,embeddings=emb),
            LLMContextPrecisionWithReference(llm=judge), LLMContextRecall(llm=judge)]


async def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ragas", action="store_true")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--cases", type=Path, default=ROOT/"evaluation/holdout.json")
    ap.add_argument("--out", type=Path, default=ROOT/"evaluation/live_results.json")
    args = ap.parse_args()
    settings = get_settings()
    if settings.force_offline or (settings.llm_provider != "ollama" and not settings.llm_enabled):
        sys.exit("Нет настроенной LLM или включён офлайн-режим.")
    if args.ragas and not os.getenv("OPENAI_API_KEY"):
        sys.exit("Для судьи RAGAS нужен OPENAI_API_KEY.")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if not 1 <= args.limit <= len(cases):
        sys.exit("Проверьте --limit")
    agent = GameMatchAgent()
    if not agent.llm.available:
        sys.exit("LLM недоступна.")
    metrics = build_metrics() if args.ragas else []
    report = {"provider":settings.llm_provider,"model":getattr(agent.llm,"model",settings.llm_model),
              "judge":os.getenv("RAGAS_JUDGE","gpt-4o") if metrics else None,"rows":[]}
    original = agent.llm.json
    calls = []

    def trace(system, user):
        data = original(system, user)
        calls.append(isinstance(data,dict) and bool(data))
        return data

    agent.llm.json = trace
    for case in cases[:args.limit]:
        calls.clear()
        for msg in case["messages"]:
            reply = agent.chat(case["id"],msg)
        if len(calls)<2 or not all(calls) or reply.explain_source!="llm" or len(reply.results)!=5:
            raise RuntimeError(f"{case['id']}: неполный ответ модели, проверка не пройдена")

        reference = case.get("reference") or ("Все пять игр должны удовлетворять условиям. " +
            "Платформа " + case["platform"] + ". Обязательные группы тегов " +
            ", ".join(" или ".join(group) for group in case["required"]) +
            (". Только бесплатные" if case.get("free") else "") +
            (". Нужен кооператив" if case.get("coop") else "") +
            (f". Максимум {case['limit']} ч" if case.get("limit") else "") +
            (". Исключить " + ", ".join(case["exclude"]) if case.get("exclude") else ""))
        contexts = [json.dumps({k:g[k] for k in ("title","year","platforms","tags","genres","description",
                    "hours","difficulty","coop","price_tier")},ensure_ascii=False) for g in reply.results]
        row = dict(id=case["id"],user_input="\n".join(case["messages"]),response=reply.reply,
                   retrieved_contexts=contexts,reference=reference)
        scores = {}
        if metrics:
            from ragas import SingleTurnSample
            sample = SingleTurnSample(**{k:v for k,v in row.items() if k!="id"})
            for metric in metrics:
                value = float(await metric.single_turn_ascore(sample))
                if not math.isfinite(value):
                    raise ValueError(f"{case['id']} {metric.name}: invalid score")
                scores[metric.name] = value
        report["rows"].append(dict(row,scores=scores))
        report["mean"] = {key:mean(r["scores"][key] for r in report["rows"]) for key in scores}
        args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("LLM OK",len(report["rows"]),report["mean"])


if __name__ == "__main__":
    asyncio.run(run())
