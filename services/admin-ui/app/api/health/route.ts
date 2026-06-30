import { NextResponse } from "next/server";

/**
 * GET /api/health
 *
 * Kubernetes readinessProbe + livenessProbe target.
 * No authentication required — must be reachable before the session is
 * established. Returns 200 + JSON so both HTTP and JSON health checkers work.
 */
export function GET() {
  return NextResponse.json({ status: "ok" }, { status: 200 });
}
