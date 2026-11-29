// The trips a guest approved, so that "My Trips" can list them without an account. The plans themselves are kept by
// the server; this browser keeps only what the list shows.
import { storage } from "./storage.js";
import { placeName } from "./format.js";

const KEY = "tp_saved_trips";
const MOST = 50;

export function savedHere() {
  try {
    const list = JSON.parse(storage.get(KEY) || "[]");
    return Array.isArray(list) ? list.filter((t) => t && typeof t.thread_id === "string") : [];
  } catch {
    return [];
  }
}

export function keepHere(result) {
  const trip = result.constraints;
  const entry = {
    thread_id: result.thread_id,
    status: "saved",
    destination: placeName(trip, "destination"),
    origin: placeName(trip, "origin"),
    start_date: trip.start_date,
    days: trip.days,
    total_inr: result.budget_report?.total,
  };
  const others = savedHere().filter((t) => t.thread_id !== entry.thread_id);
  storage.set(KEY, JSON.stringify([entry, ...others].slice(0, MOST)));
}
