import { logoutUser } from "./api";

// The session itself is an httpOnly cookie set by the server: JavaScript never sees the token.
// These values are only display/routing hints (which pages to show); the server enforces every permission.
export const ROLE_KEY = "auth_role";
export const EMAIL_KEY = "auth_email";
export const ORG_KEY = "auth_org_id";
export const LAB_KEY = "auth_lab_id";
const LEGACY_TOKEN_KEY = "auth_token"; // tokens used to be kept in localStorage; remove any left behind

export const saveAuth = (role: string, email: string, orgId?: string, labId?: string) => {
  localStorage.removeItem(LEGACY_TOKEN_KEY);
  localStorage.setItem(ROLE_KEY, role);
  localStorage.setItem(EMAIL_KEY, email);
  localStorage.setItem(ORG_KEY, orgId || "");
  localStorage.setItem(LAB_KEY, labId || "");
};

export const getRole = () => localStorage.getItem(ROLE_KEY);
export const getEmail = () => localStorage.getItem(EMAIL_KEY);
export const getOrgId = () => localStorage.getItem(ORG_KEY);
export const getLabId = () => localStorage.getItem(LAB_KEY);

export const clearAuth = () => {
  localStorage.removeItem(LEGACY_TOKEN_KEY);
  localStorage.removeItem(ROLE_KEY);
  localStorage.removeItem(EMAIL_KEY);
  localStorage.removeItem(ORG_KEY);
  localStorage.removeItem(LAB_KEY);
};

// Hint only: whether the session is still valid is decided by the server (withAuth checks /auth/me).
export const isLoggedIn = () => !!getRole();

// Ends the session on the server (expires the cookie), then forgets the hints even if that call fails.
export const logout = async () => {
  try {
    await logoutUser();
  } catch {
    /* offline or already expired: nothing more to do */
  } finally {
    clearAuth();
  }
};
