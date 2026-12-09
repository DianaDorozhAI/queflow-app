import { useState } from "react";
import type { BranchRuleReview as Review, GitHubBranch, ReportRuleFinding } from "../lib/api";
import { gitHubCopy } from "../lib/gitHubCopy";
import { useLang } from "../lib/i18n";

type Copy = (typeof gitHubCopy)[keyof typeof gitHubCopy]["rules"];

function Finding({ finding, copy, locale, repoUrl, head, showStatus, onOpenTask }: {
  finding: ReportRuleFinding;
  copy: Copy;
  locale: string;
  repoUrl: string;
  head: string;
  showStatus: boolean;
  onOpenTask?: (id: string) => void;
}) {
  const { rule } = finding;
  const sourceTask = rule.source_task_id;
  const path = rule.check.path.split("/").map(encodeURIComponent).join("/");
  const codeUrl = `${repoUrl}/blob/${head}/${path}${finding.line ? "#L" + finding.line : ""}`;
  const time = finding.occurred_at_utc ? new Date(finding.occurred_at_utc) : null;
  const timeAt = (timeZone: string) => new Intl.DateTimeFormat(locale, {
    hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone,
  }).format(time!);
  const day = (date: string) => new Intl.DateTimeFormat(locale, {
    day: "numeric", month: "long", timeZone: "UTC",
  }).format(new Date(date));

  return <li className="qf-rule-finding space-y-2 pt-2.5">
    <div className="flex flex-wrap items-baseline justify-between gap-1">
      <p className="qf-rule-meta text-xs font-medium">{copy.applied}</p>
      {showStatus && <span className="text-xs font-medium" data-rule-status={finding.status}>
        {copy.status[finding.status]}
      </span>}
    </div>
    <p className="whitespace-pre-wrap break-words font-medium">{rule.text}</p>
    {time && finding.expected_date && finding.actual_date ? (
      <>
        <p className="qf-rule-meta text-xs">
          {copy.event} <time dateTime={finding.occurred_at_utc!}>{timeAt("UTC")} UTC</time>
          {" → "}<time dateTime={finding.restaurant_time ?? undefined}>
            {timeAt(rule.check.timezone)} {rule.check.timezone}
          </time>
        </p>
        <dl className="qf-rule-evidence">
          <div>
            <dt>{copy.expected}</dt>
            <dd>{day(finding.expected_date)}</dd>
          </div>
          <div data-rule-status={finding.status}>
            <dt>{copy.actual}</dt>
            <dd>{day(finding.actual_date)}</dd>
          </div>
        </dl>
      </>
    ) : <p className="qf-rule-meta text-xs">{copy.noEvidence}</p>}
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
      {sourceTask && onOpenTask && <button type="button" className="qf-context-link"
        onClick={() => onOpenTask(sourceTask)}>{copy.sourceTask}</button>}
      {rule.source_url && <a className="qf-context-link" href={rule.source_url}
        target="_blank" rel="noreferrer">{copy.sourceLink}</a>}
      {finding.line ? <a className="qf-context-link break-all font-mono" href={codeUrl}
        target="_blank" rel="noreferrer">{rule.check.path}:{finding.line}</a> :
        <code className="qf-rule-meta break-all">{rule.check.path}</code>}
    </div>
  </li>;
}

export function BranchRuleReview({ review, repoUrl, onOpenTask, showStatus = true }: {
  review: Review;
  repoUrl: string;
  onOpenTask?: (id: string) => void;
  showStatus?: boolean;
}) {
  const { lang } = useLang();
  const copy = gitHubCopy[lang].rules;
  return <section aria-label={copy.title} className="qf-rule-review space-y-3">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div>
        <h4 className="font-semibold">{copy.title}</h4>
        <p className="qf-rule-meta mt-1 text-xs">
          {review.author && <>{copy.author} @{review.author} · </>}
          <a className="qf-context-link font-mono" href={`${repoUrl}/commit/${review.head}`}
            target="_blank" rel="noreferrer">{review.head.slice(0, 7)}</a>
        </p>
      </div>
      {showStatus && <span className="qf-rule-pill" data-rule-status={review.status}>
        {copy.status[review.status]}
      </span>}
    </div>
    {review.findings.length > 0 ? <ul className="space-y-3">
      {review.findings.map((finding) => <Finding key={finding.rule.id} finding={finding} copy={copy}
        locale={lang === "ru" ? "ru-RU" : "en-GB"} repoUrl={repoUrl} head={review.head}
        showStatus={review.findings.length > 1 || review.status !== finding.status}
        onOpenTask={onOpenTask} />)}
    </ul> : <p className="qf-rule-meta text-xs">
      {review.status === "not_applicable" ? copy.noMatches : copy.noEvidence}
    </p>}
  </section>;
}

export function TaskBranchReviews({ branch, repoUrl, onOpenTask }: {
  branch: GitHubBranch;
  repoUrl: string;
  onOpenTask?: (id: string) => void;
}) {
  const { lang } = useLang();
  const copy = gitHubCopy[lang].rules;
  const [selectedId, setSelectedId] = useState<string>();
  const history = branch.rule_deliveries ?? [];
  const manual = branch.rule_review;
  const latest = history[0];
  const manualIsNewer = manual && latest?.review && manual.checked_at > latest.review.checked_at;
  const selected = selectedId === "manual" ? undefined :
    history.find(({ id }) => id === selectedId) ?? (manualIsNewer ? undefined : latest);
  const review = selected ? selected.review : branch.rule_review;
  if (!selected && !review) return null;

  return <div className="qf-branch-verification space-y-3">
    {history.length > 0 && <fieldset className="qf-check-history">
      <legend>{copy.history}</legend>
      <ul className="space-y-1">
        {manual && <li><button type="button" className="qf-check-run" aria-pressed={!selected}
          onClick={() => setSelectedId("manual")}>
          <span>{copy.manual} <code>{manual.head.slice(0, 7)}</code></span>
          <span className="qf-rule-pill" data-rule-status={manual.status}>{copy.status[manual.status]}</span>
        </button></li>}
        {history.map((entry) => <li key={entry.id}>
          <button type="button" className="qf-check-run" aria-pressed={selected?.id === entry.id}
            onClick={() => setSelectedId(entry.id)}>
            <span>{copy.events[entry.action]} <code>{entry.head.slice(0, 7)}</code></span>
            <span className="qf-rule-pill" data-rule-status={entry.review?.status}>
              {entry.review ? copy.status[entry.review.status] : copy.queue[entry.state]}
            </span>
          </button>
        </li>)}
      </ul>
    </fieldset>}
    {review ? <BranchRuleReview review={review} repoUrl={repoUrl} onOpenTask={onOpenTask}
      showStatus={history.length === 0} />
      : selected && <p role="status" className="text-sm">{copy.queue[selected.state]}</p>}
  </div>;
}
