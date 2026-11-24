/**
 * Session state for the SPA. The session itself lives in an HttpOnly cookie the
 * browser script cannot read (QA-SEC-005); the SPA only asks /me who it is.
 */
import { createContext, useContext, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Me } from "@/services/api";

export type Permission =
  | "directory:read"
  | "employee:read:team"
  | "employee:read:all"
  | "compensation:read:all"
  | "audit:read"
  | "system:metrics:read"
  | "experience:use"
  | "workflow:approve"
  | "workflow:read:all"
  | "workflow:admin"
  | "policy:manage"
  | "talent:recommend"
  | "talent:configure"
  | "engagement:report"
  | "engagement:manage";

interface AuthState {
  user: Me | null;
  loading: boolean;
  can: (p: Permission) => boolean;
  setUser: (u: Me | null) => void;
  signOut: () => Promise<void>;
}

const AuthCtx = createContext<AuthState | null>(null);
export const ME_KEY = ["me"] as const;

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: async ({ signal }) => {
      try {
        return await api.me(signal);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
  const user = me.data ?? null;
  const value: AuthState = {
    user,
    loading: me.isPending,
    can: (p) => !!user?.permissions.includes(p),
    setUser: (u) => qc.setQueryData(ME_KEY, u),
    signOut: async () => {
      try {
        await api.logout();
      } finally {
        // Set identity to null on the *existing* query (clear() would detach the
        // observer and briefly keep the stale user), then drop all other cached data.
        qc.setQueryData(ME_KEY, null);
        qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
      }
    },
  };
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(AuthCtx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}

export const roleLabel: Record<string, string> = {
  employee: "Employee",
  manager: "Manager",
  hr_specialist: "HR specialist",
  hr_admin: "HR administrator",
  system_admin: "System administrator",
  auditor: "Auditor",
};
