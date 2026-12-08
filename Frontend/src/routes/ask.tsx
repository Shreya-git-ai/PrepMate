import { createFileRoute, useSearch } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronUp, Copy, FileText, Send, Sparkles } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AnswerMarkdown } from "@/components/answer-markdown";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import * as api from "@/lib/api";
import { z } from "zod";

export const Route = createFileRoute("/ask")({
  validateSearch: z.object({ topic: z.string().optional() }),
  head: () => ({ meta: [{ title: "Ask your notes — PrepMate" }] }),
  component: AskPage,
});

function AskPage() {
  const { topic } = useSearch({ from: "/ask" });
  const [draft, setDraft] = useState(() => (topic ? `Explain ${topic} from my notes.` : ""));
  const [expandedCitation, setExpandedCitation] = useState<string | null>(null);
  const [copiedMessage, setCopiedMessage] = useState<number | null>(null);
  const queryClient = useQueryClient();
  const bottomRef = useRef<HTMLDivElement>(null);
  const historyQuery = useQuery({ queryKey: ["qna-history"], queryFn: api.getChatHistory });
  const topicsQuery = useQuery({ queryKey: ["topics"], queryFn: () => api.getTopics() });
  const askMutation = useMutation({
    mutationFn: (question: string) => api.askQuestion(question),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["qna-history"] }),
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [historyQuery.data, askMutation.isPending, askMutation.isSuccess]);

  const send = (question: string) => {
    if (!question.trim() || askMutation.isPending) return;
    setDraft("");
    askMutation.mutate(question.trim());
  };

  const copyAnswer = async (id: number, content: string) => {
    await navigator.clipboard.writeText(content);
    setCopiedMessage(id);
    window.setTimeout(() => setCopiedMessage(null), 1500);
  };

  const messages = historyQuery.data ?? [];
  const topics = topicsQuery.data?.topics ?? [];

  return (
    <AppShell
      title="Ask your notes"
      subtitle="A study tutor grounded in your PDFs, with page citations."
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-5">
        <div className="flex min-h-72 flex-col gap-5" aria-live="polite">
          {historyQuery.isPending && (
            <div className="space-y-4" aria-label="Loading conversation">
              <div className="ml-11 h-16 animate-pulse rounded-2xl bg-muted" />
              <div className="mr-10 ml-auto h-10 w-2/3 animate-pulse rounded-2xl bg-muted" />
            </div>
          )}
          {messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="flex justify-end">
                <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary px-4 py-3 text-sm font-medium text-primary-foreground shadow-soft">
                  {message.content}
                </p>
              </div>
            ) : (
              <div key={message.id} className="flex gap-3">
                <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-xl bg-lilac text-lilac-foreground">
                  <Sparkles className="size-4" />
                </span>
                <div className="min-w-0 max-w-[92%] rounded-2xl rounded-tl-md border border-border/70 bg-card p-4 shadow-soft sm:p-5">
                  <AnswerMarkdown content={message.content} />
                  <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-border/70 pt-3">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void copyAnswer(message.id, message.content)}
                      className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground"
                    >
                      {copiedMessage === message.id ? (
                        <Check className="size-3.5" />
                      ) : (
                        <Copy className="size-3.5" />
                      )}
                      {copiedMessage === message.id ? "Copied" : "Copy"}
                    </Button>
                    {message.citations.map((citation, index) => {
                      const citationKey = `${message.id}-${index}`;
                      const expanded = expandedCitation === citationKey;
                      return (
                        <button
                          key={citationKey}
                          type="button"
                          aria-expanded={expanded}
                          onClick={() => setExpandedCitation(expanded ? null : citationKey)}
                          className="inline-flex items-center gap-1.5 rounded-full border border-border bg-background px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground"
                        >
                          <FileText className="size-3.5" />
                          {citation.source}, p. {citation.page}
                          {expanded ? (
                            <ChevronUp className="size-3" />
                          ) : (
                            <ChevronDown className="size-3" />
                          )}
                        </button>
                      );
                    })}
                  </div>
                  {message.citations.map((citation, index) => {
                    const citationKey = `${message.id}-${index}`;
                    return expandedCitation === citationKey ? (
                      <blockquote
                        key={citationKey}
                        className="mt-2 rounded-lg border-l-2 border-primary/50 bg-muted/50 px-3 py-2 text-xs leading-relaxed text-muted-foreground"
                      >
                        {citation.snippet}
                      </blockquote>
                    ) : null;
                  })}
                  {message.follow_ups.length > 0 && (
                    <div className="mt-4">
                      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        Keep exploring
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {message.follow_ups.map((question, index) => (
                          <button
                            key={`${message.id}-followup-${index}`}
                            type="button"
                            disabled={askMutation.isPending}
                            onClick={() => send(question)}
                            className="rounded-full bg-lilac/60 px-3 py-1.5 text-left text-xs font-medium text-lilac-foreground transition-colors hover:bg-lilac disabled:opacity-50"
                          >
                            {question}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ),
          )}
          {askMutation.isPending && (
            <>
              <div className="flex justify-end">
                <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-3 text-sm font-medium text-primary-foreground">
                  {askMutation.variables}
                </p>
              </div>
              <div className="flex gap-3" role="status" aria-label="PrepMate is thinking">
                <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-xl bg-lilac text-lilac-foreground">
                  <Sparkles className="size-4" />
                </span>
                <div className="w-56 space-y-2 rounded-2xl rounded-tl-md bg-card p-4 shadow-soft">
                  <div className="h-3 w-4/5 animate-pulse rounded bg-muted" />
                  <div className="h-3 w-full animate-pulse rounded bg-muted" />
                  <div className="h-3 w-2/3 animate-pulse rounded bg-muted" />
                </div>
              </div>
            </>
          )}
          {askMutation.isError && (
            <p className="ml-11 text-sm text-destructive">
              {askMutation.error instanceof api.ApiError
                ? askMutation.error.message
                : "Something went wrong."}
            </p>
          )}
          {!historyQuery.isPending && messages.length === 0 && !askMutation.isPending && (
            <div className="m-auto max-w-md py-12 text-center">
              <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-lilac text-lilac-foreground">
                <Sparkles className="size-5" />
              </span>
              <h2 className="mt-4 text-lg font-bold">What are you studying today?</h2>
              <p className="mt-2 text-sm text-muted-foreground">
                Ask a question about your processed PDFs and I’ll explain it with page references.
              </p>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {topics.length > 0 && (
          <div className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {topics.slice(0, 8).map((topic) => (
              <button
                key={topic.id}
                disabled={askMutation.isPending}
                onClick={() => send(`Explain ${topic.name} from my notes.`)}
                className="rounded-full border border-border bg-card px-3 py-1.5 text-xs font-semibold text-muted-foreground transition-colors hover:border-primary hover:text-foreground disabled:opacity-50"
              >
                Explain {topic.name} from my notes
              </button>
            ))}
          </div>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            send(draft);
          }}
          className="sticky bottom-4 flex gap-2 rounded-2xl border border-border/70 bg-card p-2 shadow-lift"
        >
          <Input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Ask about a concept, process, or comparison…"
            className="border-0 bg-transparent shadow-none focus-visible:ring-0"
            disabled={askMutation.isPending}
          />
          <Button
            type="submit"
            size="icon"
            className="rounded-xl"
            aria-label="Send question"
            disabled={askMutation.isPending || !draft.trim()}
          >
            <Send className="size-4" />
          </Button>
        </form>
      </div>
    </AppShell>
  );
}
