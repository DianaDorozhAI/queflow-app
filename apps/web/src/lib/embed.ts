// Embed support — lets another product (e.g. RIQ's "CRM" section) host QueviFlow
// inside an <iframe> with no second login and no QueviFlow chrome.
//
// The host renders `<iframe src=".../crm?embed=1&qf_token=<JWT>">`. The token is
// a normal QueviFlow access token the host already obtained (e.g. its backend logs
// in once against a service workspace and proxies it). We store it as the session
// token and strip it from the URL so it doesn't linger in history. `?embed=1`
// tells pages to hide their own top nav (the host provides the outer shell).
//
// Prod hardening (later, not needed for the local proof): mint a short-lived,
// embed-scoped token instead of a full login JWT, pass it via postMessage rather
// than the query string, and restrict framing with a CSP `frame-ancestors`
// header on the web server.
import { setToken } from "./api";

const _params = new URLSearchParams(window.location.search);
const _embedded = _params.get("embed") === "1";

/** True when running inside a host iframe (`?embed=1`) — hide own nav/header. */
export function isEmbedded(): boolean {
  return _embedded;
}

/**
 * If the host passed `?qf_token=`, adopt it as the session token and strip it
 * from the URL. Call once at bootstrap, before anything reads the token.
 * Returns true if a token was consumed.
 */
export function consumeUrlToken(): boolean {
  const token = _params.get("qf_token");
  if (!token) return false;
  setToken(token);
  // Opened from the RIQ host (a Russian product) via SSO → force the UI to
  // Russian, overriding any stale locale in localStorage. Runs before the
  // LanguageProvider reads it (main.tsx calls this first). Key mirrors i18n's.
  try {
    localStorage.setItem("queflow_lang", "ru");
  } catch {
    /* localStorage unavailable — ignore */
  }
  _params.delete("qf_token");
  const qs = _params.toString();
  window.history.replaceState(
    {},
    "",
    window.location.pathname + (qs ? `?${qs}` : "") + window.location.hash,
  );
  return true;
}
