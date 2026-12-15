import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Topic } from "@/lib/api";
import { TopicList } from "./topic-list";

afterEach(cleanup);

describe("TopicList", () => {
  it("shows reader-facing topic details without chunk or fallback internals", () => {
    const topic: Topic = {
      id: 1,
      name: "Loops",
      description: "Repeat a block of code while a condition holds or across a sequence.",
      document_id: 3,
      document_filename: "Python_in_One_Shot.pdf",
      mastery_score: 0,
      mastery_state: "not_started",
      raw_accuracy: 0,
      total_attempts: 0,
      parent_topic_id: null,
      learning_objectives: [],
      difficulty: null,
      confidence_score: 0,
      source_document_ids: [3],
      supporting_chunk_ids: [],
      supporting_pages: [],
      subtopics: [],
    };
    const { container } = render(
      <TopicList topics={[topic]} onPractice={vi.fn()} onAsk={vi.fn()} />,
    );
    expect(container.textContent).toContain("Loops");
    expect(container.textContent).toContain(topic.description);
    expect(container.textContent).not.toContain("chunks");
    expect(container.textContent).not.toContain(
      "Some topics were labeled from document headings because AI topic tagging was unavailable",
    );
    expect(container.textContent).not.toContain("fallback");
  });
});
