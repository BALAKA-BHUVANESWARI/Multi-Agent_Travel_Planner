// Budget satisfaction and preference matching, trip by trip.
import { Card, Empty, Small, Status, Table, Tile } from "../charts.jsx";
import { count, percent, when } from "../format.js";

export default function TripQuality({ data }) {
  const { budget: b, preferences: p, tests, trips } = data;
  return (
    <>
      <Card title="Budget constraint satisfaction" note="Each trip’s latest plan. A plan with no transport or hotel price is left out, because its total is too low to judge.">
        {b.trips || b.incomplete ? (
          <div className="tiles flat">
            <Tile label="Within budget" value={percent(b.share)} note={<>{count(b.within)} of {count(b.trips)} trips <Small n={b.trips} /></>} />
            <Tile label="Over budget" value={count(b.over)} note="the plan says so with a warning" />
            <Tile label="Needed a cheaper replan" value={count(b.needed_replan)} note={b.needed_replan ? `${count(b.within_after_replan)} then fitted the budget` : "none"} />
            <Tile label="Part plans left out" value={count(b.incomplete)} />
          </div>
        ) : (
          <Empty>No finished plan is recorded for these filters.</Empty>
        )}
        {b.recent_over.length > 0 && (
          <>
            <h3>Over budget, newest first</h3>
            <Table caption="Trips over budget" rows={b.recent_over} keyOf={(r) => r.id} columns={[
              { title: "Time", show: (r) => <a href={`#traces/${r.id}`}>{when(r.time)}</a> },
              { title: "Automatic replans tried", num: true, show: (r) => count(r.replans) },
            ]} />
          </>
        )}
      </Card>

      <Card title="Preference matching: your trips" note="An interest counts as met when at least one planned activity matches it. Only counts are recorded, never which interests they were. Nothing is noted for a traveller with saved interests, for a plan without interests, or for plans made before this was added.">
        {p.trips ? (
          <div className="tiles flat">
            <Tile label="Interests met" value={percent(p.share)} note={<>{count(p.met)} of {count(p.asked)} <Small n={p.trips} /></>} />
            <Tile label="Trips with every interest met" value={`${count(p.trips_all_met)} of ${count(p.trips)}`} />
            <Tile label="Activities that match an interest" value={percent(p.activity_share)} note={`${count(p.activities_matching)} of ${count(p.activities)}`} />
            <Tile label="Trips without this figure" value={count(p.trips_without_figure)} />
          </div>
        ) : (
          <Empty>Not recorded yet. Make a new plan that names interests, for example “we like beaches and food”.{p.trips_without_figure > 0 && ` ${count(p.trips_without_figure)} recorded trip(s) have no figure.`}</Empty>
        )}
      </Card>

      <Card title="Preference matching: saved tests" note={tests.saved ? `Made-up test requests, from python -m evaluation.run_evaluation, ${when(tests.saved)}. These filters do not apply.` : "Made-up test requests. These filters do not apply."}>
        {tests.measures.length ? (
          <Table caption="Preference matching in saved tests" rows={tests.measures} keyOf={(m) => m.part} columns={[
            { title: "Measure", show: (m) => <span className="wrapcell">{m.label}</span> },
            { title: "Average", num: true, show: (m) => percent(m.mean) },
            { title: "Test cases", num: true, show: (m) => <>{count(m.cases)} <Small n={m.cases} /></> },
          ]} />
        ) : (
          <Empty>No saved result. In the backend folder run <code>python -m evaluation.run_evaluation</code>.</Empty>
        )}
        {tests.judge_mean != null && <p className="note">AI judge, preference match: {tests.judge_mean} out of 5 (from evals/report.md; AI judges are noisy).</p>}
      </Card>

      <Card title="Latest trips" note="The newest 50 trips: each one’s latest plan. Open a time to see every step.">
        <Table caption="Latest trips" rows={trips} keyOf={(r) => r.id} empty="No finished plan is recorded for these filters." columns={[
          { title: "Time", show: (r) => <a href={`#traces/${r.id}`}>{when(r.time)}</a> },
          { title: "Days", num: true, show: (r) => r.days ?? "–" },
          { title: "Travellers", num: true, show: (r) => r.travelers ?? "–" },
          { title: "Budget", show: (r) => (r.over_budget == null ? "–" : r.incomplete?.length ? <Status value="info" label="Part plan" /> : r.over_budget ? <Status value="warning" label="Over" /> : <Status value="ok" label="Within" />) },
          { title: "Cheaper replans", num: true, show: (r) => count(r.replans ?? 0) },
          { title: "Interests met", num: true, show: (r) => (r.interests_asked ? `${count(r.interests_met)} of ${count(r.interests_asked)}` : "–") },
          { title: "Matching activities", num: true, show: (r) => (r.activities_planned ? `${count(r.activities_matching)} of ${count(r.activities_planned)}` : "–") },
        ]} />
      </Card>
    </>
  );
}
