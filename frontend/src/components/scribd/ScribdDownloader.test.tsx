import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { api, type ScribdFile, type ScribdJob } from "../../api";
import ScribdDownloader from "./ScribdDownloader";

const job: ScribdJob = {
  id: "abc12345",
  url: "https://www.scribd.com/document/123456789/Some-Title",
  format: "pdf",
  status: "done",
  progress: 100,
  message: "done",
  files: ["Some-Title.pdf"],
  error: null,
  created: 1766000000,
};

const file: ScribdFile = {
  name: "Some-Title.pdf",
  size: 2048,
  modified: 1766000000,
};

function renderPage() {
  return render(
    <MemoryRouter>
      <ScribdDownloader />
    </MemoryRouter>,
  );
}

describe("ScribdDownloader page", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows queued jobs and downloaded files", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([job]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([file]);

    renderPage();
    await screen.findByText("Some-Title.pdf");

    expect(screen.getAllByText("done").length).toBeGreaterThan(0);
    expect(screen.getByText("2.0 KB")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Some-Title\.pdf/ }).length).toBeGreaterThan(0);
  });

  it("deletes a file from disk", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([file]);
    const remove = vi.spyOn(api, "deleteScribdFile").mockResolvedValue({ ok: true });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith("Some-Title.pdf"));
  });

  it("removes a finished job together with its files", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([job]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([]);
    const cancel = vi.spyOn(api, "cancelScribdJob").mockResolvedValue({ ok: true, deleted_files: ["Some-Title.pdf"] });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);

    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));

    await waitFor(() => expect(cancel).toHaveBeenCalledWith("abc12345"));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("from disk"));
  });

  it("rejects an empty link without calling the API", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([]);
    const create = vi.spyOn(api, "createScribdJob");

    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Download" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Paste a Scribd link first.");
    expect(create).not.toHaveBeenCalled();
  });

  it("queues a download with the selected format", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([]);
    const create = vi.spyOn(api, "createScribdJob").mockResolvedValue(job);

    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "DOCX" }));
    fireEvent.change(screen.getByLabelText("Scribd link"), {
      target: { value: "https://www.scribd.com/document/123456789/Some-Title" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Download" }));

    await waitFor(() => expect(create).toHaveBeenCalledWith(
      "https://www.scribd.com/document/123456789/Some-Title",
      "docx",
    ));
  });

  it("surfaces API errors", async () => {
    vi.spyOn(api, "listScribdJobs").mockResolvedValue([]);
    vi.spyOn(api, "listScribdFiles").mockResolvedValue([]);
    vi.spyOn(api, "createScribdJob").mockRejectedValue(new Error("Not a Scribd link"));

    renderPage();
    fireEvent.change(screen.getByLabelText("Scribd link"), {
      target: { value: "https://example.com/nope" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Download" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Not a Scribd link");
  });
});