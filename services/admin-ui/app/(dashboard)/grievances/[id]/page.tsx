"use client";

import { GrievanceDrawer } from "@/components/grievance/grievance-drawer";
import { useRouter } from "next/navigation";
import { use } from "react";

interface Props {
  params: Promise<{ id: string }>;
}

/**
 * Intercepted route: renders a right-side drawer overlay on top of the
 * grievances list. When navigated to directly (e.g. from a deep link),
 * it renders the drawer in standalone mode within the Shell layout.
 *
 * This page is a Client Component because the drawer needs JS interactions
 * and the back-navigation behavior depends on the router stack.
 */
export default function GrievanceDetailPage({ params }: Props) {
  const router = useRouter();
  const { id } = use(params);

  return <GrievanceDrawer grievanceId={id ?? ""} onClose={() => router.back()} standalone />;
}
