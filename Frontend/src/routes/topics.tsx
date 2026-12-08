import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Clock3, FileText, LoaderCircle } from "lucide-react";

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
      <div className="topics-dashboard mx-auto flex max-w-4xl flex-col gap-4">
        {needsRegeneration.length > 0 && (
          <section className="topics-pending-panel rounded-2xl bg-card p-4 shadow-soft">
            <div className="mb-2 flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold">Pending topic extraction</h2>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  A few files still need topic organization.
                </p>
              </div>
              <span className="topics-pending-count">{needsRegeneration.length}</span>
            </div>
            <div className="topics-pending-list">
              {needsRegeneration.map((document) => (
                <div key={document.document_id} className="topics-pending-row">
                  <div className="topics-pending-file">
                    <span className="topics-file-icon">
                      <FileText className="size-4" />
                    </span>
                    <span className="truncate">{document.document_filename}</span>
                  </div>
                  <div className="topics-pending-status">
                    {document.regenerating ? (
                      <LoaderCircle className="size-4 animate-spin" />
                    ) : (
                      <AlertCircle className="size-4" />
                    )}
                    <span>
                      {document.regenerating
                        ? "Extraction in progress"
                        : "Topic extraction needs attention"}
                    </span>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    className="rounded-full"
                    disabled={document.regenerating || regenerateMutation.isPending}
                    onClick={() => regenerateMutation.mutate(document.document_id)}
                  >
                    {document.regenerating ? (
                      <>
                        <Clock3 className="mr-1 size-3.5" />
                        Working…
                      </>
                    ) : (
                      "Try again"
                    )}
                  </Button>
                </div>
              ))}
            </div>
          </section>
        )}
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
            <p className="topics-empty-state rounded-2xl bg-card p-6 text-sm text-muted-foreground">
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
