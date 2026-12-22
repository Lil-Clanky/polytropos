// --- the API client: the plugin's routes under /api/plugins/polytropos/, through Hermes's fetchJSON (it adds the
// session token and the profile)

const API = "/api/plugins/polytropos";

function api(path, init) { return SDK.fetchJSON(API + path, init); }

/** A request with a JSON body; POST sends {} when there is no body. */
function send(method, path, body) {
  return api(path, { method: method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body == null ? {} : body) });
}
function post(path, body) { return send("POST", path, body); }

function message(error) { return (error && (error.message || String(error))) || "Something went wrong"; }

/** The JSON body of a failed request, when it has one. */
function errorBody(error) {
  let body = error && error.body;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = null; } }
  return body && typeof body === "object" ? body : null;
}

/** What went wrong, in the server's words when it sent some (FastAPI's detail), else in the error's own. */
function problem(error) {
  const body = errorBody(error), detail = body && body.detail;
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  return message(error);
}

/** True when the server has no such route: an older plugin_api.py that the dashboard has not restarted into. */
function isMissing(error) {
  return !!error && (error.status === 404 || /\b404\b/.test(String(error.message || "")));
}
