import { auth } from "@/lib/auth/auth";

type OfficerRole = "officer" | "admin" | "supervisor";

interface Officer {
  id: string;
  name: string | null | undefined;
  email: string | null | undefined;
  role: OfficerRole;
  district: string | null | undefined;
  block: string | null | undefined;
  accessToken: string;
}

/**
 * Returns the current officer session, or null if not authenticated.
 * Use in Server Components and Route Handlers.
 */
export async function getOfficer(): Promise<Officer | null> {
  const session = await auth();
  if (!session?.user) return null;

  const s = session as typeof session & {
    accessToken?: string;
    user: {
      role?: string;
      district?: string | null;
      block?: string | null;
    };
  };

  if (!s.accessToken) return null;

  return {
    id: session.user.id ?? "",
    name: session.user.name,
    email: session.user.email,
    role: (s.user.role ?? "officer") as OfficerRole,
    district: s.user.district,
    block: s.user.block,
    accessToken: s.accessToken,
  };
}

/**
 * Returns the officer, or throws a redirect to /login.
 * Optionally requires a specific role.
 */
export async function requireOfficer(role?: OfficerRole): Promise<Officer> {
  const { redirect } = await import("next/navigation");
  const officer = await getOfficer();
  // next/navigation redirect() throws a NEXT_REDIRECT error, so control
  // never reaches the code below when officer is null.
  if (!officer) redirect("/login");
  const o = officer as Officer;
  if (role && o.role !== role && o.role !== "admin") {
    redirect("/home");
  }
  return o;
}
