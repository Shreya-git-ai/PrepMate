import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, FileText, MessageCircleQuestion, RotateCcw, Sparkles } from "lucide-react";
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
      <div className="revision-dashboard mx-auto flex max-w-4xl flex-col gap-4">
        {revisionQuery.isPending && (
          <p className="text-sm text-muted-foreground">Preparing cited revision notes…</p>
        )}
        {revisionQuery.isError && (
          <p className="text-sm text-destructive">
            Couldn't load revision notes. Please try again.
          </p>
        )}
        {!revisionQuery.isPending && !revisionQuery.isError && topics.length === 0 && (
          <p className="revision-empty rounded-2xl bg-card p-6 text-sm text-muted-foreground">
            No weak topics yet. Take a few quizzes to build a revision plan.
          </p>
        )}
        {topics.map((item) => (
          <article
            key={item.topic}
            className="revision-topic-card rounded-3xl bg-card p-5 shadow-soft sm:p-6"
          >
            <div className="revision-topic-header flex flex-wrap items-start gap-3">
              <div className="min-w-0 flex-1">
                <h2 className="text-lg font-bold">{item.topic}</h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  {item.total_attempts} quiz attempts
                </p>
              </div>
              <span className="revision-score-pill">
                {Math.round(item.accuracy * 100)}% accuracy
              </span>
            </div>
            <div className="revision-accuracy-track">
              <span style={{ width: `${Math.round(item.accuracy * 100)}%` }} />
            </div>
            <ul className="revision-notes mt-4 flex list-disc flex-col gap-3 pl-5 text-sm leading-relaxed marker:text-primary">
              {item.notes.map((note, index) => (
                <li key={`${note.source}-${note.page}-${index}`}>
                  {note.text}
                  <span className="revision-citation mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                    <FileText className="size-3" />
                    {note.source}, page {note.page}
                  </span>
                </li>
              ))}
            </ul>
            <div className="revision-actions mt-5 flex flex-wrap gap-2">
              <Button asChild className="rounded-xl font-semibold">
                <Link to="/quiz" search={{ topic: item.topic }}>
                  <RotateCcw className="size-4" /> Retake focused quiz
                </Link>
              </Button>
              <Button asChild variant="outline" className="rounded-xl font-semibold">
                <Link to="/ask" search={{ topic: item.topic }}>
                  <MessageCircleQuestion className="size-4" /> Ask about this topic
                </Link>
              </Button>
            </div>
          </article>
        ))}
        {topics.length > 0 && (
          <section className="revision-practice-panel">
            <div>
              <Sparkles className="size-5" />
              <div>
                <h2>Keep the momentum</h2>
                <p>Ask a grounded question or choose another topic to practice.</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button asChild variant="outline" className="rounded-xl">
                <Link to="/topics">
                  <BookOpen className="size-4" /> Browse topics
                </Link>
              </Button>
              <Button asChild className="rounded-xl">
                <Link to="/quiz">
                  <Sparkles className="size-4" /> Choose a quiz
                </Link>
              </Button>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
