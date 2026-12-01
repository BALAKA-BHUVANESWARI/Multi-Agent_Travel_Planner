// The Overview: ten measures, each with its figure, what it was counted from, and a link to the detail.
// A measure with nothing to measure says so. It is never shown as 0.
import { Small } from "../charts.jsx";
import { count, ms, percent, when } from "../format.js";

const day = (iso) => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "date unknown");
export const money = (currency, value) => `${currency} ${Number(value).toLocaleString("en-IN", { maximumSignificantDigits: 3 })}`;
const plural = (n, one, many) => `${count(n)} ${n === 1 ? one : many || one + "s"}`;

function Metric({ number, name, source, tested, href, children }) {
  return (
    <li className="metric">
      <h3>
        <i aria-hidden="true">{number}</i>
        {name}
      </h3>
      {children}
      <p className="metric-foot">
        <span className={tested ? "from tested" : "from"}>{source}</span>
        <a href={href} aria-label={`Details: ${name}`}>Details →</a>
      </p>
    </li>
  );
}

// one big figure and the counts behind it
const Figure = ({ value, label, children }) => (
  <div className="figure">
    {label && <span>{label}</span>}
    <b>{value}</b>
    {children && <p>{children}</p>}
  </div>
);
const Nothing = ({ children }) => (
  <div className="figure none">
    <b>Not measured yet</b>
    <p>{children}</p>
  </div>
);

function Completion({ c }) {
  return (
    <Metric number={1} name="Task completion rate" source="Your use" href="#requests">
      {c.share == null ? <Nothing>No plan request that could be completed is recorded.</Nothing> : (
        <Figure value={percent(c.share)}>
          {count(c.completed)} of {plural(c.eligible, "plan request")} ended with a complete plan. <Small n={c.eligible} />
          {c.stopped > 0 && ` ${count(c.stopped)} more not counted: the planner asked a question or stopped on purpose.`}
        </Figure>
      )}
    </Metric>
  );
}

function Budget({ b }) {
  return (
    <Metric number={2} name="Budget constraint satisfaction" source="Your use" href="#quality">
      {b.share == null ? <Nothing>No finished plan with a full price is recorded.</Nothing> : (
        <Figure value={percent(b.share)}>
          {count(b.within)} of {plural(b.trips, "trip")} cost no more than the budget. <Small n={b.trips} />
          {b.incomplete > 0 && ` ${count(b.incomplete)} part plan(s) not counted.`}
        </Figure>
      )}
    </Metric>
  );
}

const SHORT = { activity: "planned activities matching an interest", destination: "suggested destinations matching an interest", group: "group members served" };

function Preferences({ mine, tests }) {
  const [first, ...rest] = tests.measures;
  const recorded = mine.share != null;
  return (
    <Metric number={3} name="Preference matching" source={recorded ? "Your use" : first ? `Saved test · ${day(tests.saved)}` : "Your use"}
      tested={!recorded && Boolean(first)} href="#quality">
      {recorded ? (
        <Figure value={percent(mine.share)}>
          {count(mine.met)} of {plural(mine.asked, "interest")} asked for appear in the plan, over {plural(mine.trips, "trip")}. <Small n={mine.trips} />
        </Figure>
      ) : first ? (
        <Figure value={percent(first.mean)}>
          {first.label}, {plural(first.cases, "test case")}.
          {rest.length > 0 && ` Also: ${rest.map((m) => `${percent(m.mean)} ${SHORT[m.part] || m.label.toLowerCase()}`).join("; ")}.`}
          {" "}Your own trips: not recorded yet. New plans are counted.
        </Figure>
      ) : (
        <Nothing>No plan with interests has been recorded, and there is no saved test. In the backend folder run <code>python -m evaluation.run_evaluation</code>.</Nothing>
      )}
    </Metric>
  );
}

function Retrieval({ search }) {
  const method = search && (search.methods.find((m) => m.method === search.in_use) || search.methods[0]);
  return (
    <Metric number={4} name="Retrieval Recall@K and MRR" source={method ? `Saved test · ${day(method.saved)}` : "Saved test"} tested href="#retrieval/guides">
      {!method ? <Nothing>No saved search test. In the backend folder run <code>python evals/run_retrieval_eval.py</code>.</Nothing> : (
        <div className="figure">
          <dl className="quad">
            {[1, 3, 5].map((k) => (
              <div key={k}><dt>Recall@{k}</dt><dd>{percent(method[`recall${k}`])}</dd></div>
            ))}
            <div><dt>MRR@5</dt><dd>{method.mrr == null ? "–" : method.mrr.toFixed(2)}</dd></div>
          </dl>
          <p>
            Travel-guide search, {method.method === search.in_use ? "the method the chat uses" : "not the method the chat uses"} ({method.method === "bm25" ? "BM25 words" : method.method}), {plural(method.questions, "question")}.
            {!method.marked_final && " This saved file was marked not final."}
          </p>
        </div>
      )}
    </Metric>
  );
}

function Faithfulness({ judge }) {
  return (
    <Metric number={5} name="Answer faithfulness" source={judge ? `Saved test · ${day(judge.started)}` : "Saved test"} tested href="#hallucinations/faithfulness">
      {!judge ? <Nothing>No finished live AI test with a judge is saved. In the backend folder run <code>python evals/run_live_evals.py</code>.</Nothing> : (
        <Figure value={percent(judge.share)}>
          In {count(judge.faithful)} of {plural(judge.judged, "AI summary and chat answer", "AI summaries and chat answers")} an AI judge found nothing unsupported. <Small n={judge.judged} />
          {judge.judged_by_itself > 0 && ` ${judge.judged_by_itself >= judge.judged ? "The judge was the same AI that wrote them." : `${count(judge.judged_by_itself)} were judged by the same AI that wrote them.`}`}
        </Figure>
      )}
    </Metric>
  );
}

function Hallucination({ h }) {
  return (
    <Metric number={6} name="Hallucination rate" source="Your use" href="#hallucinations/checks">
      {h.share == null ? <Nothing>No AI output has been checked in these records.</Nothing> : (
        <Figure value={percent(h.share)}>
          {count(h.flagged)} of {plural(h.checked, "automatic check")} flagged a detail not in the plan. <Small n={h.checked} />
          {" "}Not proof: the checks can miss made-up claims.
          {h.marked_real + h.marked_false_alarm > 0 && ` You marked ${count(h.marked_real)} real, ${count(h.marked_false_alarm)} false alarm.`}
        </Figure>
      )}
    </Metric>
  );
}

function Tools({ t }) {
  return (
    <Metric number={7} name="Tool execution success rate" source="Your use" href="#agents/tools">
      {t.success_rate == null ? <Nothing>No tool call is recorded.</Nothing> : (
        <Figure value={percent(t.success_rate)}>
          {count(t.calls - t.errors)} of {plural(t.calls, "tool call")} gave an answer. {plural(t.errors, "error")}, {plural(t.retries, "retry", "retries")}. <Small n={t.calls} />
        </Figure>
      )}
    </Metric>
  );
}

function Reliability({ r }) {
  return (
    <Metric number={8} name="Agent failure and recovery rate" source="Your use" href="#agents/recovery">
      {r.failure_rate == null && r.recovery_rate == null ? <Nothing>No agent run is recorded.</Nothing> : (
        <div className="pair-figures">
          <Figure label="Failure" value={percent(r.failure_rate)}>
            {count(r.agent_failures)} of {plural(r.agent_runs, "agent run")} failed or fell short.
          </Figure>
          <Figure label="Recovery" value={r.recovery_rate == null ? "–" : percent(r.recovery_rate)}>
            {r.judged ? `${count(r.recovered)} of ${plural(r.judged, "request")} with a failed step still finished well.` : "No failed step to recover from."}
          </Figure>
        </div>
      )}
    </Metric>
  );
}

function Latency({ l }) {
  return (
    <Metric number={9} name="Average latency" source="Your use" href="#requests">
      {l.average_ms == null ? <Nothing>No full plan is recorded.</Nothing> : (
        <Figure value={ms(l.average_ms)}>
          Average of {plural(l.count, "full plan")}. <Small n={l.count} /> Middle one {ms(l.median_ms)}; 9 in 10 within {ms(l.p90_ms)}.
        </Figure>
      )}
    </Metric>
  );
}

function Cost({ c }) {
  const priced = c.money && c.money.per_trip != null;
  return (
    <Metric number={10} name="Cost per successful trip" source="Your use" href="#ai/cost">
      {!c.trips ? <Nothing>No trip has reached a plan in these records.</Nothing> : (
        <Figure value={priced ? money(c.money.currency, c.money.per_trip) : `${count(c.tokens_per_trip)} tokens`}>
          {priced ? `At your prices: ${count(c.tokens_per_trip)} AI tokens and ` : "AI tokens and "}
          {count(c.credits_per_trip)} live-price credits per trip, over {plural(c.trips, "trip")}. <Small n={c.trips} />
          {priced ? (c.money.partial ? " PARTIAL: some models have no price." : " Not a bill.") : ` Money: not worked out (${c.money_note}).`}
        </Figure>
      )}
    </Metric>
  );
}

const DEFINITIONS = [
  ["Task completion", "New plan requests that ended with a complete plan, out of those that were not stopped on purpose (a question back, a safety block, a refusal, a rate limit). A plan that is missing a transport or hotel price does not count as complete."],
  ["Budget satisfaction", "Each trip’s latest plan: is its total no more than the budget? Part plans are left out."],
  ["Preference matching", "Interests asked for that at least one planned activity matches. Only counts are recorded, never which interests, and nothing for a traveller with saved interests."],
  ["Recall@K and MRR", "Test questions with a known answer in the travel guides. Recall@K: share of questions where a passage that answers is in the first K results. MRR@5: the average of 1 ÷ the place of the first such passage (0 when it is not in the first 5)."],
  ["Answer faithfulness", "The newest finished live AI test with a judge: AI summaries and chat answers in which the judge found nothing unsupported. The judge is also an AI and can be wrong."],
  ["Hallucination rate", "Automatic checks of what an AI returned for your requests that flagged an amount, date, place or other detail not found in the plan or your words. It includes checks of activity ranking, which only look for unknown ids."],
  ["Tool success", "Tool calls that gave an answer, out of all tool calls. “Not possible” (for example no flight for that route) is an answer. Each retry is a call."],
  ["Failure and recovery", "Failure: agent runs that ended with an error or with less than asked. Recovery: of the requests where an agent, tool, AI call or data lookup failed, those that still ended OK with a full result. Requests that ended with a question are left out."],
  ["Average latency", "Average time of new plans that reached “awaiting approval”."],
  ["Cost per successful trip", "AI tokens and live-price credits of all planning and change requests, failed ones too, divided by the trips that reached a plan. Chat and voice are not included. Money is shown only with prices you give."],
];

// One line for the saved planner test. It is a test result, not a real-world accuracy figure, and says so.
function PlannerLine({ p }) {
  if (!p) {
    return <p className="headline">Planner test: <b>Not measured yet</b>. In the backend folder run <code>python -m evaluation.run_evaluation</code>.</p>;
  }
  return (
    <p className="headline">
      Planner test: <b>{count(p.passed)} of {count(p.total)} cases passed ({percent(p.share)})</b>
      {" · "}{count(p.failed)} failed · {p.error > 0 && `${count(p.error)} errors · `}{count(p.not_supported)} not supported
      {p.not_run > 0 && ` · ${count(p.not_run)} not run`}
      <small>Saved test · {day(p.saved)}. Offline, made-up test data: not real-world accuracy.</small>
    </p>
  );
}

export default function Scorecard({ data }) {
  const t = data.tests;
  return (
    <>
      <PlannerLine p={t.planner} />
      <p className="note">
        <b>Your use</b> comes from the {plural(data.requests, "recorded request")} in the chosen period. <b className="tested">Saved test</b> comes from the last test you ran, and the period does not change it. A figure from only a few cases can change a lot.
      </p>
      <h2 className="group">Trip results</h2>
      <ul className="metrics">
        <Completion c={data.completion} />
        <Budget b={data.budget} />
        <Preferences mine={data.preferences} tests={t.preferences} />
      </ul>
      <h2 className="group">Search and AI answers</h2>
      <ul className="metrics">
        <Retrieval search={t.search} />
        <Faithfulness judge={t.judge} />
        <Hallucination h={data.hallucination} />
      </ul>
      <h2 className="group">Reliability, speed and cost</h2>
      <ul className="metrics four">
        <Tools t={data.tools} />
        <Reliability r={data.reliability} />
        <Latency l={data.latency} />
        <Cost c={data.cost} />
      </ul>
      <details className="how">
        <summary>How each number is worked out</summary>
        <dl className="facts">
          {DEFINITIONS.map(([name, text]) => [<dt key={name + "t"}>{name}</dt>, <dd key={name + "d"}>{text}</dd>])}
        </dl>
      </details>
    </>
  );
}
