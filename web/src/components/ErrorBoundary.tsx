import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
  /** shown in the fallback; helps locate which surface failed */
  label?: string;
}
interface State {
  error: Error | null;
}

const unloaded = (e: Error | null) => !!e && /dynamically imported module|importing a module script|unable to preload/i.test(e.message);

/** Keeps one screen crashing from taking down the whole app. */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[NC Recon] render error", this.props.label ?? "", error, info);
  }

  timer = 0;
  componentDidMount() {
    window.addEventListener("online", this.reopen);
    // a server that is being updated can be away for a few seconds, with the signal up all along
    this.timer = window.setInterval(this.reopen, 10_000);
  }
  componentWillUnmount() {
    window.removeEventListener("online", this.reopen);
    window.clearInterval(this.timer);
  }

  /** The screen's files never arrived, so trying again needs a fresh page, and
   * only once the server answers: with no signal this page is all there is. */
  reopen = () => {
    if (!unloaded(this.state.error)) return;
    fetch(window.location.pathname, { cache: "no-store" }).then((r) => r.ok && window.location.reload(), () => undefined);
  };

  render() {
    if (unloaded(this.state.error))
      return (
        <div className="mx-auto grid h-full max-w-md place-items-center px-6 text-center">
          <div>
            <p className="text-[15px] font-semibold text-ink">This page could not load</p>
            <p className="mt-1 text-sm text-ink-dim">It opens by itself when there is a signal. Anything you saved is still on this device.</p>
            <button onClick={this.reopen} className="pressable mt-4 min-h-11 rounded-md border border-line-strong px-4 text-sm text-ink">
              Try again
            </button>
          </div>
        </div>
      );
    if (this.state.error) {
      return (
        <div className="mx-auto grid h-full max-w-md place-items-center px-6 text-center">
          <div>
            <div className="section-title mb-2">
              {this.props.label ? `${this.props.label} hit an error` : "Something broke"}
            </div>
            <p className="text-sm text-ink-dim">
              This view failed to render. The rest of the app is still usable, switch
              screens, or reload.
            </p>
            <pre className="mt-3 overflow-x-auto rounded bg-surface-2 px-2.5 py-2 text-left text-2xs text-ink-faint">
              {String(this.state.error.message || this.state.error)}
            </pre>
            <button
              onClick={() => this.setState({ error: null })}
              className="pressable mt-4 rounded-md border border-line px-3 py-1.5 text-xs text-ink-dim hover:border-accent hover:text-ink"
            >
              Try again
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
