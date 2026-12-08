import { createFileRoute, Link, useSearch } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import type { CSSProperties } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";

export const Route = createFileRoute("/progress")({
  validateSearch: (search: Record<string, unknown>) => ({
    run_id: typeof search["run_id"] === "number" ? (search["run_id"] as number) : undefined,
  }),
  head: () => ({ meta: [{ title: "Results & progress — PrepMate" }] }),
  component: ProgressPage,
});

function ProgressPage() {
  const { run_id: runId } = useSearch({ from: "/progress" });
  const masteryQuery = useQuery({ queryKey: ["mastery", "all"], queryFn: api.getAllMastery });
  const weakQuery = useQuery({
    queryKey: ["mastery", "weak", 0.6, 2],
    queryFn: () => api.getWeakTopics(0.6, 2),
  });
  const historyQuery = useQuery({
    queryKey: ["mastery", "history"],
    queryFn: () => api.getMasteryHistory(),
  });
  const runQuery = useQuery({
    queryKey: ["quiz-run", runId],
    queryFn: () => api.getQuizRun(runId as number),
    enabled: runId !== undefined,
  });
  const mastery = masteryQuery.data ?? [];
  const weakNames = new Set(weakQuery.data ?? []);
  const weakTopics = mastery.filter((item) => weakNames.has(item.topic));
  const needsMore = mastery.filter((item) => item.total_attempts < 2);
  const history = (historyQuery.data ?? []).map((point) => ({
    ...point,
    accuracy: Math.round(point.accuracy * 100),
  }));
  const run = runQuery.data;
  const averageMastery = mastery.length
    ? Math.round(
        (mastery.reduce((sum, item) => sum + item.mastery_score, 0) / mastery.length) * 100,
      )
    : 0;

  return (
    <AppShell
      title={run ? `Quiz results: ${run.topic}` : "Your progress"}
      subtitle={
        run
          ? `You scored ${run.correct} out of ${run.total}.`
          : "Recent-weighted mastery and accuracy history."
      }
      action={
        <Button
          asChild
          variant="secondary"
          className="hidden rounded-xl font-semibold sm:inline-flex"
        >
          <Link to="/quiz">Choose a quiz</Link>
        </Button>
      }
    >
      <div className="progress-dashboard mx-auto flex max-w-6xl flex-col gap-5">
        {runQuery.isPending && runId !== undefined && (
          <p className="text-sm text-muted-foreground">Loading quiz result…</p>
        )}
        <section className="progress-overview">
          <div className="progress-stat-main">
            <div
              className="progress-score-ring"
              style={
                {
                  "--score": `${run ? Math.round(run.accuracy * 100) : averageMastery}%`,
                } as CSSProperties
              }
            >
              <span>{run ? Math.round(run.accuracy * 100) : averageMastery}%</span>
            </div>
            <div>
              <strong>{run ? `${run.correct} of ${run.total}` : `${averageMastery}%`}</strong>
              <span>{run ? `${run.correct} of ${run.total} correct` : "Average mastery"}</span>
            </div>
          </div>
          <div className="progress-stat">
            <span className="progress-stat-icon">⏱️</span>
            <div>
              <span>Time taken</span>
              <strong>
                {run
                  ? `${Math.floor(run.duration_seconds / 60)}:${String(run.duration_seconds % 60).padStart(2, "0")}`
                  : "Keep practicing"}
              </strong>
            </div>
          </div>
          <div className="progress-stat">
            <span className="progress-stat-icon">📚</span>
            <div>
              <strong>{mastery.length}</strong>
              <span>Topics tracked</span>
            </div>
          </div>
        </section>

        <section className="progress-chart-panel rounded-3xl bg-card p-5 shadow-soft sm:p-6">
          <h2 className="text-base font-bold">Accuracy trend</h2>
          <p className="mb-4 text-sm text-muted-foreground">
            Recent quiz results across your study topics.
          </p>
          {historyQuery.isPending ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : history.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No attempts yet. Take a quiz to start your trend.
            </p>
          ) : (
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={history}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(value: string) =>
                      new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
                        month: "short",
                        day: "numeric",
                      })
                    }
                  />
                  <YAxis domain={[0, 100]} tickLine={false} axisLine={false} />
                  <Tooltip formatter={(value) => [`${value}%`, "Accuracy"]} />
                  <Area
                    type="monotone"
                    dataKey="accuracy"
                    stroke="var(--primary)"
                    strokeWidth={2.5}
                    fill="url(#masteryFill)"
                    activeDot={{ r: 5, fill: "var(--primary)" }}
                  />
                  <defs>
                    <linearGradient id="masteryFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="var(--primary)" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>

        <section className="progress-improvement-panel rounded-3xl bg-card p-5 shadow-soft sm:p-6">
          <h2 className="text-base font-bold">Areas for improvement</h2>
          <div className="mt-3 flex flex-col divide-y divide-border">
            {weakTopics.length === 0 && (
              <p className="py-3 text-sm text-muted-foreground">
                No topics currently meet the weak-topic threshold.
              </p>
            )}
            {weakTopics.map((item) => (
              <div key={item.topic} className="progress-improvement-row">
                <div className="progress-topic-name">
                  <p className="truncate font-medium">{item.topic}</p>
                  <p className="text-xs text-muted-foreground">
                    {item.total_attempts} attempts · {Math.round(item.raw_accuracy * 100)}% raw
                    accuracy
                  </p>
                </div>
                <div className="progress-improvement-track">
                  <span style={{ width: `${Math.round(item.mastery_score * 100)}%` }} />
                </div>
                <span className="progress-improvement-value">
                  {Math.round(item.mastery_score * 100)}%
                </span>
                <div className="progress-improvement-actions">
                  <Button asChild size="sm" variant="secondary" className="rounded-lg">
                    <Link to="/revision">Review</Link>
                  </Button>
                  <Button asChild size="sm" variant="outline" className="rounded-lg">
                    <Link to="/quiz" search={{ topic: item.topic }}>
                      Practice quiz
                    </Link>
                  </Button>
                </div>
              </div>
            ))}
          </div>
          {needsMore.length > 0 && (
            <details className="progress-focus-details mt-4 border-t border-border pt-3">
              <summary>
                Topics needing more focus <span>{needsMore.length}</span>
              </summary>
              <div className="progress-focus-list">
                {needsMore.map((item) => (
                  <Link key={item.topic} to="/quiz" search={{ topic: item.topic }}>
                    <span>{item.topic}</span>
                    <span>{item.total_attempts}/2 attempts</span>
                  </Link>
                ))}
              </div>
            </details>
          )}
          <Button asChild className="mt-5 rounded-xl">
            <Link to="/revision">Build my revision plan</Link>
          </Button>
        </section>
      </div>
    </AppShell>
  );
}
