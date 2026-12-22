import type { AdminPublicStatus, AdminSession } from "./types";
const API = "/api";
const TOKEN_KEY = "glt_token";

let token: string | null = localStorage.getItem(TOKEN_KEY);

export const getToken = () => token;
export function setToken(value: string | null) {
  token = value;
  if (value) localStorage.setItem(TOKEN_KEY, value);
  else localStorage.removeItem(TOKEN_KEY);
}

// FastAPI returns { detail: string } (our handlers always flatten it to a string)
function errorMessage(data: unknown, fallback: string): string {
  const detail = (data as { detail?: unknown })?.detail;
  // Starlette's generic 404 means the request reached a server without our route:
  // the GLT backend isn't running (or another program is using port 8000).
  if (detail === "Not Found") {
    return "Can't reach the GLT backend. Make sure it is running on http://127.0.0.1:8000 (check http://127.0.0.1:8000/api/health).";
  }
  return typeof detail === "string" && detail ? detail : fallback;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...((options.headers as Record<string, string>) || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(API + path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Something went wrong"));
  return data as T;
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

// XMLHttpRequest (not fetch) so we can report upload progress
export function uploadWithProgress<T>(path: string, form: FormData, onProgress: (pct: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API + path);
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let data: unknown = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON error body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else reject(new Error(errorMessage(data, "Upload failed")));
    };
    xhr.onerror = () => reject(new Error("Network error during upload"));
    xhr.send(form);
  });
}

// Plain <a href> can't send the Authorization header, so fetch the file with the token and save the blob.
export async function downloadFile(path: string, fallbackName: string) {
  const res = await fetch(API + path, { headers: { Authorization: `Bearer ${token}` } });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(errorMessage(data, "Could not download file"));
  }
  const match = (res.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ---------- admin session (completely separate from the customer / advocate sign-in) ----------
const ADMIN_TOKEN_KEY = "glt_admin_token";
// sessionStorage, not localStorage: an admin sign-in ends when the browser tab is closed. The admin key itself is never stored.
let adminToken: string | null = sessionStorage.getItem(ADMIN_TOKEN_KEY);

export const getAdminToken = () => adminToken;
export function setAdminToken(value: string | null) {
  adminToken = value;
  if (value) sessionStorage.setItem(ADMIN_TOKEN_KEY, value);
  else sessionStorage.removeItem(ADMIN_TOKEN_KEY);
}

/** Thrown when the server no longer accepts the admin session (expired, key rotated…): the UI goes back to the sign-in. */
export class AdminAuthError extends Error {}

// Exchange the admin key (typed by the administrator) for a short-lived session token. The user token is NOT sent here.
export async function adminLogin(key: string): Promise<void> {
  const res = await fetch(API + "/admin/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Sign-in failed"));
  setAdminToken((data as { token: string }).token);
}

/** What the sign-in page should offer (public; carries no secrets). */
export async function adminPublicStatus(): Promise<AdminPublicStatus> {
  const res = await fetch(API + "/admin/status");
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Could not reach the server"));
  return data as AdminPublicStatus;
}
async function adminPublic<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Something went wrong"));
  return data as T;
}
/** Creates THE super admin (needs the server's ADMIN_KEY once). */
export const adminSetup = (body: { key: string; name: string; email: string; password: string }) => adminPublic<{ message: string }>("/admin/setup", body);
/** Email + password (+ authenticator code). Returns `{needs_code:true}` until the code is supplied, then stores the session token. */
export async function adminAccountLogin(email: string, password: string, code?: string): Promise<AdminSession | { needs_code: true }> {
  const data = await adminPublic<AdminSession | { needs_code: true }>("/admin/auth/login", { email, password, code: code || undefined });
  if ("token" in data) setAdminToken(data.token);
  return data;
}
/** Forgotten admin password: e-mail a one-time link; check it; set the new password. None of these needs (or gives) a session. */
export const adminForgot = (email: string) => adminPublic<{ expires_in_minutes: number; message: string }>("/admin/auth/forgot-password", { email });
export async function adminResetCheck(token: string): Promise<{ status: "valid" | "expired" | "invalid" | "used"; message: string; minutes_left?: number }> {
  const res = await fetch(API + `/admin/auth/reset-password/check?token=${encodeURIComponent(token)}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Could not reach the server"));
  return data;
}
export const adminReset = (token: string, password: string) => adminPublic<{ message: string }>("/admin/auth/reset-password", { token, password });
/** Calls that return a fresh session token (password change, authenticator confirmed): keep it. */
export async function adminSessionApi(path: string, body?: unknown): Promise<AdminSession> {
  const data = await adminApi<AdminSession>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
  setAdminToken(data.token);
  return data;
}

async function adminFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = { ...((options.headers as Record<string, string>) || {}), Authorization: `Bearer ${adminToken}` };
  if (options.body) headers["Content-Type"] = "application/json";
  const res = await fetch(API + path, { ...options, headers });
  if (res.status === 401) {
    setAdminToken(null);
    const data = await res.json().catch(() => ({}));
    throw new AdminAuthError(errorMessage(data, "Your admin session has expired. Please sign in again."));
  }
  return res;
}

export async function adminApi<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await adminFetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Something went wrong"));
  return data as T;
}

// A plain link can't send the Authorization header, so fetch the (sensitive) document with the admin token and show the blob.
export async function openAdminDocument(path: string): Promise<void> {
  const popup = window.open("", "_blank"); // opened inside the click so the browser doesn't block it
  if (popup) popup.opener = null;
  try {
    const res = await adminFetch(path);
    if (!res.ok) throw new Error(errorMessage(await res.json().catch(() => ({})), "Could not open the document"));
    const url = URL.createObjectURL(await res.blob());
    if (popup) popup.location.href = url;
    else { const a = document.createElement("a"); a.href = url; a.download = "document"; document.body.appendChild(a); a.click(); a.remove(); }
    window.setTimeout(() => URL.revokeObjectURL(url), 5 * 60 * 1000);
  } catch (err) {
    popup?.close();
    throw err;
  }
}
