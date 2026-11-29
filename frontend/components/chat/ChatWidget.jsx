// The chat button and window. The chat plans, changes and answers; approving, saving and cancelling are only the
// buttons on the page. Messages are kept on this screen only and are gone after a reload. So that a follow-up such as
// "and the next one?" makes sense, the last few go back to the server with the next message; it does not save them.
import { useEffect, useRef, useState } from "react";
import { api } from "../../services/api.js";
import ChatPanel from "./ChatPanel.jsx";

const WELCOME = {
  from: "bot",
  text: "Hi! Tell me about your trip, by typing or with the microphone. For example: “3 days in Goa from Delhi, "
    + "budget 30000”. Once there's a plan, ask me about it or ask for changes. Approving and saving are always "
    + "done with the buttons.",
  suggestions: [],
  actions: [],
};

// What the server marked as safe to send back, from the latest replies in a row about this plan. A reply about anything
// else (a change, an emergency, a request to approve) ends the run. A message that could not be sent is passed over.
function recentTurns(messages, threadId) {
  const turns = [];
  for (let i = messages.length - 1; i >= 0 && turns.length < 3; i -= 1) {
    const { from, failed, carry } = messages[i];
    if (from !== "bot" || failed) continue;
    if (!carry || carry.thread_id !== threadId) break;
    turns.unshift(carry);
  }
  return turns;
}

export default function ChatWidget({ result, busy, voice, readMembers, onResult, onClear, onShowPlan, onEmergency }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([WELCOME]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const add = (message) => setMessages((old) => [...old, { suggestions: [], actions: [], ...message }].slice(-60));

  const send = async (text) => {
    const message = text.trim();
    if (!message || sending || busy) return;
    add({ from: "you", text: message });
    setDraft("");
    setSending(true);
    try {
      const members = readMembers();
      const history = result?.thread_id ? recentTurns(messages, result.thread_id) : [];
      const data = await api("/chat", {
        message,
        ...(result?.thread_id && { thread_id: result.thread_id }),
        ...(members.length && { group: members }),
        ...(history.length && { history }),
      });
      if (!mounted.current) return; // signed out meanwhile: the answer belongs to the earlier traveller
      // `about` is the plan on screen that the quick replies belong to
      const about = data.result || (data.actions.includes("clear") ? null : result);
      add({ from: "bot", text: data.reply, ai: data.source === "ai", aiGuide: data.source === "guide",
        guide: data.guide, suggestions: data.suggestions,
        actions: data.actions, carry: data.carry, about });
      if (data.result) onResult(data.result);
      if (data.actions.includes("clear")) onClear();
    } catch (e) {
      if (!mounted.current) return;
      // fetch itself throws a TypeError when the server can't be reached
      add({ from: "bot", failed: true,
        text: e instanceof TypeError ? "I couldn't reach the server. Check that it's still running." : e.message });
      setDraft((now) => now || message); // so it can be sent again
    }
    setSending(false);
  };

  // on a phone the window covers the page, so it closes before showing something there
  const leaveFor = (show) => () => {
    if (window.matchMedia("(max-width: 640px)").matches) setOpen(false);
    show();
  };

  return (
    <>
      {open && (
        <ChatPanel messages={messages} draft={draft} onDraft={setDraft} onSend={send} sending={sending}
          result={result} pageBusy={busy && !sending} voice={voice} onClose={() => setOpen(false)}
          onShowPlan={leaveFor(onShowPlan)} onEmergency={leaveFor(onEmergency)} />
      )}
      <button type="button" className={`chat-launcher ${open ? "is-open" : ""}`} aria-expanded={open}
        onClick={() => setOpen((o) => !o)}>
        💬 {open ? "Close chat" : "Chat"}
      </button>
    </>
  );
}
