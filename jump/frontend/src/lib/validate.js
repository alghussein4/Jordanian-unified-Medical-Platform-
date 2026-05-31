// Field validators shared across forms (Round 3).
// All return a string error message or null.

// Loading-only fallback for the clinical-note body limit. The backend is the
// single source of truth: the real value is served from GET /api/v1/config/
// (see fetchClientConfig in lib/api.js) and the editor reads it at runtime.
// This constant is only shown for the brief moment before that fetch resolves,
// so it does NOT need to stay in lockstep with the serializer.
export const CLINICAL_NOTE_BODY_MAX_LENGTH_FALLBACK = 20_000;

const RX_NID       = /^\d{10}$/;
const RX_EN_NAME   = /^[A-Za-z\s\-']+$/;
const RX_AR_NAME   = /^[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\s]+$/;
const RX_AR_CHAR   = /^[\u0600-\u06FF\u0750-\u077F]$/;
const RX_EMAIL     = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateNationalId(value) {
  if (!value) return "National ID is required";
  if (!RX_NID.test(String(value))) return "National ID must be exactly 10 digits";
  return null;
}

export function validateEnglishName(value) {
  if (!value || !value.trim()) return "Name is required";
  if (!RX_EN_NAME.test(value.trim()))
    return "English name must contain only English letters";
  return null;
}

export function validateArabicName(value) {
  if (!value || !value.trim()) return "Arabic name is required";
  if (!RX_AR_NAME.test(value.trim()))
    return "Arabic name must contain only Arabic characters";
  return null;
}

export function validateDob(value) {
  if (!value) return "Date of birth is required";
  const d = new Date(value);
  if (isNaN(d.getTime())) return "Invalid date";
  if (d > new Date()) return "Date of birth cannot be in the future";
  if (d.getFullYear() < 1900) return "Invalid year";
  return null;
}

export function validateDate(value, label = "Date") {
  if (!value) return `${label} is required`;
  const d = new Date(value);
  if (isNaN(d.getTime())) return `${label} is invalid`;
  return null;
}

export function validateOrgans(list) {
  if (!list || list.length === 0) return "At least one organ must be selected";
  return null;
}

export function validateEmail(value) {
  if (!value) return "Email is required";
  if (!RX_EMAIL.test(String(value).trim())) return "Invalid email";
  return null;
}

// ── onKeyDown handlers — block wrong characters at the keyboard ────
const NAV_KEYS = ["Backspace", "Delete", "Tab", "ArrowLeft", "ArrowRight",
                  "ArrowUp", "ArrowDown", "Home", "End", "Enter", "Escape"];

export function nidKeyDown(e) {
  if (e.ctrlKey || e.metaKey) return;
  if (NAV_KEYS.includes(e.key)) return;
  if (!/^\d$/.test(e.key)) e.preventDefault();
}

export function enNameKeyDown(e) {
  if (e.ctrlKey || e.metaKey) return;
  if (NAV_KEYS.includes(e.key)) return;
  const allowed = [" ", "-", "'"];
  if (!allowed.includes(e.key) && !/^[A-Za-z]$/.test(e.key)) e.preventDefault();
}

export function arNameKeyDown(e) {
  if (e.ctrlKey || e.metaKey) return;
  if (NAV_KEYS.includes(e.key)) return;
  if (e.key !== " " && !RX_AR_CHAR.test(e.key)) e.preventDefault();
}

// Date inputs: allow navigation, copy/paste, and clearing — block free typing.
export function dateKeyDown(e) {
  if (e.ctrlKey || e.metaKey) return;
  if (NAV_KEYS.includes(e.key)) return;
  e.preventDefault();
}

export const todayISO = () => new Date().toISOString().split("T")[0];
