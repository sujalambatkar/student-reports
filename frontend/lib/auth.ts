export const TOKEN_KEY = "auth_token";
export const ROLE_KEY = "auth_role";
export const EMAIL_KEY = "auth_email";
export const ORG_KEY = "auth_org_id";
export const LAB_KEY = "auth_lab_id";

export const saveAuth = (token: string, role: string, email: string, orgId?: string, labId?: string) => {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(ROLE_KEY, role);
  localStorage.setItem(EMAIL_KEY, email);
  localStorage.setItem(ORG_KEY, orgId || "");
  localStorage.setItem(LAB_KEY, labId || "");
};

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const getRole = () => localStorage.getItem(ROLE_KEY);
export const getEmail = () => localStorage.getItem(EMAIL_KEY);
export const getOrgId = () => localStorage.getItem(ORG_KEY);
export const getLabId = () => localStorage.getItem(LAB_KEY);

export const clearAuth = () => {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(ROLE_KEY);
  localStorage.removeItem(EMAIL_KEY);
  localStorage.removeItem(ORG_KEY);
  localStorage.removeItem(LAB_KEY);
};

export const isLoggedIn = () => !!getToken();
