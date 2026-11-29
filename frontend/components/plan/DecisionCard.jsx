// Human approval, in two steps: "Approve & Save Trip" shows a summary to check, and only "Yes" there saves it.
// Saving books nothing and takes no payment.
import { useEffect, useRef, useState } from "react";
import ActionStatus from "./ActionStatus.jsx";
import TripReview from "./TripReview.jsx";

const inputStyle = { flex: 1, minWidth: 0, padding: 8 };

export default function DecisionCard({ result, onDecide, busy, error }) {
  const [feedback, setFeedback] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const card = useRef(null);
  const opened = useRef(false);
  const approval = result.pending_approval;
  const canRevise = Boolean(approval?.can_revise);

  // the review is taller than the first box, and going back is shorter: keep the box in view either way
  useEffect(() => {
    if (!opened.current && !reviewing) return;
    opened.current = true;
    card.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [reviewing]);

  if (reviewing) {
    return (
      <div className="card" id="decision" ref={card}>
        <b>Review your trip</b>
        <TripReview result={result} />
        <p style={{ margin: "10px 0" }}>
          Are you satisfied with this travel plan?{" "}
          <span className="muted">Saving it books nothing and takes no payment.</span>
        </p>
        <div className="row">
          <button className="primary" id="approveYes" onClick={() => onDecide({ action: "approve" })}>
            Yes, approve &amp; save
          </button>
          <button id="reviewBack" onClick={() => setReviewing(false)}>Not yet, go back</button>
        </div>
        <ActionStatus busy={busy} error={error} />
      </div>
    );
  }
  return (
    <div className="card" id="decision" ref={card}>
      <b>Your decision</b>
      <p className="muted" style={{ margin: "4px 0 10px" }}>
        Happy with this plan? Approve it to save it to My Trips; nothing is booked or paid. To change it first, try
        “make it cheaper”, “budget 80000”, “make it 4 days”, “add 1 person”, “move it to January”, “go by train”,
        “change destination to Jaipur”, “skip water sports”, “more food” or “relaxed pace”.
      </p>
      <div className="row">
        <button className="primary" id="approve" onClick={() => setReviewing(true)}>Approve &amp; Save Trip</button>
        <button className="danger" id="cancel" onClick={() => onDecide({ action: "cancel" })}>Cancel</button>
      </div>
      <ActionStatus busy={busy} error={error} />
      <div className="row" style={{ marginTop: 10, flexWrap: "nowrap" }}>
        <input id="fb" style={inputStyle} disabled={!canRevise} value={feedback}
          placeholder={canRevise ? "Request changes…" : "Revision limit reached"} aria-label="Request changes"
          onChange={(e) => setFeedback(e.target.value)} />
        <button id="revise" disabled={!canRevise}
          onClick={() => feedback.trim() && onDecide({ action: "revise", feedback: feedback.trim() })}>
          Request changes
        </button>
      </div>
      <p className="muted" style={{ margin: "6px 0 0", fontSize: 13 }}>
        {approval ? approval.revisions_left : 0} revision(s) left
      </p>
    </div>
  );
}
