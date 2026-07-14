import { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import { api } from '@/lib/api';
import type { User } from '@/types';

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  login: (employeeId: string, password: string) => Promise<{ success: boolean; message?: string | null }>;
  signup: (data: {
    full_name: string;
    employee_id: string;
    email: string;
    department?: string | null;
    designation?: string | null;
  }) => Promise<{ success: boolean; message?: string | null }>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Helper to decode JWT (simple base64 decoding)
function decodeJWT(token: string): User | null {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    return {
      user_id: payload.user_id,
      full_name: payload.full_name,
      employee_id: payload.employee_id,
      email: payload.email || '',
      department: payload.department || null,
      designation: payload.designation || null,
      created_at: payload.created_at || new Date().toISOString(),
    };
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    // Check if token exists on initial load
    const token = api.getAuthToken();
    if (token) {
      const decodedUser = decodeJWT(token);
      if (decodedUser) {
        setUser(decodedUser);
      }
    }
    setIsLoading(false);
  }, []);

  const login = async (employeeId: string, password: string) => {
    try {
      const response = await api.login({ employee_id: employeeId, password });
      if (response.success && response.token && response.user) {
        api.setAuthToken(response.token);
        setUser(response.user);
        return { success: true };
      } else {
        return { success: false, message: response.message || 'Login failed' };
      }
    } catch (error) {
      return { success: false, message: error instanceof Error ? error.message : 'An error occurred' };
    }
  };

  const signup = async (data: {
    full_name: string;
    employee_id: string;
    email: string;
    department?: string | null;
    designation?: string | null;
  }) => {
    try {
      const response = await api.signup(data);
      if (response.success) {
        return { success: true, message: response.message };
      } else {
        return { success: false, message: response.message || 'Signup failed' };
      }
    } catch (error) {
      return { success: false, message: error instanceof Error ? error.message : 'An error occurred' };
    }
  };

  const logout = () => {
    api.removeAuthToken();
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, isLoading, login, signup, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
