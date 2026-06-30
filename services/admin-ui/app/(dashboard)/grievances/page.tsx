import { GrievancesView } from "@/components/grievance/grievances-view";
import { Shell } from "@/components/layout/shell";
import { listGrievances } from "@/lib/api/grievances";
import { requireOfficer } from "@/lib/auth/middleware";

interface Props {
  searchParams: Promise<{
    view?: string;
    status?: string;
    dept?: string;
    block?: string;
  }>;
}

export const metadata = { title: "Grievances — JanMitra" };

export default async function GrievancesPage({ searchParams }: Props) {
  const officer = await requireOfficer();
  const params = await searchParams;

  const view = params.view === "kanban" ? "kanban" : "table";
  // Canonical grievances.status enum values only (no invented 'filed').
  const status = params.status ?? "open,acknowledged,in_progress,escalated,reopened";
  const dept = params.dept;

  const grievances = await listGrievances(
    {
      status,
      ...(dept ? { dept } : {}),
      limit: 100,
    },
    officer.accessToken
  );

  return (
    <Shell>
      <GrievancesView
        initialGrievances={grievances}
        initialView={view}
        initialStatus={params.status ?? ""}
        officerToken={officer.accessToken}
      />
    </Shell>
  );
}
