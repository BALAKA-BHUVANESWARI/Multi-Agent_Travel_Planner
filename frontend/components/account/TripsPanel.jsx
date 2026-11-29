// "My Trips": the account's trips for a signed-in traveller, and the trips saved as a guest in this browser.
import { useEffect, useState } from "react";
import { api, messageOf } from "../../services/api.js";
import { inr } from "../../services/format.js";
import { savedHere } from "../../services/savedTrips.js";
import Panel from "./Panel.jsx";

function Trips({ trips, onOpen }) {
  return trips.map((t) => (
    <div className="trip" key={t.thread_id}>
      <span>
        <b>{t.destination || "?"}</b> from {t.origin || "?"} · {t.start_date} · {String(t.days)} days
        {t.total_inr ? " · " + inr(t.total_inr) : ""}{" "}
        <span className="badge">{String(t.status || "").replace(/_/g, " ")}</span>
      </span>
      <button data-trip={t.thread_id} onClick={() => onOpen(t.thread_id)}>Open</button>
    </div>
  ));
}

export default function TripsPanel({ signedIn, onOpenTrip, onSignIn, onClose }) {
  const [trips, setTrips] = useState(null);
  const [here] = useState(savedHere);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    if (!signedIn) return undefined;
    let stale = false;
    api("/trips").then((r) => !stale && setTrips(r.trips))
      .catch((e) => !stale && setMessage({ kind: "bad", text: messageOf(e) }));
    return () => {
      stale = true;
    };
  }, [signedIn]);

  const open = async (thread) => {
    try {
      onOpenTrip(await api("/plan/" + encodeURIComponent(thread)));
    } catch (e) {
      const gone = String(e.message).startsWith("unknown thread");
      setMessage({
        kind: "bad",
        text: gone ? "This trip can't be opened: it is no longer on this server, or it belongs to another account."
          : messageOf(e),
      });
    }
  };

  // saved as a guest and not already in the account's list
  const guestOnly = here.filter((t) => !(trips || []).some((mine) => mine.thread_id === t.thread_id));
  return (
    <Panel title="My trips" message={message} onClose={onClose}>
      <div id="tripList" className="muted">
        {signedIn ? (
          <>
            {trips === null && !message && "Loading…"}
            {trips?.length === 0 && guestOnly.length === 0 && "No trips yet."}
            {trips && <Trips trips={trips} onOpen={open} />}
            {trips && guestOnly.length > 0 && <p style={{ margin: "10px 0 0" }}>Saved as a guest in this browser:</p>}
            {trips && <Trips trips={guestOnly} onOpen={open} />}
          </>
        ) : (
          <>
            {here.length === 0 && <p>No saved trips yet. Approve a plan to save it here.</p>}
            <Trips trips={here} onOpen={open} />
            <p style={{ margin: "10px 0 6px" }}>
              As a guest, this list is kept in this browser only. Trips you plan while signed in are kept in your
              account.
            </p>
            <button id="tripsSignIn" onClick={onSignIn}>Sign in</button>
          </>
        )}
      </div>
    </Panel>
  );
}
