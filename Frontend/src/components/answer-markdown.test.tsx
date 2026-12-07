/** @vitest-environment jsdom */
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AnswerMarkdown } from "./answer-markdown";

afterEach(cleanup);

describe("AnswerMarkdown", () => {
  it("renders Markdown as elements and skips raw HTML", () => {
    const { container } = render(
      <AnswerMarkdown
        content={
          "## Explanation\n\n**Bold idea** and `inline code`.\n\n- First point\n- Second point\n\n<script>bad()</script>"
        }
      />,
    );
    expect(container.querySelector("h2")?.textContent).toBe("Explanation");
    expect(container.querySelector("strong")?.textContent).toBe("Bold idea");
    expect(container.querySelector("code")?.textContent).toBe("inline code");
    expect(container.querySelectorAll("li")).toHaveLength(2);
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).not.toContain("**");
  });
});
