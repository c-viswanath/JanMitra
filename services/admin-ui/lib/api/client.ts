/**
 * Typed fetch wrapper for calling backend services via the BFF proxy.
 *
 * On the server side (Server Components, Route Handlers), call with getServerToken().
 * On the client side, calls go through the /api/proxy BFF which attaches the token.
 */

const SERVICE_URLS = {
  orchestrator: process.env.ORCHESTRATOR_URL ?? "http://localhost:8000",
  grievance: process.env.GRIEVANCE_URL ?? "http://localhost:8003",
  audit: process.env.AUDIT_URL ?? "http://localhost:8007",
  auth: process.env.AUTH_SERVICE_URL ?? "http://localhost:8010",
  "asr-tts": process.env.ASR_TTS_URL ?? "http://localhost:8008",
  voice: process.env.VOICE_GW_URL ?? "http://localhost:8009",
  "social-registry": process.env.SOCIAL_REGISTRY_URL ?? "http://localhost:8001",
  scheme: process.env.SCHEME_URL ?? "http://localhost:8002",
} as const;

export type ServiceName = keyof typeof SERVICE_URLS;

export function getServiceUrl(service: ServiceName): string {
  return SERVICE_URLS[service];
}

/** Used in Server Components / Route Handlers to call services directly with a token. */
export async function getAuthedJson<T>(
  service: ServiceName,
  path: string,
  token: string,
  init?: RequestInit
): Promise<T> {
  const url = `${getServiceUrl(service)}${path}`;
  const res = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`${service} ${path} → ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export async function postAuthedJson<T>(
  service: ServiceName,
  path: string,
  token: string,
  body: unknown,
  init?: RequestInit
): Promise<T> {
  return getAuthedJson<T>(service, path, token, {
    ...init,
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function patchAuthedJson<T>(
  service: ServiceName,
  path: string,
  token: string,
  body: unknown,
  init?: RequestInit
): Promise<T> {
  return getAuthedJson<T>(service, path, token, {
    ...init,
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function deleteAuthedJson<T>(
  service: ServiceName,
  path: string,
  token: string,
  init?: RequestInit
): Promise<T> {
  return getAuthedJson<T>(service, path, token, {
    ...init,
    method: "DELETE",
  });
}
