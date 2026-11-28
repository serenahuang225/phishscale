import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getApiKey, setApiKey } from "./api/client";
import { api } from "./api/endpoints";
import type { Me } from "./api/types";

interface AuthState {
  me: Me | null;
  status: "checking" | "signed_out" | "signed_in";
  isAdmin: boolean;
  signIn: (key: string, remember: boolean) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [status, setStatus] = useState<AuthState["status"]>(getApiKey() ? "checking" : "signed_out");

  useEffect(() => {
    if (!getApiKey()) return;
    api
      .me()
      .then((value) => {
        setMe(value);
        setStatus("signed_in");
      })
      .catch(() => {
        setApiKey(null, false);
        setStatus("signed_out");
      });
  }, []);

  const signIn = useCallback(async (key: string, remember: boolean) => {
    setApiKey(key.trim(), remember);
    try {
      const value = await api.me();
      setMe(value);
      setStatus("signed_in");
    } catch (err) {
      setApiKey(null, false);
      throw err;
    }
  }, []);

  const signOut = useCallback(() => {
    setApiKey(null, false);
    setMe(null);
    setStatus("signed_out");
  }, []);

  const value = useMemo<AuthState>(
    () => ({ me, status, isAdmin: me?.role === "admin", signIn, signOut }),
    [me, status, signIn, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
