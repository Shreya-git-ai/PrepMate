import { createFileRoute, Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Clock, Sparkles, X } from "lucide-react";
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
  const generatedQuiz = useMutation({
    mutationFn: (selectedTopic: string) => api.generateQuiz(selectedTopic, 5),
    onSuccess: (quiz) =>
      navigate({ to: "/quiz", search: { topic: undefined, quiz_id: quiz.id }, replace: true }),
  });
  const autoStartTopic = useRef<string | null>(null);
  useEffect(() => {
    if (topic && autoStartTopic.current !== topic && !generatedQuiz.isPending) {
      autoStartTopic.current = topic;
      generatedQuiz.mutate(topic);
    }
  }, [topic, generatedQuiz]);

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
    return (
      <AppShell title="Choose a quiz" subtitle="Pick a topic or reopen one of your saved quizzes.">
        <div className="mx-auto grid max-w-3xl gap-6">
          <section className="rounded-3xl bg-card p-6 shadow-soft">
            <h2 className="font-bold">Start from a topic</h2>
            {topicsQuery.isPending ? (
              <p className="mt-3 text-sm text-muted-foreground">Loading topics…</p>
            ) : topics.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">
                Upload and process a PDF to create your topic list.
              </p>
            ) : (
              <div className="mt-4 flex flex-wrap gap-2">
                {topics.map((item) => (
                  <Button
                    key={item.id}
                    variant="secondary"
                    className="h-auto min-h-16 justify-between gap-4 py-3"
                    onClick={() =>
                      navigate({ to: "/quiz", search: { topic: item.name, quiz_id: undefined } })
                    }
                  >
                    <span className="flex items-center gap-2 text-left">
                      <Sparkles className="size-4 shrink-0" />
                      {item.name}
                    </span>
                    <span className="text-xs font-normal text-muted-foreground">
                      {history
                        .filter((quizItem) => quizItem.topic === item.name)
                        .reduce((count, quizItem) => count + quizItem.question_count, 0)}{" "}
                      saved questions
                    </span>
                  </Button>
                ))}
              </div>
            )}
          </section>
          <section className="rounded-3xl bg-card p-6 shadow-soft">
            <h2 className="font-bold">Saved quizzes</h2>
            {historyQuery.isPending ? (
              <p className="mt-3 text-sm text-muted-foreground">Loading saved quizzes…</p>
            ) : history.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">
                Your generated quizzes will be saved here for retakes.
              </p>
            ) : (
              <div className="mt-3 divide-y divide-border">
                {history.map((item) => (
                  <div key={item.id} className="flex items-center gap-3 py-3">
                    <div className="min-w-0 flex-1">
                      <p className="font-semibold">{item.topic}</p>
                      <p className="text-xs text-muted-foreground">
                        {item.question_count} questions ·{" "}
                        {new Date(item.created_at).toLocaleDateString()}
                      </p>
                    </div>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        navigate({ to: "/quiz", search: { topic: undefined, quiz_id: item.id } })
                      }
                    >
                      Retake
                    </Button>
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
