import NextAuth from "next-auth";
import type { NextAuthConfig } from "next-auth";
import CredentialsProvider from "next-auth/providers/credentials";

// Auth.js v5 configuration.
// Two-step: email → OTP → JWT.
// The JWT carries {officer_id, role, district, block} from the auth service.
//
// A second "demo" provider is registered when NEXT_PUBLIC_DEMO_MODE=1.
// It calls /auth/login/demo (OTP-bypass) on the auth service.
// The auth service itself gates this on JANMITRA_AUTH_DEMO_MODE=1.

// NOTE: do NOT name this AUTH_URL — that is a NextAuth-reserved env var that
// sets NextAuth's own canonical base URL. Use AUTH_SERVICE_URL for the backend.
const AUTH_URL = process.env.AUTH_SERVICE_URL ?? "http://localhost:8010";

type AuthServiceResponse = {
  access_token: string;
  officer: {
    officer_id: string;
    name: string;
    email: string;
    role: string;
    district: string | null;
    block: string | null;
  };
};

function _mapResponse(data: AuthServiceResponse) {
  return {
    id: data.officer.officer_id,
    name: data.officer.name,
    email: data.officer.email,
    accessToken: data.access_token,
    role: data.officer.role,
    district: data.officer.district,
    block: data.officer.block,
  };
}

const authConfig: NextAuthConfig = {
  providers: [
    CredentialsProvider({
      id: "credentials",
      name: "OTP",
      credentials: {
        email: { label: "Email", type: "email" },
        code: { label: "One-time code", type: "text" },
      },
      async authorize(credentials) {
        if (!credentials?.email || !credentials?.code) return null;

        try {
          const res = await fetch(`${AUTH_URL}/auth/login/verify`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              email: credentials.email,
              code: credentials.code,
            }),
          });

          if (!res.ok) return null;

          const data = (await res.json()) as AuthServiceResponse;
          return _mapResponse(data);
        } catch {
          return null;
        }
      },
    }),
    CredentialsProvider({
      id: "demo",
      name: "Demo",
      credentials: {
        email: { label: "Email", type: "email" },
      },
      async authorize(credentials) {
        if (!credentials?.email) return null;
        // Only active when NEXT_PUBLIC_DEMO_MODE=1 on the client and
        // JANMITRA_AUTH_DEMO_MODE=1 on the auth service.
        if (process.env.NEXT_PUBLIC_DEMO_MODE !== "1") return null;

        try {
          const res = await fetch(`${AUTH_URL}/auth/login/demo`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email: credentials.email }),
          });

          if (!res.ok) return null;

          const data = (await res.json()) as AuthServiceResponse;
          return _mapResponse(data);
        } catch {
          return null;
        }
      },
    }),
  ],

  callbacks: {
    async jwt({ token, user }) {
      if (user) {
        // Persist extra claims on first sign-in
        const u = user as typeof user & {
          accessToken?: string;
          role?: string;
          district?: string | null;
          block?: string | null;
        };
        token.accessToken = u.accessToken;
        token.role = u.role;
        token.district = u.district;
        token.block = u.block;
      }
      return token;
    },
    async session({ session, token }) {
      const s = session as typeof session & {
        accessToken?: string;
        user: {
          role?: string;
          district?: string | null;
          block?: string | null;
        };
      };
      s.accessToken = token.accessToken as string | undefined;
      s.user.role = token.role as string | undefined;
      s.user.district = token.district as string | null | undefined;
      s.user.block = token.block as string | null | undefined;
      return s;
    },
  },

  pages: {
    signIn: "/login",
    error: "/login",
  },

  session: {
    strategy: "jwt",
    maxAge: 24 * 60 * 60, // 24 hours
  },

  secret: process.env.NEXTAUTH_SECRET,
};

export const { handlers, auth, signIn, signOut } = NextAuth(authConfig);
