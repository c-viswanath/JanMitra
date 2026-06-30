import { type ServiceName, getServiceUrl } from "@/lib/api/client";
import { auth } from "@/lib/auth/auth";
import { type NextRequest, NextResponse } from "next/server";

// BFF proxy: /api/proxy/<service>/<...rest> → backend service URL + rest
// Attaches Authorization: Bearer <token> from session.

// Allow long-running upstreams (the local OSS LLM voice turn can take minutes).
export const maxDuration = 300;

const SERVICE_PREFIXES: Record<string, ServiceName> = {
  orchestrator: "orchestrator",
  grievance: "grievance",
  audit: "audit",
  auth: "auth",
  "asr-tts": "asr-tts",
  voice: "voice",
  "social-registry": "social-registry",
  scheme: "scheme",
};

async function proxyRequest(req: NextRequest, pathSegments: string[]): Promise<NextResponse> {
  const [servicePrefix, ...rest] = pathSegments;

  const serviceName = SERVICE_PREFIXES[servicePrefix];
  if (!serviceName) {
    return NextResponse.json({ error: `Unknown service: ${servicePrefix}` }, { status: 404 });
  }

  const session = await auth();
  const s = session as typeof session & { accessToken?: string };
  const token = s?.accessToken;

  const backendPath = `/${rest.join("/")}`;
  const url = new URL(req.url);
  const backendUrl = `${getServiceUrl(serviceName)}${backendPath}${url.search}`;

  const headers: HeadersInit = {};
  const upstreamContentType = req.headers.get("Content-Type");
  if (upstreamContentType) {
    // Preserve the original Content-Type verbatim — including the
    // `; boundary=...` parameter on multipart/form-data uploads.
    headers["Content-Type"] = upstreamContentType;
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  // Forward the body for mutation methods as raw bytes. NEVER `await req.text()`
  // here — that runs a UTF-8 decoder over the body, replacing every invalid
  // byte with U+FFFD (`EF BF BD`) and silently corrupting any binary upload
  // (audio, image, PDF, multipart with binary parts). Use arrayBuffer so the
  // body is forwarded byte-for-byte and the multipart boundary keeps matching.
  let body: BodyInit | undefined;
  if (["POST", "PUT", "PATCH", "DELETE"].includes(req.method)) {
    body = await req.arrayBuffer();
  }

  try {
    const upstream = await fetch(backendUrl, {
      method: req.method,
      headers,
      body,
    });

    const responseHeaders = new Headers();
    const ct = upstream.headers.get("content-type");
    if (ct) responseHeaders.set("content-type", ct);
    const cd = upstream.headers.get("content-disposition");
    if (cd) responseHeaders.set("content-disposition", cd);

    // Stream the response body straight through. This is correct for SSE,
    // JSON, text, and any binary content-type (audio/wav from /synthesize,
    // image/png, application/pdf, ...). Avoids the symmetric UTF-8-decode
    // bug that `await upstream.text()` would introduce for binary downloads.
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : "Unknown error";
    return NextResponse.json({ error: msg }, { status: 502 });
  }
}

export async function GET(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyRequest(req, path);
}

export async function POST(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyRequest(req, path);
}

export async function PATCH(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyRequest(req, path);
}

export async function DELETE(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyRequest(req, path);
}

export async function PUT(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxyRequest(req, path);
}
