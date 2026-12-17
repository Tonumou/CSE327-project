// All calls to the FastAPI backend live in this file
import type {
  AbandonedStatus,
  AppNotification,
  AuthResponse,
  BookingTicket,
  EvStatus,
  GoogleConfig,
  Log,
  NewReservation,
  NewWaitlistEntry,
  PenaltyStatus,
  Reservation,
  Slot,
  SlotType,
  Status,
  User,
  WaitlistStatus,
} from "./types";

export const API_URL = "http://localhost:8000";

// ---------- login token (kept in the browser so a reload stays logged in) ----------

const TOKEN_KEY = "smart-parking-token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage blocked (private window): the login just won't survive a reload
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`); // proves who is logged in
  const res = await fetch(API_URL + path, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail[0]?.msg : body.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

export const getStatus = () => request<Status>("/api/status");
export const getSlots = () => request<Slot[]>("/api/slots");
export const getLogs = (limit = 15) => request<Log[]>(`/api/logs?limit=${limit}`);

// ---------- user accounts ----------

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const registerUser = (full_name: string, email: string, password: string) =>
  request<AuthResponse>("/api/auth/register", post({ full_name, email, password }));

export const loginUser = (email: string, password: string) =>
  request<AuthResponse>("/api/auth/login", post({ email, password }));

export const getMe = () => request<User>("/api/auth/me");

// Feature 5: Google sign-in. The credential is the ID token Google gave the browser.
export const getGoogleConfig = () => request<GoogleConfig>("/api/auth/google/config");

export const googleLogin = (credential: string) =>
  request<AuthResponse & { created: boolean }>("/api/auth/google", post({ credential }));

export const logoutUser = () => request("/api/auth/logout", { method: "POST" });

export const updateProfile = (full_name: string) =>
  request<User>("/api/auth/me", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name }),
  });

export const changePassword = (current_password: string, new_password: string) =>
  request<{ message: string }>("/api/auth/password", post({ current_password, new_password }));

export const addSlot = (slot: Omit<Slot, "id" | "status" | "updated_at">) =>
  request<{ id: number }>("/api/slots", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(slot),
  });

export const deleteSlot = (id: number) =>
  request(`/api/slots/${id}`, { method: "DELETE" });

export const deleteAllSlots = () => request("/api/slots", { method: "DELETE" });

// what the AI found when it searched the picture for parking spaces
export interface AutoResult {
  cars: number;
  slots: number;
  free: number;
  error?: string;
}

export const autoSlots = () => request<AutoResult>("/api/slots/auto", { method: "POST" });

export const setSource = (source: string) =>
  request("/api/source", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source }),
  });

export const uploadSource = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return request<Partial<AutoResult>>("/api/source/upload", { method: "POST", body: form });
};

// "t" changes every call so the browser never shows a cached picture
export const frameUrl = (annotated: boolean) =>
  `${API_URL}/api/frame?annotated=${annotated}&t=${Date.now()}`;

// ---------- Feature 3: reservations (Tamanna Akter Mou) ----------

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const createReservation = (data: NewReservation) =>
  request<BookingTicket>("/api/reservations", json(data));

export const getReservation = (id: number) => request<Reservation>(`/api/reservations/${id}`);

export const checkinReservation = (id: number, checkin_pin: string) =>
  request<{ message: string; status: string }>(`/api/reservations/${id}/checkin`, json({ checkin_pin }));

export const cancelReservation = (id: number) =>
  request<{ message: string; status: string }>(`/api/reservations/${id}/cancel`, { method: "POST" });

// the logged-in driver's own bookings (open ones include the check-in PIN)
export const getMyReservations = () => request<Reservation[]>("/api/reservations/mine");

export const checkoutReservation = (id: number) =>
  request<{ message: string; status: string; total_price: number; idle_fee: number }>(`/api/reservations/${id}/checkout`, { method: "POST" });

// ---------- Feature 4: EV chargers ----------

export const getEvChargers = () => request<EvStatus>("/api/ev/chargers");

// Feature 2: slots currently flagged as possibly abandoned (operator only)
export const getAbandonedFlags = () => request<AbandonedStatus>("/api/abandoned/flags");

export const getMyPenalties = () => request<PenaltyStatus>("/api/penalties/me");

export const getMyWaitlist = () => request<WaitlistStatus>("/api/waitlist/me");

export const joinWaitlist = (data: NewWaitlistEntry) =>
  request<WaitlistStatus & { message: string }>("/api/waitlist", json(data));

export const leaveWaitlist = () => request<{ message: string }>("/api/waitlist/leave", { method: "POST" });

export const getNotifications = () => request<AppNotification[]>("/api/notifications");

export const markNotificationsRead = () => request("/api/notifications/read", { method: "POST" });

export const setSlotType = (slotId: number, slot_type: SlotType) =>
  request(`/api/reservations/slots/${slotId}/type`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slot_type }),
  });
