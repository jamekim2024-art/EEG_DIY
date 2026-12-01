import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { children: ReactNode; resetKey?: string; title?: string };
type State = { error: Error | null };

/**
 * Catches render errors in a page so one broken chart doesn't blank the whole app.
 * `resetKey` (e.g. the route path) clears the error when the user navigates away.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI error:", error, info.componentStack);
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="error-boundary" role="alert">
        <h2>{this.props.title ?? "This page hit an error"}</h2>
        <p className="muted">
          The rest of the app is still running — acquisition and recordings on the backend are not affected.
        </p>
        <pre className="error-detail">{this.state.error.message}</pre>
        <div className="btn-row">
          <button type="button" className="btn primary" onClick={() => this.setState({ error: null })}>
            Try again
          </button>
          <button type="button" className="btn ghost" onClick={() => window.location.reload()}>
            Reload page
          </button>
        </div>
      </div>
    );
  }
}
