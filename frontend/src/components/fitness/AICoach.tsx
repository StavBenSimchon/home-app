import { useEffect, useState } from "react";
import { api, type CoachMessage, type Goal } from "../../api";
import { SPINNER, s } from "./shared";

interface Props {
  goal: Goal | null;
  onPlanUpdated: () => void;
}

export default function AICoach({ goal, onPlanUpdated }: Props) {
  const [settingsOpen, setSettingsOpen] = useState(false);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: "0.5rem" }}>
        <button onClick={() => setSettingsOpen(open => !open)} style={s.btnSmall}
          aria-expanded={settingsOpen}>
          ⚙️ Settings
        </button>
      </div>
      {settingsOpen && <AISettingsPanel />}
      {goal
        ? <CoachChat goal={goal} onPlanUpdated={onPlanUpdated} />
        : <Onboarding onComplete={onPlanUpdated} />}
    </div>
  );
}

function AISettingsPanel() {
  const [model, setModel] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    api.getAISettings()
      .then(settings => { if (active) setModel(settings.model); })
      .catch(e => { if (active) setStatus({ ok: false, text: e instanceof Error ? e.message : String(e) }); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function save() {
    if (!model.trim() || saving) return;
    setSaving(true);
    setStatus(null);
    try {
      const saved = await api.updateAISettings(model.trim());
      setModel(saved.model);
      setStatus({ ok: true, text: "Model saved. New AI requests will use it." });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div style={{ ...s.card, marginBottom: "0.6rem" }}>
      <label style={s.label} htmlFor="openrouter-model">OpenRouter model</label>
      <input id="openrouter-model" value={model} disabled={loading || saving}
        onChange={e => setModel(e.target.value)}
        placeholder="mistralai/mistral-5-flash"
        style={{ ...s.input, fontFamily: "monospace" }} />
      <p style={{ fontSize: "0.75rem", color: "var(--text-muted)", lineHeight: 1.5, marginBottom: "0.6rem" }}>
        Enter a full model ID, for example <code>mistralai/mistral-5-flash</code> or <code>qwen/qwen4-max</code>.
        The AI_MODEL environment variable is the default; this saved value overrides it.
      </p>
      <button onClick={save} disabled={loading || saving || !model.trim()} style={s.btnPrimary}>
        {saving ? "Saving…" : "Save model"}
      </button>
      {status && <p role="status" style={{ color: status.ok ? "#22c55e" : "#ef4444", fontSize: "0.8rem", marginBottom: 0 }}>{status.text}</p>}
    </div>
  );
}

function Onboarding({ onComplete }: { onComplete: () => void }) {
  const [input, setInput] = useState("");
  const [questions, setQuestions] = useState<string[]>([]);
  const [answers, setAnswers] = useState<{ q: string; a: string }[]>([]);
  const [idx, setIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [phase, setPhase] = useState<"describe" | "questions" | "generating" | "done">("describe");
  const [error, setError] = useState("");
  async function handleStart() {
    if (!input.trim()) return;
    setError("");
    setPhase("questions");
    try {
      const res = await api.generateQuestions(input);
      setQuestions(res.questions);
      setIdx(0);
      setAnswers([]);
      setAnswer("");
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  async function handleAnswer() {
    if (!answer.trim()) return;
    const updated = [...answers, { q: questions[idx], a: answer }];
    setAnswers(updated);
    setAnswer("");
    if (idx + 1 < questions.length) setIdx(idx + 1);
    else { generate(updated); }
  }

  async function generate(qa: { q: string; a: string }[]) {
    setPhase("generating");
    try {
      await api.generatePlan(input, qa.map(x => ({ question: x.q, answer: x.a })));
      setPhase("done");
      onComplete();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPhase("questions");
    }
  }

  return (
    <div>
      <div style={{ ...s.card, marginBottom: "1rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.35rem", marginBottom: "0.5rem" }}>
          <span style={{ fontSize: "1.1rem" }}>🧠</span>
          <span style={{ fontWeight: 600 }}>AI Coach</span>
        </div>
        <p style={{ fontSize: "0.82rem", color: "var(--text-muted)", lineHeight: 1.5 }}>
          Describe your goal — I'll build a personalized plan, put it on your calendar, and keep improving it as you progress.
        </p>
        <textarea value={input} onChange={e => setInput(e.target.value)} rows={2}
          placeholder="e.g. Lose body fat from 25% to 15% while building muscle, training 4x/week"
          style={{ ...s.input, resize: "vertical", marginTop: "0.5rem", lineHeight: 1.5 }} />
        {phase === "describe" || phase === "questions" ? (
          <button onClick={handleStart} disabled={!input.trim()}
            style={{ ...s.btnPrimary, marginTop: "0.6rem", opacity: !input.trim() ? 0.6 : 1 }}>
            {phase === "describe" ? "Let's go →" : "Restart questions"}
          </button>
        ) : null}
        {error && <p style={{ color: "#ef4444", fontSize: "0.8rem", marginTop: "0.4rem" }}>{error}</p>}
      </div>

      {phase === "questions" && questions.length > 0 && (
        <div style={{ ...s.card }}>
          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "0.5rem" }}>
            <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>Question {idx + 1} of {questions.length}</span>
          </div>
          <div style={{ background: "var(--bg)", borderRadius: 8, padding: "0.7rem", marginBottom: "0.6rem", fontSize: "0.9rem", lineHeight: 1.5 }}>{questions[idx]}</div>
          {answers.map((qa, i) => (
            <p key={i} style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginBottom: "0.2rem" }}>
              <span style={{ color: "var(--primary)" }}>You:</span> {qa.a}
            </p>
          ))}
          <div style={{ display: "flex", gap: "0.4rem", marginTop: "0.5rem" }}>
            <input value={answer} onChange={e => setAnswer(e.target.value)} placeholder="Your answer…"
              style={{ ...s.input, marginTop: 0 }}
              onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); handleAnswer(); } }} />
            <button onClick={handleAnswer} disabled={!answer.trim()} style={{ ...s.btnPrimary, opacity: !answer.trim() ? 0.6 : 1 }}>Next</button>
          </div>
        </div>
      )}

      {phase === "generating" && (
        <div style={{ ...s.card, display: "flex", alignItems: "center", justifyContent: "center", gap: 8, padding: "2.5rem" }}>
          {SPINNER} <span style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>Building your plan…</span>
        </div>
      )}

      {phase === "done" && (
        <div style={{ ...s.card, textAlign: "center", color: "#22c55e", fontWeight: 600 }}>
          Plan created — check your Calendar! ✓
        </div>
      )}
    </div>
  );
}

function CoachChat({ goal, onPlanUpdated }: { goal: Goal; onPlanUpdated: () => void }) {
  const [messages, setMessages] = useState<CoachMessage[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    api.coachHistory(goal.id)
      .then((h: { role: string; text: string }[]) => setMessages(h as unknown as CoachMessage[]))
      .catch(() => {});
  }, [goal.id]);

  async function handleSend(text: string) {
    if (!text.trim() || pending || finalizing || clearing) return;
    setInput("");
    setStatus(null);
    const history = messages.slice(-12).map(m => ({ role: m.role, text: m.text }));
    setMessages(prev => [...prev, { role: "user", text }]);
    setPending(true);
    try {
      const res = await api.coachChat(goal.id, text, history as { role: string; text: string }[]);
      setMessages(prev => [...prev, { role: "assistant", text: res.message || "(no reply)" }]);
    } catch (e) {
      setMessages(prev => [...prev, { role: "assistant", text: e instanceof Error ? e.message : String(e) }]);
    }
    setPending(false);
  }

  async function handleNewConversation() {
    if (clearing || pending || finalizing) return;
    if (!window.confirm("Discard this AI Coach conversation? Your goal, calendar, and workout history will not change.")) return;
    setClearing(true);
    setStatus(null);
    try {
      await api.coachClearHistory(goal.id);
      setMessages([]);
      setInput("");
      setStatus({ ok: true, text: "Conversation cleared. Your next message starts fresh." });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setClearing(false);
    }
  }

  async function handleFinalize(restart = false) {
    if (finalizing || pending || clearing) return;
    if (restart && !window.confirm(
      "Start fresh from Week 1? This replaces the entire calendar, including past entries. " +
      "Logged workout history will be preserved."
    )) return;

    const history = messages.slice(-12).map(m => ({ role: m.role, text: m.text }));
    const message = restart
      ? "Start a completely fresh plan from Week 1 today with the same goal. Replace the entire calendar, including past entries, and apply everything we discussed. Preserve logged workout history."
      : "Apply everything we discussed. Preserve past calendar entries and only update current and future entries.";
    setFinalizing(true);
    setStatus(null);
    try {
      const result = await api.coachFinalize(goal.id, message, history, {
        replaceMode: restart ? "full" : "future_only",
        restart,
      });
      const weeks = result.summary?.weeks;
      setStatus({
        ok: true,
        text: restart
          ? `Fresh plan started at Week 1${weeks ? ` (${weeks} weeks scheduled)` : ""}. Workout history was preserved.`
          : `Calendar updated${weeks ? ` (${weeks} weeks scheduled)` : ""}. Past entries were preserved.`,
      });
      setMessages([]);
      // The plan is already saved; a history-cleanup failure must not report
      // that finalize itself failed.
      api.coachClearHistory(goal.id).catch(() => {});
      onPlanUpdated();
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setStatus({ ok: false, text: msg });
    }
    setFinalizing(false);
  }

  useEffect(() => {
    api.generateInsights(goal.id).catch(() => {});
  }, [goal.id]);

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "calc(100vh - 190px)" }}>
      <div style={{ ...s.card, flex: 1, display: "flex", flexDirection: "column", minHeight: 0, marginBottom: "0.6rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.35rem", marginBottom: "0.5rem" }}>
          <span style={{ fontSize: "1.1rem" }}>🧠</span>
          <span style={{ fontSize: "0.88rem", fontWeight: 600 }}>AI Coach</span>
          <button onClick={handleNewConversation} disabled={clearing || pending || finalizing}
            style={{ ...s.btnSmall, marginLeft: "auto" }}>
            {clearing ? "Clearing…" : "New conversation"}
          </button>
        </div>

        <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: "0.4rem", marginBottom: "0.6rem" }}>
          {messages.length === 0 && (
            <div style={{ background: "var(--bg)", borderRadius: 8, padding: "0.75rem", fontSize: "0.85rem", color: "var(--text-muted)", lineHeight: 1.6 }}>
              I'm your coach — I can see your workouts, measurements and schedule. Tell me what to change, then press
              <strong style={{ color: "var(--text)" }}> Finalize plan </strong> to update current and future entries,
              or choose <strong style={{ color: "var(--text)" }}> Start fresh</strong> to replace the whole calendar from Week 1.
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.3rem", marginTop: "0.5rem" }}>
                {["Make workouts shorter", "Replace bench press", "I can only train 3x/week", "Add another walk", "No cable machine anymore"].map(t => (
                  <button key={t} onClick={() => handleSend(t)} style={{ ...s.btnSmall, fontSize: "0.72rem" }}>{t}</button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, i) => (
            <div key={i} style={{
              alignSelf: m.role === "user" ? "flex-end" : "flex-start",
              background: m.role === "user" ? "var(--primary)" : "var(--bg)",
              color: m.role === "user" ? "#fff" : "var(--text)",
              borderRadius: m.role === "user" ? "12px 12px 4px 12px" : "12px 12px 12px 4px",
              padding: "0.45rem 0.75rem", fontSize: "0.82rem", maxWidth: "88%", lineHeight: 1.55, whiteSpace: "pre-wrap",
            }}>
              {m.text}
            </div>
          ))}
          {(pending || finalizing) && (
            <div style={{ alignSelf: "flex-start", background: "var(--bg)", borderRadius: "12px 12px 12px 4px", padding: "0.4rem 0.7rem", display: "flex", alignItems: "center", gap: 6, fontSize: "0.8rem", color: "var(--text-muted)" }}>
              {SPINNER} {finalizing ? "Rebuilding your plan…" : "Thinking…"}
            </div>
          )}
        </div>

        <div style={{ display: "flex", gap: "0.4rem" }}>
          <input value={input} onChange={e => setInput(e.target.value)} placeholder="Tell your coach what to change…"
            style={{ ...s.input, marginTop: 0 }}
            onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); handleSend(input); } }} />
          <button onClick={() => handleSend(input)} disabled={!input.trim() || pending || finalizing || clearing}
            style={{ ...s.btnPrimary, opacity: !input.trim() || pending || finalizing || clearing ? 0.6 : 1 }}>Send</button>
        </div>
      </div>

      {status && (
        <div style={{
          background: status.ok ? "color-mix(in srgb, #22c55e 15%, var(--surface))" : "color-mix(in srgb, #ef4444 15%, var(--surface))",
          border: `1px solid ${status.ok ? "#22c55e" : "#ef4444"}`,
          borderRadius: 8, padding: "0.5rem 0.75rem", fontSize: "0.8rem", marginBottom: "0.5rem", lineHeight: 1.5,
        }}>
          {status.ok ? status.text : `⚠️ ${status.text}`}
        </div>
      )}

      <button onClick={() => handleFinalize(false)} disabled={finalizing || pending || clearing}
        style={{
          ...s.btnPrimary, width: "100%", padding: "0.75rem", fontSize: "0.95rem",
          display: "flex", alignItems: "center", justifyContent: "center", gap: "0.4rem",
          opacity: finalizing || pending || clearing ? 0.65 : 1,
        }}>
        {finalizing ? <>{SPINNER} Finalizing…</> : "Finalize plan → update future calendar"}
      </button>
      <button onClick={() => handleFinalize(true)} disabled={finalizing || pending || clearing}
        style={{ ...s.btnSecondary, width: "100%", marginTop: "0.45rem", padding: "0.6rem" }}>
        Start fresh from Week 1 → replace entire calendar
      </button>
    </div>
  );
}
