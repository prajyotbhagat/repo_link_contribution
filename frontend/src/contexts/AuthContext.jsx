import { useEffect, useState } from 'react';
import { getMe, login as apiLogin, register as apiRegister, logout as apiLogout } from '../api';
import { AuthContext } from './context';

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = loading

  useEffect(() => {
    getMe().then((data) => setUser(data?.user ?? null));
    const handleExpired = () => setUser(null);
    window.addEventListener('reporadar:auth-expired', handleExpired);
    return () => window.removeEventListener('reporadar:auth-expired', handleExpired);
  }, []);

  const login = async (email, password) => {
    const u = await apiLogin(email, password);
    setUser(u);
    return u;
  };

  const register = async (email, password) => {
    const u = await apiRegister(email, password);
    setUser(u);
    return u;
  };

  const logout = async () => {
    await apiLogout();
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, login, register, logout, loading: user === undefined }}>
      {children}
    </AuthContext.Provider>
  );
}
