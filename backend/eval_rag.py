"""Evaluate YumQuest.

Questions in eval_questions.json. A retrieved recipe counts as
RELEVANT if its title or ingredients contain at least one of the question's "any_of" words.
Every run appends rows to eval_results.csv.
"""
import argparse
import csv
import json
import os
import re
import statistics
from datetime import datetime

import rag

QUESTIONS_FILE = "eval_questions.json"
RESULTS_FILE = "eval_results.csv"
COLUMNS = ["timestamp", "run", "question", "type", "hit", "first_hit_rank", "best_distance",
        "mentions_source", "no_match", "seconds", "prompt_tokens", "completion_tokens", "cost_usd", "error"]


def is_relevant(recipe, words):
    _id, title, ingredients, _direction, _distance = recipe
    return any(w in (title + " " + ingredients).lower() for w in words)


def short_title(title):
    """'Mapo Tofu (麻婆豆腐)' -> 'mapo tofu' so an answer that drops the brackets still matches."""
    return re.split(r"\s*[\(–—]\s*", title.strip("'\" "))[0].lower()


def evaluate_one(q, provider):
    row = dict.fromkeys(COLUMNS)
    row.update(question=q["question"], type=q["type"])
    try:
        # apply_cutoff=False: we want the RAW distances, so MAX_DISTANCE cannot distort the evaluation
        recipes = rag.search(q["question"], apply_cutoff=False)
    except rag.YumQuestError as e:
        row["error"] = str(e)          # retrieval itself failed (database problem)
        return row, []
    row["best_distance"] = round(recipes[0][4], 4)
    if q["type"] == "on_topic":
        ranks = [i for i, r in enumerate(recipes, 1) if is_relevant(r, q["any_of"])]
        row["first_hit_rank"] = ranks[0] if ranks else None
        row["hit"] = bool(ranks)
    if provider:
        try:
            res = rag.answer_question(q["question"], provider, save=False)
            text = res["answer"].lower()
            row["no_match"] = res["no_match"]
            row["mentions_source"] = any(short_title(r[1]) in text for r in res["recipes"])
            row.update(seconds=round(res["seconds"], 2), prompt_tokens=res["prompt_tokens"],
                    completion_tokens=res["completion_tokens"], cost_usd=res["cost"])
        except rag.YumQuestError as e:
            row["error"] = str(e)      # the LLM failed, but the retrieval result above is still valid
    return row, recipes


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llm", action="store_true", help="also generate answers (costs money)")
    ap.add_argument("--provider", default=rag.DEFAULT_PROVIDER, choices=["openai", "bedrock"])
    args = ap.parse_args()
    provider = args.provider if args.llm else None
    run = f"{provider}:{rag.MODELS[provider]}" if provider else "retrieval-only"

    with open(QUESTIONS_FILE, encoding="utf-8") as f:
        questions = json.load(f)
    print(f"Run: {run} | {len(questions)} questions | MAX_DISTANCE={rag.MAX_DISTANCE}\n")

    rows, misses = [], []
    for q in questions:
        row, recipes = evaluate_one(q, provider)
        row.update(timestamp=datetime.now().isoformat(timespec="seconds"), run=run)
        rows.append(row)
        if row["best_distance"] is None:
            print(f"  ERROR  {q['question']}\n         {row['error']}")
            continue
        if q["type"] == "on_topic" and not row["hit"]:
            misses.append((q["question"], [r[1] for r in recipes]))
        mark = {True: "hit ", False: "MISS", None: "off "}[row["hit"]]
        print(f"  {mark}  best distance {row['best_distance']:.3f}  {q['question']}")
        if row["error"]:
            print(f"         answer failed: {row['error']}")

    retrieved = [r for r in rows if r["best_distance"] is not None]
    on = [r for r in retrieved if r["type"] == "on_topic"]
    off = [r for r in retrieved if r["type"] == "off_topic"]
    answered = [r for r in rows if r["seconds"] is not None]

    print("\n=== Retrieval (is a relevant recipe in the top 5?) ===")
    hits = sum(r["hit"] for r in on)
    print(f"hit@5: {hits}/{len(on)} ({pct(hits, len(on))})")
    if on:
        mrr = statistics.mean((1 / r["first_hit_rank"]) if r["first_hit_rank"] else 0 for r in on)
        print(f"MRR:   {mrr:.2f}   (1.0 = relevant recipe always ranked first)")
    for question, titles in misses:
        print(f"  missed: {question!r}\n          got: {titles}")

    if on and off:
        on_hit_d = [r["best_distance"] for r in on if r["hit"]]
        off_d = [r["best_distance"] for r in off]
        print("\n=== Distance cutoff (for MAX_DISTANCE) ===")
        print(f"on-topic best distances (hits only): {min(on_hit_d):.3f} .. {max(on_hit_d):.3f}")
        print(f"off-topic best distances:            {min(off_d):.3f} .. {max(off_d):.3f}")
        if max(on_hit_d) < min(off_d):
            print(f"Separable. Suggested MAX_DISTANCE={(max(on_hit_d) + min(off_d)) / 2:.3f}  (put it in .env, re-run)")
        else:
            print("The ranges overlap, so a distance cutoff alone cannot separate on- from off-topic questions.\n"
                "That is why the prompt also tells the LLM to say when no recipe fits.")

    if provider:
        print(f"\n=== Answers ({run}) ===")
        on_ans = [r for r in answered if r["type"] == "on_topic"]
        off_ans = [r for r in answered if r["type"] == "off_topic"]
        src = sum(bool(r["mentions_source"]) for r in on_ans)
        print(f"on-topic answers that name a retrieved recipe: {src}/{len(on_ans)} ({pct(src, len(on_ans))})")
        declined = sum(1 for r in off_ans if r["no_match"] or not r["mentions_source"])
        print(f"off-topic questions correctly declined:        {declined}/{len(off_ans)} ({pct(declined, len(off_ans))})")
        timed = [r["seconds"] for r in answered if r["seconds"]]
        if timed:
            print(f"avg LLM time: {statistics.mean(timed):.1f}s   max: {max(timed):.1f}s")
        costs = [r["cost_usd"] for r in answered if r["cost_usd"] is not None]
        print(f"total cost: ${sum(costs):.4f} over {len(costs)} answers" if costs else "total cost: unknown")
    print(f"\nquestions with an error: {sum(1 for r in rows if r['error'])}/{len(rows)}")

    if not retrieved:
        print("\nNothing could be evaluated (is the database reachable?). Results file not changed.")
        return
    new_file = not os.path.exists(RESULTS_FILE)
    with open(RESULTS_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new_file:
            w.writeheader()
        w.writerows(rows)
    print(f"Appended {len(rows)} rows to {RESULTS_FILE}")


if __name__ == "__main__":
    main()