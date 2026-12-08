import difflib
import json
import os
import random
import re

from RAG.config import groq_client, model_name
from RAG.prompts import QUIZ_SYSTEM_PROMPT
from RAG.retriever import search, format_with_citations
from api.exceptions import NoStudyMaterialError, QuizGenerationError, translate_ai_error

FORBIDDEN_PHRASES = (
    "the context", "the document", "the text", "the passage",
    "according to the notes", "as per",
)
_FORBIDDEN_RE = re.compile(r"\b(?:the\s+context|the\s+document|the\s+text|the\s+passage|according\s+to\s+the\s+notes|as\s+per)\b", re.I)


def _normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def _validate_questions(questions, existing=None):
    """Validate quiz items and discard exact or near-duplicate questions."""
    if not isinstance(questions, list):
        return []
    valid, seen = [], [_normalize(q.get("question", "")) for q in (existing or [])]
    for item in questions:
        if not isinstance(item, dict):
            continue
        question, options, answer = item.get("question"), item.get("options"), item.get("correct_answer")
        if not isinstance(question, str) or not question.strip() or _FORBIDDEN_RE.search(question):
            continue
        if not isinstance(options, list) or len(options) != 4 or not all(isinstance(x, str) and x.strip() for x in options):
            continue
        if len({_normalize(option) for option in options}) != 4 or answer not in options:
            continue
        normalized = _normalize(question)
        if any(normalized == old or difflib.SequenceMatcher(None, normalized, old).ratio() >= 0.88 for old in seen):
            continue
        seen.append(normalized)
        clean = dict(item)
        clean["options"] = list(options)
        random.shuffle(clean["options"])
        valid.append(clean)
    return valid


def _parse_json_array(raw):
    if not isinstance(raw, str):
        raise QuizGenerationError("The quiz response was empty. Please try again.")
    cleaned = re.sub(r"^```json|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        matches = re.findall(r"\[[\s\S]*\]", cleaned)
        for match in reversed(matches):
            try:
                parsed = json.loads(match)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                continue
    raise QuizGenerationError("The quiz response was not valid JSON. Please try again.")


def _call_quiz(topic, context, count):
    prompt = f'''Study material for topic "{topic}":\n\n{context}\n\nGenerate {count} multiple-choice questions based ONLY on the material. Questions must be self-contained and understandable without seeing these excerpts. Never refer to the context, document, text, passage, or notes. Aim for 40% conceptual understanding, 30% applied/code-output, and 30% recall. Provide exactly four options total: one correct answer and three plausible wrong choices similar in length to the correct choice. Explain the underlying concept briefly. Return JSON only, with question, options, correct_answer, explanation, source.'''
    try:
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_QUIZ_MODEL", "openai/gpt-oss-20b"),
            messages=[{"role": "system", "content": QUIZ_SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            temperature=0.4,
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="quiz generation") from exc
    return _parse_json_array(response.choices[0].message.content)


def _judge_questions(questions, context):
    prompt = "For each numbered question, decide whether its stated correct answer is supported by the supplied study material. Return only a JSON array of booleans in the same order.\n\nMATERIAL:\n" + context + "\n\nQUESTIONS:\n" + json.dumps([{ "question": q["question"], "correct_answer": q["correct_answer"]} for q in questions])
    kwargs = {"model": model_name("GROQ_QUIZ_MODEL", "openai/gpt-oss-20b"), "messages": [{"role": "user", "content": prompt}], "temperature": 0}
    try:
        response = groq_client().chat.completions.create(**kwargs, reasoning_effort="none")
    except TypeError:
        try:
            response = groq_client().chat.completions.create(**kwargs)
        except Exception as exc:
            raise translate_ai_error(exc, context="quiz grounding check") from exc
    except Exception as exc:
        raise translate_ai_error(exc, context="quiz grounding check") from exc
    try:
        verdicts = json.loads(response.choices[0].message.content)
    except (json.JSONDecodeError, TypeError):
        return [False] * len(questions)
    return [q for q, verdict in zip(questions, verdicts) if verdict is True] if isinstance(verdicts, list) else []


def generate_quiz(topic, user_id, num_questions=5, n_context_chunks=6, document_id=None):
    results = search(topic, user_id=user_id, n_results=n_context_chunks, document_id=document_id, topic=topic)
    if not results["documents"][0]:
        raise NoStudyMaterialError(topic)
    context = format_with_citations(results)
    questions = _validate_questions(_call_quiz(topic, context, num_questions))
    if os.getenv("QUIZ_JUDGE") == "1" and questions:
        questions = _judge_questions(questions, context)
    if len(questions) < num_questions:
        remainder = num_questions - len(questions)
        retry = _validate_questions(_call_quiz(topic, context, remainder), existing=questions)
        if os.getenv("QUIZ_JUDGE") == "1" and retry:
            retry = _judge_questions(retry, context)
        questions.extend(retry[:remainder])
    if not questions:
        raise QuizGenerationError("The quiz response did not contain valid questions. Please try again.")
    return questions[:num_questions]


if __name__ == "__main__":
    selected_topic = input("Generate quiz for topic: ")
    quiz = generate_quiz(selected_topic, user_id=int(input("User ID: ")), num_questions=3)
    for i, question in enumerate(quiz, 1):
        print(f"\nQ{i}. {question['question']}")
        for option in question["options"]:
            print(f"  [{'x' if option == question['correct_answer'] else ' '}] {option}")
        print(f"  Explanation: {question.get('explanation', '')}")
        print(f"  Source: {question.get('source', 'N/A')}")
