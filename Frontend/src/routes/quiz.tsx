import { createFileRoute, Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Clock, Search, Sparkles, X } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import * as api from "@/lib/api";
import { z } from "zod";

export const Route = createFileRoute("/quiz")({
  validateSearch: z.object({ topic: z.string().optional(), quiz_id: z.coerce.number().optional() }),
  head: () => ({ meta: [{ title: "Practice quiz — PrepMate" }] }),
  component: QuizPage,
});

function QuizPage() {
  const { topic, quiz_id: quizId } = useSearch({ from: "/quiz" });
  const navigate = useNavigate();
  const [topicSearch, setTopicSearch] = useState("");
  const [selectedTopic, setSelectedTopic] = useState("");
  const [questionCount, setQuestionCount] = useState(5);
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard">("medium");
  const topicsQuery = useQuery({
    queryKey: ["topics"],
    queryFn: () => api.getTopics(),
    enabled: !topic && !quizId,
  });
  const historyQuery = useQuery({
    queryKey: ["quiz-history"],
    queryFn: api.getQuizzes,
    enabled: !topic && !quizId,
  });
  const quizQuery = useQuery({
    queryKey: ["quiz", quizId],
    queryFn: () => api.getQuiz(quizId as number),
    enabled: !!quizId,
  });
  const masteryQuery = useQuery({
    queryKey: ["mastery", "all"],
    queryFn: api.getAllMastery,
    enabled: !topic && !quizId,
  });
  const generatedQuiz = useMutation({
    mutationFn: ({
      name,
      count,
      level,
    }: {
      name: string;
      count: number;
      level: "easy" | "medium" | "hard";
    }) => api.generateQuiz(name, count, undefined, level),
    onSuccess: (quiz) =>
      navigate({ to: "/quiz", search: { topic: undefined, quiz_id: quiz.id }, replace: true }),
  });
  const autoStartTopic = useRef<string | null>(null);
  useEffect(() => {
    if (topic && autoStartTopic.current !== topic && !generatedQuiz.isPending) {
      autoStartTopic.current = topic;
      generatedQuiz.mutate({ name: topic, count: questionCount, level: difficulty });
    }
  }, [topic, generatedQuiz, questionCount, difficulty]);

  const quiz = quizQuery.data;
  const [runId, setRunId] = useState<number | null>(null);
  const [runStarting, setRunStarting] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const startedQuiz = useRef<number | null>(null);
  useEffect(() => {
    if (quiz && startedQuiz.current !== quiz.id) {
      startedQuiz.current = quiz.id;
      setRunStarting(true);
      api
        .startQuizRun(quiz.id)
        .then((run) => setRunId(run.id))
        .catch((error) => {
          setRunError(error instanceof Error ? error.message : "Couldn't start this quiz.");
        })
        .finally(() => setRunStarting(false));
    }
  }, [quiz]);

  const [index, setIndex] = useState(0);
  const [choice, setChoice] = useState<number | null>(null);
  const [result, setResult] = useState<api.AttemptResult | null>(null);
  const attemptMutation = useMutation({
    mutationFn: ({
      questionId,
      selected,
      activeRun,
    }: {
      questionId: number;
      selected: string;
      activeRun: number;
    }) => api.submitAttempt(questionId, selected, activeRun),
    onSuccess: setResult,
  });
  const finishMutation = useMutation({
    mutationFn: (activeRun: number) => api.finishQuizRun(activeRun),
    onSuccess: (summary) => navigate({ to: "/progress", search: { run_id: summary.id } }),
  });

  if (!topic && !quizId) {
    const topics = topicsQuery.data?.topics ?? [];
    const history = historyQuery.data ?? [];
    const mastery = masteryQuery.data ?? [];
    const filteredTopics = topics.filter((item) =>
      item.name.toLowerCase().includes(topicSearch.toLowerCase()),
    );
    const selectQuizTopic = (name: string) => setSelectedTopic(name);
    return (
      <AppShell
        title="Choose a quiz"
        subtitle="Pick a topic or reopen one of your saved quizzes."
        action={
          <Button
            className="hidden rounded-xl font-semibold sm:inline-flex"
            onClick={() => document.getElementById("quiz-topic-search")?.focus()}
          >
            <Sparkles className="mr-2 size-4" /> Generate custom quiz
          </Button>
        }
      >
        <div className="quiz-dashboard mx-auto grid max-w-6xl gap-5">
          <section className="quiz-topic-panel rounded-3xl bg-card p-6 shadow-soft">
            <h2 className="text-lg font-bold">Start from a topic</h2>
            <label
              htmlFor="quiz-topic-search"
              className="quiz-topic-search mt-4 flex items-center gap-2 rounded-xl border border-border bg-background px-3"
            >
              <Search className="size-4 shrink-0 text-muted-foreground" />
              <input
                id="quiz-topic-search"
                value={topicSearch}
                onChange={(event) => setTopicSearch(event.target.value)}
                placeholder="Search topics…"
              />
            </label>
            {topicsQuery.isPending ? (
              <p className="mt-3 text-sm text-muted-foreground">Loading topics…</p>
            ) : topics.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">
                Upload and process a PDF to create your topic list.
              </p>
            ) : (
              <div className="quiz-topic-chips mt-3">
                {filteredTopics.map((item) => {
                  const topicMastery = mastery.find((entry) => entry.topic === item.name);
                  const score = Math.round(
                    (topicMastery?.mastery_score ?? item.mastery_score) * 100,
                  );
                  const weak = score < 60;
                  return (
                    <button
                      key={item.id}
                      className={`quiz-topic-chip ${selectedTopic === item.name ? "is-selected" : ""}`}
                      onClick={() => selectQuizTopic(item.name)}
                    >
                      <span>{item.name}</span>
                      <span className="quiz-topic-score">
                        {score}%{weak && <em>Weak</em>}
                      </span>
                    </button>
                  );
                })}
                {filteredTopics.length === 0 && (
                  <p className="text-sm text-muted-foreground">No topics match that search.</p>
                )}
              </div>
            )}
            <div className="quiz-settings-row">
              <span>Quiz settings</span>
              <span>Questions</span>
              <div className="quiz-count-picker" aria-label="Number of questions">
                {[5, 10, 15].map((count) => (
                  <button
                    key={count}
                    type="button"
                    className={questionCount === count ? "is-active" : ""}
                    onClick={() => setQuestionCount(count)}
                  >
                    {count}
                  </button>
                ))}
              </div>
              <span className="quiz-settings-note">Questions per quiz</span>
              <span>Difficulty</span>
              <div className="quiz-count-picker" aria-label="Quiz difficulty">
                {(["easy", "medium", "hard"] as const).map((level) => (
                  <button
                    key={level}
                    type="button"
                    className={difficulty === level ? "is-active" : ""}
                    onClick={() => setDifficulty(level)}
                  >
                    {level.charAt(0).toUpperCase() + level.slice(1)}
                  </button>
                ))}
              </div>
            </div>
            <div className="quiz-topic-footer">
              <p>
                {selectedTopic
                  ? `Ready to practice ${selectedTopic}`
                  : "Select a topic to build your quiz"}
              </p>
              <Button
                disabled={!selectedTopic || generatedQuiz.isPending}
                onClick={() =>
                  selectedTopic &&
                  generatedQuiz.mutate({
                    name: selectedTopic,
                    count: questionCount,
                    level: difficulty,
                  })
                }
              >
                <Sparkles className="mr-2 size-4" />
                {generatedQuiz.isPending ? "Building quiz…" : "Generate quiz"}
              </Button>
            </div>
            {generatedQuiz.isError && (
              <p className="mt-3 text-sm text-destructive">
                {generatedQuiz.error instanceof api.ApiError
                  ? generatedQuiz.error.message
                  : "Quiz generation failed. Please try again."}
              </p>
            )}
          </section>
          <section className="quiz-saved-panel rounded-3xl bg-card p-5 shadow-soft sm:p-6">
            <h2 className="text-lg font-bold">Saved quizzes</h2>
            {historyQuery.isPending ? (
              <p className="mt-3 text-sm text-muted-foreground">Loading saved quizzes…</p>
            ) : history.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">
                Your generated quizzes will be saved here for retakes.
              </p>
            ) : (
              <div className="quiz-table-wrap mt-4">
                <div className="quiz-table-head">
                  <span>MCQ set</span>
                  <span>Topic</span>
                  <span>Questions</span>
                  <span>Created</span>
                  <span>Actions</span>
                </div>
                {history.map((item, index) => (
                  <div key={item.id} className="quiz-table-row">
                    <span className="quiz-set-name">
                      <i className="quiz-row-dot" />
                      {item.topic}
                    </span>
                    <span>
                      <em className={`quiz-category-pill quiz-category-${index % 3}`}>
                        {item.topic}
                      </em>
                    </span>
                    <span>{item.question_count} Qs</span>
                    <span className="quiz-created-date">
                      {new Date(item.created_at).toLocaleDateString()}
                    </span>
                    <span className="quiz-row-actions">
                      <Button
                        size="sm"
                        className="rounded-lg"
                        onClick={() =>
                          navigate({ to: "/quiz", search: { topic: undefined, quiz_id: item.id } })
                        }
                      >
                        Retake
                      </Button>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </AppShell>
    );
  }

  if (generatedQuiz.isPending || (topic && !quizId))
    return (
      <AppShell title="Generating quiz…" subtitle={`Building questions for “${topic}”`}>
        <p className="text-center text-sm text-muted-foreground">This can take a few seconds…</p>
      </AppShell>
    );
  if (generatedQuiz.isError)
    return (
      <AppShell title="Couldn't generate quiz" subtitle={topic ?? undefined}>
        <p className="text-center text-sm text-destructive">
          {generatedQuiz.error instanceof api.ApiError
            ? generatedQuiz.error.message
            : "Quiz generation failed."}
        </p>
        <Button asChild className="mt-4">
          <Link to="/quiz" search={{ topic: undefined, quiz_id: undefined }}>
            Choose another topic
          </Link>
        </Button>
      </AppShell>
    );
  if (quizQuery.isPending || runStarting)
    return (
      <AppShell title="Loading saved quiz…">
        <p className="text-center text-sm text-muted-foreground">Preparing your retake…</p>
      </AppShell>
    );
  if (quizQuery.isError || !quiz)
    return (
      <AppShell title="Couldn't load quiz">
        <p className="text-center text-sm text-destructive">
          {runError || "This saved quiz could not be loaded."}
        </p>
      </AppShell>
    );
  if (runError)
    return (
      <AppShell title="Couldn't start quiz">
        <p className="text-center text-sm text-destructive">{runError}</p>
      </AppShell>
    );

  const questions = quiz.questions;
  const q = questions[index];
  if (!q)
    return (
      <AppShell title="Empty quiz">
        <p>This saved quiz has no questions.</p>
      </AppShell>
    );
  const isLast = index === questions.length - 1;
  const checked = result !== null;

  return (
    <AppShell
      title={`Quiz: ${quiz.topic}`}
      subtitle="Generated from your uploaded notes."
      action={
        <span className="inline-flex items-center gap-1.5 rounded-xl bg-secondary px-3 py-1.5 text-sm font-bold text-secondary-foreground">
          <Clock className="size-4" />
          {index + 1}/{questions.length}
        </span>
      }
    >
      <div className="mx-auto flex max-w-2xl flex-col gap-6">
        <Progress value={((index + (checked ? 1 : 0)) / questions.length) * 100} className="h-2" />
        <div className="rounded-3xl bg-card p-6 shadow-soft md:p-8">
          <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
            Question {index + 1}
          </p>
          <h2 className="mt-2 text-lg font-bold leading-snug">{q.question_text}</h2>
          <div className="mt-6 flex flex-col gap-2.5">
            {q.options.map((option, optionIndex) => {
              const selected = choice === optionIndex;
              const isCorrectOption = checked && option === result?.correct_answer;
              const isWrongSelection = checked && selected && !result?.is_correct;
              return (
                <button
                  key={option}
                  disabled={checked}
                  onClick={() => setChoice(optionIndex)}
                  className={cn(
                    "flex items-center gap-3 rounded-2xl border border-border bg-background p-3.5 text-left text-sm transition-colors hover:border-primary/50",
                    selected && !checked && "border-primary bg-accent",
                    isCorrectOption && "border-success bg-success/12",
                    isWrongSelection && "border-destructive bg-destructive/10",
                  )}
                >
                  <span className="grid size-6 shrink-0 place-items-center rounded-lg bg-secondary text-xs font-bold">
                    {String.fromCharCode(65 + optionIndex)}
                  </span>
                  <span className="flex-1">{option}</span>
                  {isCorrectOption && <Check className="size-4 text-success" />}
                  {isWrongSelection && <X className="size-4 text-destructive" />}
                </button>
              );
            })}
          </div>
          {checked && result?.explanation && (
            <p className="mt-4 rounded-2xl bg-secondary p-4 text-sm">
              <span className="font-bold">Why: </span>
              {result.explanation}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2">
          {!checked ? (
            <Button
              disabled={choice === null || attemptMutation.isPending || runId === null}
              onClick={() => {
                const selected = q.options[choice as number];
                if (selected && runId !== null)
                  attemptMutation.mutate({ questionId: q.id, selected, activeRun: runId });
              }}
              className="rounded-xl px-6 font-semibold"
            >
              {attemptMutation.isPending ? "Checking…" : "Submit answer"}
            </Button>
          ) : isLast ? (
            <Button
              disabled={finishMutation.isPending || runId === null}
              onClick={() => runId !== null && finishMutation.mutate(runId)}
              className="rounded-xl px-6 font-semibold"
            >
              See results
            </Button>
          ) : (
            <Button
              onClick={() => {
                setIndex((value) => value + 1);
                setChoice(null);
                setResult(null);
              }}
              className="rounded-xl px-6 font-semibold"
            >
              Next question
            </Button>
          )}
        </div>
        {attemptMutation.isError && (
          <p className="text-right text-sm text-destructive">
            {attemptMutation.error instanceof Error
              ? attemptMutation.error.message
              : "Couldn't submit your answer."}
          </p>
        )}
      </div>
    </AppShell>
  );
}
