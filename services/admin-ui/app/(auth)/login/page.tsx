"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { signIn } from "next-auth/react";
import { useRouter } from "next/navigation";
import { useState } from "react";

type Step = "email" | "otp";

const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "1";
const DEMO_EMAIL = "demo@odisha.gov.in";

export default function LoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDemoLogin() {
    setError(null);
    setLoading(true);
    try {
      const result = await signIn("demo", {
        redirect: false,
        email: DEMO_EMAIL,
      });
      if (result?.error) {
        setError("Demo login failed. Ensure JANMITRA_AUTH_DEMO_MODE=1 and demo officer is seeded.");
        return;
      }
      router.push("/home");
    } finally {
      setLoading(false);
    }
  }

  async function handleEmailSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await fetch("/api/proxy/auth/login/request", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setError((data as { detail?: string }).detail ?? "Failed to send code. Try again.");
        return;
      }
      setStep("otp");
    } finally {
      setLoading(false);
    }
  }

  async function handleOtpSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const result = await signIn("credentials", {
        redirect: false,
        email,
        code,
      });
      if (result?.error) {
        setError("Invalid or expired code. Request a new one.");
        return;
      }
      router.push("/home");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-bg-base">
      <main
        className="w-full max-w-sm rounded-lg border border-border bg-bg-surface p-8"
        id="main-content"
      >
        {/* Brand mark */}
        <div className="mb-8">
          <span
            className="text-[14px] font-semibold tracking-wide text-accent"
            aria-label="JanMitra"
          >
            JanMitra
          </span>
          <p className="mt-1 text-small text-text-secondary">Officer sign-in</p>
        </div>

        {step === "email" ? (
          <form onSubmit={handleEmailSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email">Email address</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                placeholder="officer@odisha.gov.in"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                disabled={loading}
              />
            </div>
            {error && (
              <p className="text-small text-status-error" role="alert">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" className="w-full" disabled={loading}>
              {loading ? "Sending code..." : "Send one-time code"}
            </Button>
            {DEMO_MODE && (
              <div className="pt-2 border-t border-border">
                <p className="text-[11px] text-text-secondary mb-2 text-center">
                  Local demo environment
                </p>
                <Button
                  type="button"
                  variant="secondary"
                  className="w-full"
                  disabled={loading}
                  onClick={handleDemoLogin}
                >
                  {loading ? "Signing in..." : "Demo login (no OTP)"}
                </Button>
              </div>
            )}
          </form>
        ) : (
          <form onSubmit={handleOtpSubmit} className="space-y-4">
            <p className="text-small text-text-secondary">
              A 6-digit code was sent to your registered phone number. Enter it below.
            </p>
            <div className="space-y-2">
              <Label htmlFor="code">One-time code</Label>
              <Input
                id="code"
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                placeholder="123456"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                required
                disabled={loading}
                autoFocus
              />
            </div>
            {error && (
              <p className="text-small text-status-error" role="alert">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" className="w-full" disabled={loading}>
              {loading ? "Verifying..." : "Verify code"}
            </Button>
            <button
              type="button"
              className="w-full text-small text-text-secondary hover:text-text-primary transition-colors duration-[80ms]"
              onClick={() => {
                setStep("email");
                setCode("");
                setError(null);
              }}
            >
              Use a different email
            </button>
          </form>
        )}
      </main>
    </div>
  );
}
