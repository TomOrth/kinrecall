import type { ExtractionIssue } from "../api";

type Props = {
  issues: ExtractionIssue[];
  title: string;
  testId: string;
};

/**
 * What extraction could not prove, in the counselor's language first.
 *
 * The code is kept, quietly, because it is what a bug report needs. The
 * sentence leads, because the sentence is what a counselor can act on.
 */
export function IssueList({ issues, title, testId }: Props) {
  return (
    <div className="issues" data-testid={testId}>
      <p className="issues__title">{title}</p>
      <ul>
        {issues.map((issue, index) => (
          <li key={`${issue.recordId}-${issue.code}-${issue.field ?? ""}-${index}`}>
            <strong>{issue.recordId}</strong> · {issue.detail}
            <code className="issues__code">{issue.code}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}
