"use client";

import Link from "next/link";
import { useEffect } from "react";

interface ErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function GlobalError({ error, reset }: ErrorProps) {
  useEffect(() => {
    // Log to an error reporting service in production.
    // Never log PII — error.message may contain request details.
    console.error("[janmitra] unhandled error", {
      digest: error.digest,
      name: error.name,
    });
  }, [error]);

  return (
    <html lang="en">
      <body className="bg-bg-base text-text-primary">
        <div className="flex min-h-screen items-center justify-center p-6">
          <div className="w-full max-w-sm rounded-lg border border-border bg-bg-surface p-6">
            <h1 className="text-heading font-semibold text-text-primary">Something went wrong</h1>
            {error.digest && (
              <p className="mt-2 font-mono text-nano text-text-muted break-all">{error.digest}</p>
            )}
            <div className="mt-6 flex items-center gap-3">
              <button
                type="button"
                onClick={reset}
                className="rounded-md bg-accent px-4 py-2 text-small font-medium text-white hover:bg-accent/90 transition-colors duration-[80ms] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                Try again
              </button>
              <Link
                href="/"
                className="text-small text-text-secondary hover:text-text-primary transition-colors duration-[80ms]"
              >
                Back to home
              </Link>
            </div>
          </div>
        </div>
      </body>
    </html>
  );
}
