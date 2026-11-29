// What is about to be saved, in a few lines, so the traveller can check it before approving.
import { MODE_NAME } from "../../services/constants.js";
import { inr, longDay, placeName } from "../../services/format.js";
import { PriceBadge } from "../common/PriceBadge.jsx";

const Row = ({ label, children }) => (
  <>
    <dt>{label}</dt>
    <dd>{children}</dd>
  </>
);

export default function TripReview({ result }) {
  const trip = result.constraints;
  const { start_date: start, end_date: end } = result.itinerary;
  const transport = result.flight?.selected;
  const room = result.hotel?.selected;
  const journey = transport && result.flight.journey;
  const report = result.budget_report;
  const missing = report.incomplete || [];
  return (
    <dl className="review" id="tripReview">
      <Row label="Destination">
        <b>{placeName(trip, "destination")}</b> <span className="muted">from {placeName(trip, "origin")}</span>
      </Row>
      <Row label="Travel dates">
        {longDay(start)} to {longDay(end)} ({trip.days} days)
        {journey?.extra_days > 0 && (
          <div className="muted">Leave home {longDay(journey.leave_date)}, back home {longDay(journey.home_date)}</div>
        )}
      </Row>
      <Row label="Travellers">{trip.travelers}</Row>
      <Row label="Hotel">
        {!room ? "No hotel in this plan" : (
          <>
            {room.label} <PriceBadge block={result.hotel} />
            <div className="muted">{room.nights} night(s), {room.rooms} room(s): {inr(room.total)}</div>
          </>
        )}
      </Row>
      <Row label="Transport">
        {!transport ? "No transport in this plan" : (
          <>
            {MODE_NAME[transport.mode] || "Flight"}: {transport.label} <PriceBadge block={result.flight} />
            <div className="muted">{inr(transport.price_pp)} per person, there and back</div>
          </>
        )}
      </Row>
      <Row label="Estimated total">
        <b>{inr(report.total)}</b> of your {inr(report.budget)} budget
        <div style={{ color: `var(--${report.over_budget ? "bad" : "ok"})` }}>
          {report.over_budget ? `Over your budget by ${inr(report.total - report.budget)}`
            : `${inr(report.remaining)} left`}
        </div>
        {missing.length > 0 && (
          <div className="muted">
            The total leaves out: {missing.map((part) => (part === "flight" ? "transport" : part)).join(", ")}
          </div>
        )}
      </Row>
    </dl>
  );
}
