import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { AppShell } from "@/components/app-shell";
import { TopicList } from "@/components/topic-list";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";

export const Route = createFileRoute("/topics")({
  head: () => ({ meta: [{ title: "Key topics from your notes — PrepMate" }] }),
  component: TopicsPage,
});

function TopicsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const topicsQuery = useQuery({
    queryKey: ["topics"],
    queryFn: () => api.getTopics(),
    refetchInterval: (query) =>
      query.state.data?.needs_regeneration.some((item) => item.regenerating) ? 2000 : false,
  });
  const regenerateMutation = useMutation({
    mutationFn: api.regenerateTopics,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["topics"] }),
  });
  const topics = topicsQuery.data?.topics ?? [];
  const needsRegeneration = topicsQuery.data?.needs_regeneration ?? [];

  return (
    <AppShell
      title="Topics from your notes"
      subtitle={`${topicsQuery.data?.topic_count ?? 0} topics across ${topicsQuery.data?.document_count ?? 0} materials.`}
      action={
        <Button
          variant="outline"
          onClick={() => void topicsQuery.refetch()}
          disabled={topicsQuery.isFetching}
        >
          Refresh topics
        </Button>
      }
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        {needsRegeneration.map((document) => (
          <div
            key={document.document_id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-card p-4"
          >
            <div>
              <p className="font-semibold">We couldn’t organize this document into topics yet.</p>
              <p className="mt-1 text-sm text-muted-foreground">{document.document_filename}</p>
            </div>
            <Button
              variant="secondary"
              disabled={document.regenerating || regenerateMutation.isPending}
              onClick={() => regenerateMutation.mutate(document.document_id)}
            >
              {document.regenerating ? "Trying again…" : "Try again"}
            </Button>
          </div>
        ))}
        {regenerateMutation.isError && (
          <p role="status" className="text-sm text-muted-foreground">
            We couldn’t refresh topics just now. Please try again.
          </p>
        )}
        {topicsQuery.isPending && (
          <p className="text-sm text-muted-foreground">Loading your topics…</p>
        )}
        {topicsQuery.isError && (
          <p className="text-sm text-destructive">Couldn’t load topics. Please try again.</p>
        )}
        {!topicsQuery.isPending &&
          !topicsQuery.isError &&
          topics.length === 0 &&
          needsRegeneration.length === 0 && (
            <p className="rounded-2xl bg-card p-6 text-sm text-muted-foreground">
              Topics will appear after a PDF finishes processing.
            </p>
          )}
        <TopicList
          topics={topics}
          onPractice={(topic) => navigate({ to: "/quiz", search: { topic } })}
          onAsk={(topic) => navigate({ to: "/ask", search: { topic } })}
        />
      </div>
    </AppShell>
  );
}
