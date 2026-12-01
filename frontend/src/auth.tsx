import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, api, post, refreshSession, setToken } from "./api";

export interface Me { username: string; role: string }
interface AuthCtx {
  user: Me | null;
  ready: boolean;
  signIn: (mode: "login" | "register", username: string, password: string, otp?: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    (async () => {
      if (await refreshSession()) {
        try { const me = await api("/auth/me"); setUser({ username: me.username, role: me.role }); } catch { /* signed out */ }
      }
      setReady(true);
    })();
  }, []);

  const signIn = useCallback<AuthCtx["signIn"]>(async (mode, username, password, otp) => {
    const t = await post(`/auth/${mode}`, { username, password, otp: otp || undefined });
    setToken(t.access_token);
    setUser({ username: t.username, role: t.role });
  }, []);

  const signOut = useCallback(async () => {
    try { await post("/auth/logout"); } catch (e) { if (!(e instanceof ApiError)) throw e; }
    setToken(null);
    setUser(null);
  }, []);

  return <Ctx.Provider value={{ user, ready, signIn, signOut }}>{children}</Ctx.Provider>;
}
