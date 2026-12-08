import { BookOpen, CircleHelp, Sparkles } from "lucide-react";
import type { CSSProperties } from "react";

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
    <div className="topic-card-list flex flex-col gap-3">
      {topics.map((topic) => (
        <article key={topic.id} className="topic-card rounded-2xl bg-card p-5 shadow-soft">
          <div className="topic-card-content">
            <div className="min-w-0 flex-1">
              <h2 className="font-bold">{topic.name}</h2>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                {topic.description}
              </p>
              <p className="topic-source mt-2 flex items-center gap-1.5 text-xs text-muted-foreground">
                <BookOpen className="size-3.5" /> {topic.document_filename}
              </p>
            </div>
            <div className="topic-card-actions flex shrink-0 flex-wrap gap-2">
              <button
                type="button"
                className="topic-practice-button inline-flex h-9 items-center gap-2 rounded-lg bg-secondary px-3 text-sm font-medium"
                onClick={() => onPractice(topic.name)}
              >
                <Sparkles className="size-4" /> Practice
              </button>
              <button
                type="button"
                className="topic-ask-button inline-flex h-9 items-center gap-2 rounded-lg border border-border px-3 text-sm font-medium"
                onClick={() => onAsk(topic.name)}
              >
                <CircleHelp className="size-4" /> Ask about this
              </button>
            </div>
          </div>
          <div className="topic-mastery-row">
            {topic.total_attempts ? (
              <>
                <span
                  className="topic-mastery-ring"
                  style={
                    { "--mastery": `${Math.round(topic.mastery_score * 100)}%` } as CSSProperties
                  }
                >
                  <span>{Math.round(topic.mastery_score * 100)}%</span>
                </span>
                <span className="text-sm">Mastery</span>
                <span className="topic-attempt-count">
                  {topic.total_attempts} {topic.total_attempts === 1 ? "attempt" : "attempts"}
                </span>
              </>
            ) : (
              <span className="topic-unpracticed">Not practiced yet</span>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
