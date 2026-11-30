import { Card, Empty, Small, Status, Table, Tile } from "../charts.jsx";
import { money } from "./Scorecard.jsx";
import { KINDS, count, ms, when, words } from "../format.js";

const JOBS = { intake: "Reading the request", activities: "Ranking places", writer: "Writing the summary", chat: "Chat answers", voice: "Voice to text" };
const job = (name) => JOBS[name] || name;

function CostPerTrip({ cost: c }) {
  const other = c.other;
  return (
    <>
      <Card title="Cost per successful trip" note="AI tokens and live-price credits of all planning and change requests, failed ones too, divided by the trips that reached a plan. Saved answers used again cost nothing and are not counted. Chat and voice are listed separately.">
        {c.trips ? (
          <div className="tiles flat">
            <Tile label="AI tokens per trip" value={count(c.tokens_per_trip)} note={<>{count(c.tokens)} tokens over {count(c.trips)} trips <Small n={c.trips} /></>} />
            <Tile label="Live-price credits per trip" value={count(c.credits_per_trip)} note={`${count(c.credits)} credits in all`} />
            <Tile label="Money per trip" value={c.money?.per_trip != null ? money(c.money.currency, c.money.per_trip) : "Not worked out"} note={c.money ? (c.money.partial ? "partial: some models have no price" : "at your prices, not a bill") : c.money_note} />
            <Tile label="AI calls for planning" value={count(c.calls)} note={`${count(c.tokens_in)} tokens in, ${count(c.tokens_out)} out${c.estimated_calls ? `, ${count(c.estimated_calls)} estimated` : ""}`} />
          </div>
        ) : (
          <Empty>No trip has reached a plan in these records.</Empty>
        )}
        {c.money && <p className="note">{c.money.note} Total at these prices: {money(c.money.currency, c.money.total)}.</p>}
        <p className="note">The app has no prices built in and cannot see a provider’s bill. On free tiers you may pay nothing. To see what the tokens would cost, add <code>EVAL_PRICES=prices.json</code> to <code>.env</code>, put that file in the project folder, and restart the server. Take the prices from your provider’s price page:</p>
        <pre>{'{"currency": "USD",\n "models": {"model name as shown below": {"input_per_million": 0.0, "output_per_million": 0.0}}}'}</pre>
      </Card>
      <Card title="Tokens by job and model" note="A call that failed usually reports no tokens.">
        <Table caption="Tokens by job and model" rows={c.by_job} keyOf={(j) => `${j.job}/${j.model}`} empty="No call to an AI provider is recorded for these filters." columns={[
          { title: "Job", show: (j) => job(j.job) },
          { title: "Model", show: (j) => j.model || "–" },
          { title: "In the cost per trip", show: (j) => (j.in_trip_cost ? "yes" : "no") },
          { title: "Calls", num: true, show: (j) => count(j.calls) },
          { title: "Tokens in", num: true, show: (j) => count(j.tokens_in) },
          { title: "Tokens out", num: true, show: (j) => count(j.tokens_out) },
        ]} />
        {other.calls > 0 && <p className="note">Not part of the cost per trip: {count(other.calls)} calls from chat and other requests ({count(other.tokens_in)} tokens in, {count(other.tokens_out)} out{other.credits ? `, ${count(other.credits)} live-price credits` : ""}).</p>}
      </Card>
    </>
  );
}

export default function AiModels({ data, section }) {
  if (section === "cost") return <CostPerTrip cost={data.cost} />;
  return (
    <>
      <Card title="By job" note="Each time the planner wanted help from an AI model. When no model answers, built-in rules do the job, so the plan is still made. “No key” means no AI key was set.">
        <Table
          caption="AI requests by job"
          rows={data.jobs}
          keyOf={(j) => j.job}
          empty="No AI help was requested in these requests."
          columns={[
            { title: "Job", show: (j) => job(j.job) },
            { title: "Asked", num: true, show: (j) => count(j.asked) },
            { title: "Answered by a model", num: true, show: (j) => count(j.answered) },
            { title: "…of those, by a backup", num: true, show: (j) => count(j.by_fallback) },
            { title: "From saved answers", num: true, show: (j) => count(j.from_cache) },
            { title: "No answer (rules used)", num: true, show: (j) => count(j.unanswered) },
            { title: "No key", num: true, show: (j) => count(j.no_key) },
          ]}
        />
      </Card>

      <Card title="By model" note="Every attempt sent to a provider. Token numbers come from the provider; when it sends none, they are estimated from the text length and marked.">
        <Table
          caption="AI calls by model"
          rows={data.models}
          empty="No call to an AI provider is recorded for these filters."
          columns={[
            { title: "Job", show: (m) => job(m.job) },
            { title: "Provider", show: (m) => m.provider },
            { title: "Model", show: (m) => m.model || "–" },
            { title: "Calls", num: true, show: (m) => <>{count(m.calls)} <Small n={m.calls} /></> },
            { title: "OK", num: true, show: (m) => count(m.ok) },
            { title: "Failed", num: true, show: (m) => <>{count(m.failed)}{m.failed > 0 && <small> {Object.entries(m.failures).map(([k, v]) => `${words(k)} ${v}`).join(", ")}</small>}</> },
            { title: "Retries", num: true, show: (m) => count(m.retries) },
            { title: "Backup answers", num: true, show: (m) => count(m.fallback_answers) },
            { title: "Median", num: true, show: (m) => ms(m.median_ms) },
            { title: "p90", num: true, show: (m) => ms(m.p90_ms) },
            { title: "Slowest", num: true, show: (m) => ms(m.max_ms) },
            { title: "Tokens in / out", num: true, show: (m) => (m.job === "voice" ? "–" : <>{count(m.tokens_in)} / {count(m.tokens_out)}{m.estimated_token_calls > 0 && <small> {m.estimated_token_calls} estimated</small>}</>) },
          ]}
        />
      </Card>

      <Card title="Each call" note={data.total_calls > data.calls.length ? `The newest ${data.calls.length} of ${count(data.total_calls)}. Download to get them all.` : "Newest first. Open a request to see where the call sits in it."}>
        <Table
          caption="Each AI call"
          rows={data.calls}
          empty="No AI call is recorded for these filters."
          columns={[
            { title: "Time", show: (c) => <a href={`#traces/${c.run_id}`}>{when(c.time)}</a> },
            { title: "Request", show: (c) => KINDS[c.request] || c.request },
            { title: "Job", show: (c) => job(c.job) },
            { title: "Provider", show: (c) => (c.provider === "cache" ? "saved answer" : c.provider === "none" ? "no model" : c.provider) },
            { title: "Model", show: (c) => c.model || "–" },
            { title: "Result", show: (c) => <Status value={c.result} /> },
            { title: "Why / code", show: (c) => [c.http_status && `HTTP ${c.http_status}`, words(c.error), c.fallback && "backup provider"].filter(Boolean).join(" · ") || "–" },
            { title: "Attempt", num: true, show: (c) => c.attempt ?? "–" },
            { title: "Time taken", num: true, show: (c) => ms(c.duration_ms) },
            { title: "Tokens in / out", num: true, show: (c) => (c.tokens_in == null ? "–" : `${count(c.tokens_in)} / ${count(c.tokens_out)}${c.tokens_estimated ? " (estimated)" : ""}`) },
          ]}
        />
      </Card>
    </>
  );
}
