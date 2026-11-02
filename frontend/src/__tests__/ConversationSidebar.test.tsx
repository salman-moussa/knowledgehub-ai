import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConversationSidebar } from "../components/chat/ConversationSidebar";
import type { Conversation } from "../types/api";

const NOW = Date.parse("2026-10-20T12:00:00Z");
const KB = "efc6d895-0699-5e27-9e7a-29cf18c77cb0";

const older: Conversation = {
  id: "c-older",
  kb_id: KB,
  title: "How many days of annual leave do I get?",
  updated_at: "2026-10-18T09:00:00Z",
};
const newer: Conversation = {
  id: "c-newer",
  kb_id: KB,
  title: "What is the warranty on the TL-55 torque wrench?",
  updated_at: "2026-10-20T11:55:00Z",
};

describe("ConversationSidebar", () => {
  it("shows an empty state and a New conversation button", () => {
    const onNew = vi.fn();
    render(<ConversationSidebar conversations={[]} activeId={null} onSelect={vi.fn()} onNew={onNew} now={NOW} />);

    expect(screen.getByText("No conversations yet")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New conversation" }));
    expect(onNew).toHaveBeenCalledTimes(1);
  });

  it("lists titles newest first and marks only the active one with aria-current", () => {
    render(
      <ConversationSidebar
        conversations={[older, newer]}
        activeId="c-older"
        onSelect={vi.fn()}
        onNew={vi.fn()}
        now={NOW}
      />,
    );

    const items = screen.getAllByRole("listitem").map((li) => li.querySelector("button")!);
    expect(items.map((b) => b.textContent)).toEqual([
      "What is the warranty on the TL-55 torque wrench?5 minutes ago",
      "How many days of annual leave do I get?2 days ago",
    ]);
    expect(items[0].getAttribute("aria-current")).toBeNull();
    expect(items[1].getAttribute("aria-current")).toBe("true");
  });

  it("calls onSelect with the id of the clicked conversation", () => {
    const onSelect = vi.fn();
    render(
      <ConversationSidebar conversations={[older, newer]} activeId={null} onSelect={onSelect} onNew={vi.fn()} now={NOW} />,
    );

    fireEvent.click(screen.getByRole("button", { name: /annual leave/ }));

    expect(onSelect).toHaveBeenCalledWith("c-older");
  });
});
