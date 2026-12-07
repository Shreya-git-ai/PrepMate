import { createFileRoute, Link, useSearch } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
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
  const chartData = mastery.map((item) => ({
    name: item.topic,
    accuracy: Math.round(item.mastery_score * 100),
  }));
  const history = (historyQuery.data ?? []).map((point) => ({
    ...point,
    accuracy: Math.round(point.accuracy * 100),
  }));
  const run = runQuery.data;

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
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        {runQuery.isPending && runId !== undefined && (
          <p className="text-sm text-muted-foreground">Loading quiz result…</p>
        )}
        {run && (
          <section className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-3xl bg-primary p-6 text-primary-foreground shadow-soft">
              <p className="text-4xl font-extrabold">{Math.round(run.accuracy * 100)}%</p>
              <p className="mt-1 text-sm">
                {run.correct} of {run.total} correct
              </p>
            </div>
            <div className="rounded-3xl bg-card p-6 shadow-soft">
              <p className="text-4xl font-extrabold">
                {Math.floor(run.duration_seconds / 60)}:
                {String(run.duration_seconds % 60).padStart(2, "0")}
              </p>
              <p className="mt-1 text-sm text-muted-foreground">Time taken</p>
            </div>
            <div className="rounded-3xl bg-card p-6 shadow-soft">
              <p className="text-4xl font-extrabold">{mastery.length}</p>
              <p className="mt-1 text-sm text-muted-foreground">Topics tracked</p>
            </div>
          </section>
        )}

        <section className="rounded-3xl bg-card p-6 shadow-soft">
          <h2 className="font-bold">Accuracy trend</h2>
          <p className="mb-4 text-sm text-muted-foreground">
            Daily results from your saved quiz attempts.
          </p>
          {historyQuery.isPending ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : history.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No attempts yet. Take a quiz to start your trend.
            </p>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={history}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                  <XAxis dataKey="date" tickLine={false} axisLine={false} />
                  <YAxis domain={[0, 100]} tickLine={false} axisLine={false} />
                  <Tooltip />
                  <Line
                    type="monotone"
                    dataKey="accuracy"
                    stroke="var(--primary)"
                    strokeWidth={3}
                    dot
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>

        <section className="rounded-3xl bg-card p-6 shadow-soft">
          <h2 className="font-bold">Recent-weighted mastery by topic</h2>
          {chartData.length > 0 && (
            <div className="mt-4 h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ left: -20, bottom: 50 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                  <XAxis dataKey="name" angle={-20} textAnchor="end" interval={0} height={65} />
                  <YAxis domain={[0, 100]} />
                  <Tooltip />
                  <Bar dataKey="accuracy" fill="var(--primary)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          {chartData.length === 0 && (
            <p className="mt-3 text-sm text-muted-foreground">No topics are indexed yet.</p>
          )}
        </section>

        <section className="rounded-3xl bg-card p-6 shadow-soft">
          <h2 className="font-bold">Weak topics to attack next</h2>
          <div className="mt-4 flex flex-col divide-y divide-border">
            {weakTopics.length === 0 && (
              <p className="py-3 text-sm text-muted-foreground">
                No topics currently meet the weak-topic threshold.
              </p>
            )}
            {weakTopics.map((item) => (
              <div key={item.topic} className="flex flex-wrap items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{item.topic}</p>
                  <p className="text-xs text-muted-foreground">
                    {item.total_attempts} attempts · {Math.round(item.raw_accuracy * 100)}% raw
                    accuracy
                  </p>
                </div>
                <span className="rounded-lg bg-warning px-2.5 py-1 text-xs font-bold">
                  {Math.round(item.mastery_score * 100)}% mastery
                </span>
                <Button asChild size="sm" variant="secondary">
                  <Link to="/revision">Revise</Link>
                </Button>
              </div>
            ))}
          </div>
          {needsMore.length > 0 && (
            <div className="mt-5 border-t border-border pt-4">
              <h3 className="text-sm font-semibold">Needs more attempts</h3>
              {needsMore.map((item) => (
                <p key={item.topic} className="mt-2 text-sm text-muted-foreground">
                  {item.topic} · {item.total_attempts}/2 attempts
                </p>
              ))}
            </div>
          )}
          <Button asChild className="mt-5 rounded-xl">
            <Link to="/revision">Build my revision plan</Link>
          </Button>
        </section>
      </div>
    </AppShell>
  );
}
