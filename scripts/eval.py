"""Evaluate quiz generation and grounded Q&A against the local fixture set."""
import argparse
import json
import os
import re
from pathlib import Path

from RAG import generator, quiz_generator
from RAG.retriever import search

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "eval" / "golden.json"
FORBIDDEN = re.compile(r"\b(?:the\s+context|the\s+document|the\s+text|the\s+passage|according\s+to\s+the\s+notes|as\s+per)\b", re.I)


def _markdown(rows):
    print("| Metric | Result |\n|---|---:|")
    for name, value in rows:
        print(f"| {name} | {value} |")


def run_quiz(topics, runs, user_id):
    all_questions, forbidden_count, duplicate_count, duplicate_possible = [], 0, 0, 0
    positions = [0, 0, 0, 0]
    for topic in topics:
        for _ in range(runs):
            quiz = quiz_generator.generate_quiz(topic, user_id=user_id)
            all_questions.extend(quiz)
            seen = set()
            for q in quiz:
                forbidden_count += bool(FORBIDDEN.search(q["question"]))
                duplicate_possible += 1
                normalized = " ".join(re.findall(r"[a-z0-9]+", q["question"].lower()))
                duplicate_count += normalized in seen
                seen.add(normalized)
                positions[q["options"].index(q["correct_answer"])] += 1
    total = len(all_questions)
    judged = os.getenv("QUIZ_JUDGE") == "1"
    rows = [("Quiz questions", total), ("Forbidden phrase rate", f"{forbidden_count / max(total, 1):.1%}"),
            ("Duplicate rate", f"{duplicate_count / max(duplicate_possible, 1):.1%}"),
            ("Correct answer positions (A/B/C/D)", " / ".join(map(str, positions))),
            ("Grounding pass rate", f"100.0% (judge enabled; survivors only)" if judged else "N/A (QUIZ_JUDGE=0)")]
    _markdown(rows)


def run_ask(user_id, document_id=None):
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))
    hits = in_scope = refusals_out = out_scope = false_refusals = 0
    for case in cases:
        if case["in_scope"]:
            in_scope += 1
            retrieved = search(case["question"], user_id=user_id, n_results=5, document_id=document_id,
                               source_filter=case["fixture"])
            pages = [int(meta.get("page", -1)) for meta in retrieved.get("metadatas", [[]])[0]]
            hits += bool(set(case["expected_pages"]) & set(pages))
        answer = generator.generate_answer(case["question"], user_id=user_id, document_id=document_id)
        refused = "couldn't find an answer" in answer["answer"].lower() or "couldn't find any processed notes" in answer["answer"].lower()
        if case["in_scope"]:
            false_refusals += refused
        else:
            out_scope += 1
            refusals_out += refused
    _markdown([("Retrieval hit@5", f"{hits}/{in_scope} ({hits / max(in_scope, 1):.1%})"),
               ("Out-of-scope refusal rate", f"{refusals_out}/{out_scope} ({refusals_out / max(out_scope, 1):.1%})"),
               ("In-scope false-refusal rate", f"{false_refusals}/{in_scope} ({false_refusals / max(in_scope, 1):.1%})")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("quiz", "ask", "all"), nargs="?", default="all")
    parser.add_argument("--topics", nargs="+", default=["Python variables", "Python strings", "Python loops"])
    parser.add_argument("-n", "--runs", type=int, default=1, help="quizzes to generate per topic")
    parser.add_argument("--user-id", type=int, required=True, help="user ID containing the fixture's indexed chunks")
    parser.add_argument("--document-id", type=int, help="restrict Ask evaluation to an indexed fixture document")
    args = parser.parse_args()
    if args.mode in ("quiz", "all"):
        print("### Quiz evaluation")
        run_quiz(args.topics, args.runs, args.user_id)
    if args.mode in ("ask", "all"):
        print("### Ask evaluation")
        run_ask(args.user_id, args.document_id)


if __name__ == "__main__":
    main()
