import { FormEvent, useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, type ScribdFile, type ScribdJob } from "../../api";

const s = {
  card: { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 14, padding: "1.25rem", marginBottom: "1rem" } as const,
  input: { background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 10, padding: "0.55rem 0.75rem", color: "var(--text)", fontSize: "0.85rem", width: "100%" } as const,
  btnPrimary: { background: "var(--primary)", color: "#fff", border: "none", borderRadius: 10, padding: "0.55rem 1.25rem", fontSize: "0.85rem", fontWeight: 600, cursor: "pointer" } as const,
  btnSmall: { background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 8, padding: "0.3rem 0.6rem", fontSize: "0.75rem", fontWeight: 500, cursor: "pointer", color: "var(--text)" } as const,
  sectionTitle: { fontSize: "1rem", fontWeight: 700, marginBottom: "0.75rem" } as const,
};

const FORMATS: { id: ScribdJob["format"]; label: string }[] = [
  { id: "pdf", label: "PDF" },
  { id: "txt", label: "TXT" },
  { id: "docx", label: "DOCX" },
  { id: "all", label: "All" },
];

const STATUS_COLORS: Record<ScribdJob["status"], string> = {
  waiting: "var(--text-muted)",
  working: "#f59e0b",
  done: "#22c55e",
  error: "#ef4444",
};

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function formatCreated(created: number): string {
  return new Date(created * 1000).toLocaleString();
}

function StatusChip({ status }: { status: ScribdJob["status"] }) {
  return (
    <span style={{
      fontSize: "0.68rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: 0.4,
      padding: "0.15rem 0.5rem", borderRadius: 999, color: STATUS_COLORS[status],
      background: "var(--bg)", border: `1px solid ${STATUS_COLORS[status]}33`, whiteSpace: "nowrap",
    }}>
      {status}
    </span>
  );
}

export default function ScribdDownloader() {
  const navigate = useNavigate();
  const [url, setUrl] = useState("");
  const [format, setFormat] = useState<ScribdJob["format"]>("pdf");
  const [jobs, setJobs] = useState<ScribdJob[]>([]);
  const [files, setFiles] = useState<ScribdFile[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [jobList, fileList] = await Promise.all([api.listScribdJobs(), api.listScribdFiles()]);
      setJobs(jobList);
      setFiles(fileList);
    } catch {
      // transient poll failure; keep last known state
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [refresh]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = url.trim();
    if (!trimmed) {
      setError("Paste a Scribd link first.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api.createScribdJob(trimmed, format);
      setUrl("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not queue the download.");
    } finally {
      setSubmitting(false);
    }
  };

  const cancel = async (job: ScribdJob) => {
    try {
      await api.cancelScribdJob(job.id);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel the job.");
    }
  };

  const removeJob = async (job: ScribdJob) => {
    const withFiles = job.files.length > 0;
    const question = withFiles
      ? `Remove this job and delete ${job.files.join(", ")} from disk?`
      : "Remove this job from the queue?";
    if (!window.confirm(question)) return;
    try {
      await api.cancelScribdJob(job.id);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove the job.");
    }
  };

  const deleteFile = async (name: string) => {
    if (!window.confirm(`Delete ${name} from disk?`)) return;
    try {
      await api.deleteScribdFile(name);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the file.");
    }
  };

  return (
    <div className="responsive-container">
      <button onClick={() => navigate("/")} style={{ background: "none", border: "none", color: "var(--primary)", cursor: "pointer", fontSize: "0.9rem", padding: 0, marginBottom: "1.5rem" }}>&larr; Dashboard</button>

      <h1 style={{ fontSize: "clamp(1.5rem, 5vw, 2rem)", fontWeight: 700, marginBottom: "0.5rem" }}>
        Scribd Downloader
      </h1>
      <p style={{ color: "var(--text-muted)", marginBottom: "1.5rem", fontSize: "1.05rem" }}>
        Download Scribd documents as PDF, TXT or DOCX
      </p>

      <div style={s.card}>
        <form onSubmit={submit}>
          <label style={{ fontSize: "0.82rem", color: "var(--text-muted)", display: "flex", flexDirection: "column" }}>
            Scribd link
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://www.scribd.com/document/..."
              style={{ ...s.input, marginTop: "0.25rem" }}
            />
          </label>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center", marginTop: "0.75rem" }}>
            <div style={{ display: "flex", gap: "0.35rem" }}>
              {FORMATS.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFormat(f.id)}
                  aria-pressed={format === f.id}
                  style={{
                    ...s.btnSmall,
                    borderColor: format === f.id ? "var(--primary)" : "var(--border)",
                    color: format === f.id ? "var(--primary)" : "var(--text)",
                    fontWeight: format === f.id ? 700 : 500,
                  }}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <button type="submit" disabled={submitting} style={{ ...s.btnPrimary, marginLeft: "auto", opacity: submitting ? 0.6 : 1 }}>
              {submitting ? "Queueing..." : "Download"}
            </button>
          </div>
        </form>
        {error && (
          <div role="alert" style={{ marginTop: "0.75rem", padding: "0.6rem 0.8rem", background: "rgba(239,68,68,0.1)", borderRadius: 8, fontSize: "0.85rem", color: "#ef4444" }}>
            {error}
          </div>
        )}
      </div>

      <div style={s.card}>
        <h2 style={s.sectionTitle}>Queue</h2>
        {jobs.length === 0 && (
          <p style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>No downloads yet. Paste a link above to start.</p>
        )}
        {jobs.map((job) => (
          <div key={job.id} style={{ background: "var(--bg)", borderRadius: 10, padding: "0.75rem", marginBottom: "0.5rem" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <StatusChip status={job.status} />
              <a
                href={job.url}
                target="_blank"
                rel="noreferrer"
                style={{ flex: 1, fontSize: "0.82rem", color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
              >
                {job.url}
              </a>
              <span style={{ fontSize: "0.7rem", color: "var(--text-muted)", whiteSpace: "nowrap" }}>{formatCreated(job.created)}</span>
              {job.status === "waiting" && (
                <button onClick={() => cancel(job)} style={s.btnSmall}>Cancel</button>
              )}
              {(job.status === "done" || job.status === "error") && (
                <button onClick={() => removeJob(job)} style={{ ...s.btnSmall, color: "#ef4444" }}>Remove</button>
              )}
            </div>
            {(job.status === "working" || job.status === "done") && (
              <div style={{ marginTop: "0.5rem", height: 6, background: "var(--surface)", borderRadius: 999, overflow: "hidden" }}>
                <div style={{ width: `${job.progress}%`, height: "100%", background: STATUS_COLORS[job.status], borderRadius: 999, transition: "width 0.3s" }} />
              </div>
            )}
            <div style={{ marginTop: "0.35rem", fontSize: "0.75rem", color: job.status === "error" ? "#ef4444" : "var(--text-muted)", wordBreak: "break-word" }}>
              {job.status === "error" ? job.error : job.message}
            </div>
            {job.files.length > 0 && (
              <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap", marginTop: "0.35rem" }}>
                {job.files.map((name) => (
                  <a key={name} href={api.scribdFileUrl(name)} style={{ ...s.btnSmall, textDecoration: "none", color: "var(--primary)" }}>
                    ↓ {name}
                  </a>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      <div style={s.card}>
        <h2 style={s.sectionTitle}>Downloads</h2>
        {files.length === 0 && (
          <p style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>Finished files will show up here.</p>
        )}
        {files.map((file) => (
          <div key={file.name} style={{ display: "flex", alignItems: "center", gap: "0.6rem", padding: "0.55rem 0.75rem", background: "var(--bg)", borderRadius: 10, marginBottom: "0.35rem" }}>
            <span style={{ fontSize: "0.9rem", flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
            <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", whiteSpace: "nowrap" }}>{formatBytes(file.size)}</span>
            <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", whiteSpace: "nowrap" }}>{formatCreated(file.modified)}</span>
            <a href={api.scribdFileUrl(file.name)} style={{ ...s.btnSmall, textDecoration: "none", color: "var(--primary)" }}>Download</a>
            <button onClick={() => deleteFile(file.name)} style={{ ...s.btnSmall, color: "#ef4444" }}>Delete</button>
          </div>
        ))}
      </div>
    </div>
  );
}