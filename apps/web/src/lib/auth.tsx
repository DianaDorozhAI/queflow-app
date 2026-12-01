import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { auth, clearToken, getToken, setToken, type MemberMe } from "./api";

interface AuthCtx {
  member: MemberMe | null;
  /** true while the initial /me check is running */
  loading: boolean;
  login: (token: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [member, setMember] = useState<MemberMe | null>(null);
  const [loading, setLoading] = useState<boolean>(!!getToken());

  // On mount: if we already have a stored token, verify it.
  useEffect(() => {
    if (!getToken()) return;
    auth
      .me()
      .then(setMember)
      .catch(() => {
        clearToken();
        setMember(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (token: string) => {
    setToken(token);
    const me = await auth.me();
    setMember(me);
  }, []);

  const logout = useCallback(() => {
    clearToken();
    setMember(null);
  }, []);

  return (
    <AuthContext.Provider value={{ member, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthCtx {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
