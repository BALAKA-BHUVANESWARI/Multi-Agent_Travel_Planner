import { Bars, Card, Empty, Small, Status, Table, Tile } from "../charts.jsx";
import { KINDS, count, ms, percent, when } from "../format.js";

const FAILED = { agent: "Agent", tool: "Tool call", llm_call: "AI call", retrieval: "Data lookup" };
const failedNames = (kinds) => kinds.map((k) => FAILED[k] || k).join(", ");

function ToolCalls({ tools }) {
  const total = tools.total;
  return (
    <>
      <Card title="Tool execution success" note="A tool call is one use of a planning tool, such as searching flights or getting the weather. “Not possible” is a correct answer (for example no flight for that route), so it counts as success. Each retry is a call of its own.">
        {total.calls ? (
          <div className="tiles flat">
            <Tile label="Success rate" value={percent(total.success_rate)} note={<>{count(total.calls - total.errors)} of {count(total.calls)} calls <Small n={total.calls} /></>} />
            <Tile label="Errors" value={count(total.errors)} />
            <Tile label="Not possible" value={count(total.not_possible)} />
            <Tile label="Retries" value={count(total.retries)} />
          </div>
        ) : (
          <Empty>No tool call matches these filters.</Empty>
        )}
      </Card>
      <Card title="Each tool">
        <Table caption="Each tool" rows={tools.by_tool} keyOf={(t) => t.tool} columns={[
          { title: "Tool", show: (t) => t.tool },
          { title: "Calls", num: true, show: (t) => <>{count(t.calls)} <Small n={t.calls} /></> },
          { title: "Success rate", num: true, show: (t) => percent(t.success_rate) },
          { title: "OK", num: true, show: (t) => count(t.ok) },
          { title: "Not possible", num: true, show: (t) => count(t.not_possible) },
          { title: "Errors", num: true, show: (t) => count(t.errors) },
          { title: "Retries", num: true, show: (t) => count(t.retries) },
          { title: "Median", num: true, show: (t) => ms(t.median_ms) },
          { title: "p90", num: true, show: (t) => ms(t.p90_ms) },
          { title: "Slowest", num: true, show: (t) => ms(t.max_ms) },
        ]} />
      </Card>
    </>
  );
}

function Recovery({ r }) {
  return (
    <>
      <Card title="Agent failure and recovery" note="An agent run fails when it ends with an error or with less than asked; agents that were not needed are not counted. A request “recovered” when something failed in it (agent, tool, AI call or data lookup) and it still ended OK with a full result, because the planner retried, used another source or used its own rules. Requests that ended with a question are left out of the recovery rate.">
        <div className="tiles flat">
          <Tile label="Agent failure rate" value={percent(r.failure_rate)} note={<>{count(r.agent_failures)} of {count(r.agent_runs)} agent runs <Small n={r.agent_runs} /></>} />
          <Tile label="Recovery rate" value={percent(r.recovery_rate)} note={r.judged ? <>{count(r.recovered)} of {count(r.judged)} requests with a failure <Small n={r.judged} /></> : "no failure to recover from"} />
          <Tile label="Not recovered" value={count(r.not_recovered)} />
          <Tile label="Finished with a part result" value={count(r.partly)} />
          <Tile label="Ended with a question" value={count(r.asked)} note="not judged" />
        </div>
      </Card>
      <Card title="By what failed" note="One request can be in more than one row.">
        <Table caption="Recovery by what failed" rows={r.by_type} keyOf={(t) => t.type} empty="Nothing failed in these requests." columns={[
          { title: "What failed", show: (t) => FAILED[t.type] || t.type },
          { title: "Requests", num: true, show: (t) => <>{count(t.requests)} <Small n={t.requests} /></> },
          { title: "Recovered", num: true, show: (t) => count(t.recovered) },
          { title: "Part result", num: true, show: (t) => count(t.partly) },
          { title: "Not recovered", num: true, show: (t) => count(t.not_recovered) },
          { title: "Asked a question", num: true, show: (t) => count(t.asked) },
          { title: "Recovery rate", num: true, show: (t) => percent(t.recovery_rate) },
        ]} />
      </Card>
      <Card title="Requests that did not fully recover" note="The newest 20.">
        <Table caption="Requests that did not fully recover" rows={r.unrecovered} keyOf={(u) => u.id} empty="None." columns={[
          { title: "Time", show: (u) => <a href={`#traces/${u.id}`}>{when(u.time)}</a> },
          { title: "Request", show: (u) => KINDS[u.request] || u.request },
          { title: "Ended", show: (u) => (u.ending === "partly" ? <Status value="warning" label="Part result" /> : <Status value="failed" label="Not recovered" />) },
          { title: "What failed", show: (u) => failedNames(u.failed) },
        ]} />
      </Card>
    </>
  );
}

export default function Agents({ data, section }) {
  if (section === "tools") return <ToolCalls tools={data.tools} />;
  if (section === "recovery") return <Recovery r={data.reliability} />;
  const rows = data.agents;
  if (!rows.length) return <Card title="Agents"><Empty>No agent ran in the requests that match these filters.</Empty></Card>;
  return (
    <>
      <Card title="Typical time per agent" note="Median time of one run. The flight, hotel, weather and activities agents run side by side, so their times do not add up to the plan time.">
        <Bars rows={rows.map((a) => ({ key: a.agent, label: a.agent, value: a.median_ms, text: ms(a.median_ms) }))} />
      </Card>
      <Card
        title="Agents in detail"
        note="Success: the agent finished normally. Limited: it finished with less than asked, for example after a tool failed. Replans that did not need an agent are not counted. Retries are second and later attempts."
      >
        <Table
          caption="Agents in detail"
          rows={rows}
          keyOf={(a) => a.agent}
          columns={[
            { title: "Agent", show: (a) => a.agent },
            { title: "Runs", num: true, show: (a) => <>{count(a.runs)} <Small n={a.runs} /></> },
            { title: "Success rate", num: true, show: (a) => percent(a.success_rate) },
            { title: "Limited", num: true, show: (a) => count(a.degraded) },
            { title: "Errors", num: true, show: (a) => count(a.errors) },
            { title: "Median", num: true, show: (a) => ms(a.median_ms) },
            { title: "p90", num: true, show: (a) => ms(a.p90_ms) },
            { title: "Slowest", num: true, show: (a) => ms(a.max_ms) },
            { title: "Tool calls", num: true, show: (a) => count(a.tool_calls) },
            { title: "Tool retries", num: true, show: (a) => count(a.tool_retries) },
            { title: "Tool errors", num: true, show: (a) => count(a.tool_errors) },
            { title: "AI calls", num: true, show: (a) => count(a.ai_calls) },
            { title: "AI retries", num: true, show: (a) => count(a.ai_retries) },
            { title: "Lookups (failed)", num: true, show: (a) => `${count(a.lookups)} (${count(a.failed_lookups)})` },
          ]}
        />
      </Card>
    </>
  );
}
