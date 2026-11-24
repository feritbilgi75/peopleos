import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <div className="flex flex-col items-start gap-3 py-16">
      <p className="t-small text-muted">404</p>
      <h1 className="t-title">This page doesn't exist</h1>
      <p className="t-body text-muted measure">The link may be out of date. Use the navigation or press ⌘K to jump to a page.</p>
      <Link to="/" className="t-body text-accent hover:underline">Go to overview</Link>
    </div>
  );
}

export function ForbiddenPage() {
  return (
    <div className="flex flex-col items-start gap-3 py-16">
      <p className="t-small text-muted">403</p>
      <h1 className="t-title">Your role doesn't include this page</h1>
      <p className="t-body text-muted measure">Access is set by your role. If you need it for your work, ask an HR administrator to review your access.</p>
      <Link to="/" className="t-body text-accent hover:underline">Go to overview</Link>
    </div>
  );
}
