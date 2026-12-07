import { Sparkles } from "lucide-react";

import type { Topic } from "../lib/api";

export function TopicList({
  topics,
  onPractice,
  onAsk,
}: {
  topics: Topic[];
  onPractice: (topic: string) => void;
  onAsk: (topic: string) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      {topics.map((topic) => (
        <article key={topic.id} className="rounded-2xl bg-card p-5 shadow-soft">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0 flex-1">
              <h2 className="font-bold">{topic.name}</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                {topic.description}
              </p>
              <p className="mt-2 text-xs text-muted-foreground">{topic.document_filename}</p>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              <button
                type="button"
                className="inline-flex h-9 items-center gap-2 rounded-lg bg-secondary px-3 text-sm font-medium"
                onClick={() => onPractice(topic.name)}
              >
                <Sparkles className="size-4" /> Practice
              </button>
              <button
                type="button"
                className="inline-flex h-9 items-center rounded-lg border border-border px-3 text-sm font-medium"
                onClick={() => onAsk(topic.name)}
              >
                Ask about this
              </button>
            </div>
          </div>
          <p className="mt-3 text-xs font-semibold text-muted-foreground">
            {topic.total_attempts
              ? `${Math.round(topic.mastery_score * 100)}% mastery`
              : "Not practiced yet"}
          </p>
        </article>
      ))}
    </div>
  );
}
