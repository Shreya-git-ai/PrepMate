import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { FileText, RotateCcw } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";

export const Route = createFileRoute("/revision")({
  head: () => ({ meta: [{ title: "Revision notes — PrepMate" }] }),
  component: RevisionPage,
});

function RevisionPage() {
  const revisionQuery = useQuery({ queryKey: ["revision"], queryFn: api.getRevision });
  const topics = revisionQuery.data ?? [];

  return (
    <AppShell
      title="Revision plan"
      subtitle={`${topics.length} weak topics with notes grounded in your uploads.`}
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        {revisionQuery.isPending && (
          <p className="text-sm text-muted-foreground">Preparing cited revision notes…</p>
        )}
        {revisionQuery.isError && (
          <p className="text-sm text-destructive">
            Couldn't load revision notes. Please try again.
          </p>
        )}
        {!revisionQuery.isPending && !revisionQuery.isError && topics.length === 0 && (
          <p className="rounded-2xl bg-card p-6 text-sm text-muted-foreground">
            No weak topics yet. Take a few quizzes to build a revision plan.
          </p>
        )}
        {topics.map((item) => (
          <article key={item.topic} className="rounded-3xl bg-card p-6 shadow-soft">
            <div className="flex flex-wrap items-start gap-3">
              <div className="min-w-0 flex-1">
                <h2 className="font-bold">{item.topic}</h2>
                <p className="mt-1 text-xs text-muted-foreground">{item.total_attempts} attempts</p>
              </div>
              <span className="rounded-lg bg-warning px-2.5 py-1 text-xs font-bold text-warning-foreground">
                {Math.round(item.accuracy * 100)}% accuracy
              </span>
            </div>
            <ul className="mt-4 flex list-disc flex-col gap-3 pl-5 text-sm leading-relaxed marker:text-primary">
              {item.notes.map((note, index) => (
                <li key={`${note.source}-${note.page}-${index}`}>
                  {note.text}
                  <span className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                    <FileText className="size-3" />
                    {note.source}, page {note.page}
                  </span>
                </li>
              ))}
            </ul>
            <Button asChild variant="secondary" className="mt-5 rounded-xl font-semibold">
              <Link to="/quiz" search={{ topic: item.topic }}>
                <RotateCcw className="size-4" /> Re-test this topic
              </Link>
            </Button>
          </article>
        ))}
      </div>
    </AppShell>
  );
}
