// The confirmation after approving, and what a saved trip opened from My Trips shows.
import { useEffect, useRef } from "react";

export default function SavedCard({ reopened, signedIn, onViewTrips }) {
  const card = useRef(null);

  // just saved: bring the confirmation into view (parts above it go away when the plan is saved)
  useEffect(() => {
    if (!reopened) card.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [reopened]);

  return (
    <div className="card saved" id="savedCard" ref={card} role="status">
      <div className="big"><span aria-hidden="true">✅ </span>{reopened ? "Saved trip" : "Trip successfully saved!"}</div>
      <p style={{ margin: "6px 0" }}>
        Your itinerary has been approved and saved. No bookings or payments have been made.
      </p>
      <p className="muted" style={{ margin: "0 0 10px" }}>
        {signedIn ? "It is listed under My Trips in your account."
          : "It is listed under My Trips. As a guest, that list is kept in this "
            + "browser only."}
      </p>
      <button id="viewTrips" onClick={onViewTrips}>View My Trips</button>
    </div>
  );
}
