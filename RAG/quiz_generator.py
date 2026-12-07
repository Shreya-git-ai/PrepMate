import json
import re

from RAG.config import groq_client, model_name
from RAG.prompts import QUIZ_SYSTEM_PROMPT
from RAG.retriever import search, format_with_citations
from api.exceptions import NoStudyMaterialError, QuizGenerationError, translate_ai_error

def generate_quiz(topic, user_id, num_questions=5, n_context_chunks=6, document_id=None):

    # Topic ko semantic search query ki tarah use kar rahe hain
    results = search(
        topic,
        user_id=user_id,
        n_results=n_context_chunks,
        document_id=document_id,
        topic=topic,
    )

    # Check karo ki kuch study material mila bhi hai ya nahi
    if not results["documents"][0]:

        raise NoStudyMaterialError(topic)

    # Retrieved chunks ko readable context mein convert karo
    context = format_with_citations(results)

    prompt = f"""
Study material context (topic: "{topic}"):

{context}

Generate {num_questions} multiple-choice questions testing
understanding of "{topic}" based ONLY on the context above.

Rules:

- Each question has exactly 4 options
- Only one option should be correct
- Wrong options should be plausible
- "correct_answer" must be copied EXACTLY from the options list
- "explanation" should briefly explain why the answer is correct
- "source" should contain the citation from the context
- Return ONLY a JSON array
- No markdown fences
- No extra text

Schema for each question:

{{
    "question": "...",
    "options": ["...", "...", "...", "..."],
    "correct_answer": "...",
    "explanation": "...",
    "source": "..."
}}
"""

    # Groq call
    try:
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_QUIZ_MODEL", "openai/gpt-oss-20b"),
            messages=[
                {"role": "system", "content": QUIZ_SYSTEM_PROMPT},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="quiz generation") from exc

    # LLM response se JSON questions nikaalo
    try:
        questions = _parse_json_array(response.choices[0].message.content)
    except (ValueError, TypeError) as exc:
        raise QuizGenerationError("The quiz response could not be read. Please try again.") from exc

    # Invalid questions ko remove karo
    valid_questions = _validate_questions(questions)
    if not valid_questions:
        raise QuizGenerationError("The quiz response did not contain valid questions. Please try again.")
    return valid_questions


def _validate_questions(questions):

    if not isinstance(questions, list):
        return []

    valid = []

    for q in questions:

        if not isinstance(q, dict):
            continue

        # Required fields present hain?
        if not all(
            key in q
            for key in (
                "question",
                "options",
                "correct_answer"
            )
        ):
            continue

        # Exactly 4 options honi chahiye
        if not isinstance(q["options"], list):
            continue

        if len(q["options"]) != 4:
            continue

        # Correct answer options mein actually present hai?
        if q["correct_answer"] not in q["options"]:
            continue

        valid.append(q)

    return valid


def _parse_json_array(raw):

    if not isinstance(raw, str):
        raise QuizGenerationError("The quiz response was empty. Please try again.")

    # Markdown fences remove karo
    cleaned = re.sub(
        r"^```json|```$",
        "",
        raw.strip(),
        flags=re.MULTILINE
    ).strip()

    # Pehle direct JSON parse try karo
    try:
        return json.loads(cleaned)

    except json.JSONDecodeError:
        pass

    # Agar extra text hai toh individual [...] blocks find karo
    matches = re.findall(
        r"\[[^\[\]]*\]",
        cleaned,
        re.DOTALL
    )

    # Last block ko pehle try karo
    for match in reversed(matches):

        try:
            parsed = json.loads(match)

            if isinstance(parsed, list):
                return parsed

        except json.JSONDecodeError:
            continue

    raise QuizGenerationError("The quiz response was not valid JSON. Please try again.")


if __name__ == "__main__":

    topic = input(
        "Generate quiz for topic: "
    )

    quiz = generate_quiz(
        topic,
        user_id=int(input("User ID: ")),
        num_questions=3
    )

    for i, q in enumerate(quiz, 1):

        print(
            f"\nQ{i}. {q['question']}"
        )

        for option in q["options"]:

            marker = "✓" if (
                option == q["correct_answer"]
            ) else " "

            print(
                f"  [{marker}] {option}"
            )

        print(
            f"  Explanation: {q['explanation']}"
        )

        print(
            f"  Source: {q.get('source', 'N/A')}"
        )
