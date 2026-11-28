import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { ConfirmDialog, Dialog } from "./Dialog";
import { ToastProvider, useToast } from "./Toast";

afterEach(cleanup);

/** A sheet with a button that raises a toast while the sheet is open. */
function Harness({ onClose }: { onClose?: () => void }) {
  const [open, setOpen] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const toast = useToast();
  return (
    <>
      <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) onClose?.(); }} title="Details" side>
        <button onClick={() => toast({ tone: "success", title: "Saved" })}>Save</button>
        <button onClick={() => setConfirm(true)}>Delete</button>
      </Dialog>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Delete it?" body="Sure?" confirmLabel="Delete" onConfirm={() => {}} />
    </>
  );
}

const renderHarness = (onClose?: () => void) =>
  render(<ToastProvider><Harness onClose={onClose} /></ToastProvider>);

describe("Escape with a notification on screen", () => {
  it("closes the open sheet first, even when a toast appeared after it", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    renderHarness(onClose);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    // The click on Save left focus in the sheet, not in the toast.
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" })).toHaveFocus();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Details" })).toBeNull();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes only the topmost layer: a confirm dialog above a sheet goes first", async () => {
    const user = userEvent.setup();
    renderHarness();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("Saved");
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("dialog", { name: "Delete it?" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Delete it?" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Details" })).toBeInTheDocument();
  });

  it("still closes the toast on Escape when nothing else is open", async () => {
    const user = userEvent.setup();
    renderHarness();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("Saved");
    await user.keyboard("{Escape}"); // closes the sheet
    expect(screen.queryByRole("dialog", { name: "Details" })).toBeNull();
    // The toast is not the top layer's concern: it stays until it times out or is dismissed.
    expect(screen.getByText("Saved")).toBeInTheDocument();
    await user.keyboard("{Escape}"); // now the toast is the top layer
    expect(screen.queryByText("Saved")).toBeNull();
  });

  it("does not run onOpenChange twice when the sheet is already the top layer", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    renderHarness(onClose);
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
