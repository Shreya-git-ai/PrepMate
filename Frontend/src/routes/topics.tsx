import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, FileText, Sparkles } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Progress } from "@/components/ui/progress";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import * as api from "@/lib/api";

export const Route = createFileRoute("/topics")({
  head: () => ({ meta: [{ title: "Key topics from your notes — PrepMate" }] }),
  component: TopicsPage,
});

function TopicsPage() {
  const topicsQuery = useQuery({ queryKey: ["topics"], queryFn: () => api.getTopics() });
  const topics = topicsQuery.data?.topics ?? [];
  const [open, setOpen] = useState<number | null>(null);

  return (
    <AppShell
      title="Topic summaries"
      subtitle={`${topicsQuery.data?.topic_count ?? 0} topics across ${topicsQuery.data?.document_count ?? 0} materials.`}
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-3">
        {topics.some((topic) => topic.topics_source === "fallback") && (
          <p
            role="status"
            className="rounded-xl border border-border bg-muted px-4 py-3 text-sm text-muted-foreground"
          >
            Some topics were labeled from document headings because AI topic tagging was
            unavailable.
          </p>
        )}
        {topicsQuery.isPending && (
          <p className="text-sm text-muted-foreground">Loading your topics…</p>
        )}
        {topicsQuery.isError && (
          <p className="text-sm text-destructive">Couldn't load topics. Please try again.</p>
        )}
        {!topicsQuery.isPending && !topicsQuery.isError && topics.length === 0 && (
          <p className="rounded-2xl bg-card p-6 text-sm text-muted-foreground">
            Topics will appear after a PDF finishes processing.
          </p>
        )}
        {topics.map((topic) => {
          const isOpen = open === topic.id;
          const mastery = Math.round(topic.mastery_score * 100);
          return (
            <article key={topic.id} className="overflow-hidden rounded-2xl bg-card shadow-soft">
              <div className="flex items-center gap-3 p-5">
                <button
                  onClick={() => setOpen(isOpen ? null : topic.id)}
                  className="flex min-w-0 flex-1 items-center gap-4 text-left"
                  aria-expanded={isOpen}
                >
                  <div className="min-w-0 flex-1">
                    <h2 className="truncate font-bold">{topic.name}</h2>
                    <p className="mt-1 flex items-center gap-1.5 truncate text-xs text-muted-foreground">
                      <FileText className="size-3 shrink-0" />
                      {topic.document_filename} · {topic.chunk_count} chunks
                    </p>
                  </div>
                  <div className="hidden w-32 shrink-0 sm:block">
                    <Progress value={mastery} className="h-2" />
                    <p className="mt-1 text-right text-[11px] font-semibold text-muted-foreground">
                      {topic.total_attempts ? `${mastery}% mastery` : "Not attempted"}
                    </p>
                  </div>
                  <ChevronDown
                    className={cn(
                      "size-5 shrink-0 text-muted-foreground transition-transform",
                      isOpen && "rotate-180",
                    )}
                  />
                </button>
                <Button asChild size="sm" variant="secondary" className="shrink-0 rounded-lg">
                  <Link to="/quiz" search={{ topic: topic.name }}>
                    <Sparkles className="size-4" /> Quiz
                  </Link>
                </Button>
              </div>
              {isOpen && (
                <div className="border-t border-border px-5 py-4 text-sm text-muted-foreground">
                  Indexed from {topic.chunk_count} study chunks. Raw accuracy:{" "}
                  {Math.round(topic.raw_accuracy * 100)}% ({topic.total_attempts} attempts).
                </div>
              )}
            </article>
          );
        })}
      </div>
    </AppShell>
  );
}
