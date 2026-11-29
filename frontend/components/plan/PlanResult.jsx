// Whatever the planner answered: a question back (travel mode, destination) or a plan.
import { NO_PLAN_STATUSES } from "../../services/constants.js";
import { requestFor, withDestination, withPlaceChoice, withTravelMode } from "../../services/tripText.js";
import PlaceCards from "./PlaceCards.jsx";
import PlaceCheck from "./PlaceCheck.jsx";
import PlanView from "./PlanView.jsx";
import TravelChoices from "./TravelChoices.jsx";

export default function PlanResult({
  result, lastRequest, onPlan, onDecide, onSignIn, onViewTrips, signedIn, busy, actionError,
}) {
  const pickPlace = (baseRequest) => (name) => {
    onPlan(withDestination(baseRequest, name), result.group);
  };

  if (NO_PLAN_STATUSES.includes(result.status)) {
    if (result.place_check) {
      return (
        <PlaceCheck check={result.place_check}
          onPick={(name) => onPlan(withPlaceChoice(result.request || lastRequest, result.place_check.typed, name),
            result.group)} />
      );
    }
    if (result.travel_options?.length) {
      return (
        <TravelChoices options={result.travel_options}
          onPick={(mode) => onPlan(withTravelMode(lastRequest, mode), result.group)} />
      );
    }
    if (result.suggestions?.length) {
      return (
        <>
          <PlaceCards items={result.suggestions} onPick={pickPlace(result.request)} />
          <p className="muted">Or type any other city or town in your request.</p>
        </>
      );
    }
    return null;
  }
  return (
    <PlanView result={result} onDecide={onDecide} onSignIn={onSignIn} onViewTrips={onViewTrips} signedIn={signedIn}
      onPickPlace={pickPlace(requestFor(result.constraints))} busy={busy} actionError={actionError} />
  );
}
