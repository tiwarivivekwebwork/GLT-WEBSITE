import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import WelcomeFlow, { WELCOME_KEY } from "../components/WelcomeFlow";

vi.mock("../ui", () => ({ usePricing: () => null, perPage: () => 0 }));
beforeEach(() => localStorage.clear());

test("shows the free-words gift, then click-by-click role details", async () => {
  const go = vi.fn(); const close = vi.fn(); const u = userEvent.setup();
  render(<WelcomeFlow go={go} onClose={close} />);
  expect(screen.getByText(/words are on us/i)).toBeTruthy();
  await u.click(screen.getByText(/show me more/i));
  await u.click(screen.getByText("Court Certified Translator"));
  await u.click(screen.getByText(/Join as Court Certified Translator/i));
  expect(go).toHaveBeenCalledWith("/signup/court_certified");
  expect(localStorage.getItem(WELCOME_KEY)).toBe("1");
});

test("claiming goes to customer sign-up", async () => {
  const go = vi.fn(); const u = userEvent.setup();
  render(<WelcomeFlow go={go} onClose={() => undefined} />);
  await u.click(screen.getByText(/Claim my 200 free words/i));
  expect(go).toHaveBeenCalledWith("/signup/customer");
});
