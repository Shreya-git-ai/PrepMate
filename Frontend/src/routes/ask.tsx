import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Send, Sparkles } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import * as api from "@/lib/api";

export const Route = createFileRoute("/ask")({
  head: () => ({ meta: [{ title: "Ask your notes — PrepMate" }] }),
  component: AskPage,
});

function AskPage() {
  const [draft, setDraft] = useState("");
  const queryClient = useQueryClient();
  const historyQuery = useQuery({ queryKey: ["qna-history"], queryFn: api.getChatHistory });
  const topicsQuery = useQuery({ queryKey: ["topics"], queryFn: () => api.getTopics() });
  const askMutation = useMutation({
    mutationFn: (question: string) => api.askQuestion(question),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["qna-history"] }),
  });

  const send = (question: string) => {
    if (!question.trim() || askMutation.isPending) return;
    setDraft("");
    askMutation.mutate(question.trim());
  };

  return (
    <AppShell
      title="Ask your notes"
      subtitle="Answers use your uploads and include page-level citations."
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        <div className="flex min-h-72 flex-col gap-4">
          {historyQuery.isPending && (
            <p className="text-center text-sm text-muted-foreground">Loading conversation…</p>
          )}
          {(historyQuery.data ?? []).map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="flex justify-end">
                <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-3 text-sm font-medium text-primary-foreground">
                  {message.content}
                </p>
              </div>
            ) : (
              <div key={message.id} className="flex gap-3">
                <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-xl bg-lilac text-lilac-foreground">
                  <Sparkles className="size-4" />
                </span>
                <div className="max-w-[85%] rounded-2xl rounded-tl-md bg-card p-4 shadow-soft">
                  <p className="whitespace-pre-wrap text-sm leading-relaxed">{message.content}</p>
                  {message.citations.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {message.citations.map((citation, index) => (
                        <span
                          key={`${message.id}-${index}`}
                          title={citation.snippet}
                          className="inline-flex max-w-full items-center gap-1 rounded-full border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground"
                        >
                          <FileText className="size-3 shrink-0" />
                          {citation.source}, p. {citation.page}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ),
          )}
          {askMutation.isPending && (
            <p className="text-sm text-muted-foreground">PrepMate is thinking…</p>
          )}
          {askMutation.isError && (
            <p className="text-sm text-destructive">
              {askMutation.error instanceof api.ApiError
                ? askMutation.error.message
                : "Something went wrong."}
            </p>
          )}
          {!historyQuery.isPending && (historyQuery.data?.length ?? 0) === 0 && (
            <p className="text-center text-sm text-muted-foreground">
              Ask a question about your processed PDFs to get started.
            </p>
          )}
        </div>

        {(topicsQuery.data?.topics ?? []).length > 0 && (
          <div className="flex flex-wrap gap-2">
            {topicsQuery.data?.topics.slice(0, 8).map((topic) => (
              <button
                key={topic.id}
                onClick={() => send(`Explain ${topic.name} from my notes.`)}
                className="rounded-full border border-border bg-card px-3 py-1.5 text-xs font-semibold text-muted-foreground hover:border-primary hover:text-foreground"
              >
                Explain {topic.name}
              </button>
            ))}
          </div>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            send(draft);
          }}
          className="sticky bottom-4 flex gap-2 rounded-2xl bg-card p-2 shadow-lift"
        >
          <Input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Ask anything from your notes…"
            className="border-0 bg-transparent shadow-none focus-visible:ring-0"
          />
          <Button
            type="submit"
            size="icon"
            className="rounded-xl"
            aria-label="Send question"
            disabled={askMutation.isPending}
          >
            <Send className="size-4" />
          </Button>
        </form>
      </div>
    </AppShell>
  );
}
