"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

// ---------------------------------------------------------------------------
// Breaches-by-department horizontal bar chart
// ---------------------------------------------------------------------------
export interface DeptBreachDatum {
  department: string;
  count: number;
}

interface DeptChartProps {
  data: DeptBreachDatum[];
}

export function DeptBreachChart({ data }: DeptChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-40 text-text-muted text-small">
        No breach data for this period.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={Math.max(120, data.length * 40)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 40, bottom: 0, left: 0 }}>
        <XAxis
          type="number"
          tick={{
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          type="category"
          dataKey="department"
          width={60}
          tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip
          contentStyle={{
            background: "var(--bg-elevated)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            color: "var(--text-primary)",
            fontSize: 12,
          }}
          cursor={{ fill: "var(--accent-soft)" }}
          formatter={(value: number) => [value, "Breaches"]}
        />
        <Bar
          dataKey="count"
          fill="var(--text-secondary)"
          radius={[0, 3, 3, 0]}
          label={{
            position: "right",
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

// ---------------------------------------------------------------------------
// Breach-rate-over-time line chart
// ---------------------------------------------------------------------------
export interface BreachRateDatum {
  date: string;
  breaches: number;
}

interface BreachRateChartProps {
  data: BreachRateDatum[];
}

export function BreachRateChart({ data }: BreachRateChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-40 text-text-muted text-small">
        No trend data available.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={180}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--border-soft)" strokeDasharray="3 3" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          allowDecimals={false}
          tick={{
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
          tickLine={false}
          axisLine={false}
          width={24}
        />
        <Tooltip
          contentStyle={{
            background: "var(--bg-elevated)",
            border: "1px solid var(--border)",
            borderRadius: 6,
            color: "var(--text-primary)",
            fontSize: 12,
          }}
          cursor={{ stroke: "var(--border)", strokeWidth: 1 }}
          formatter={(value: number) => [value, "Breaches"]}
        />
        <Line
          type="monotone"
          dataKey="breaches"
          stroke="var(--text-secondary)"
          strokeWidth={1.5}
          dot={false}
          activeDot={{ r: 4, fill: "var(--accent)", stroke: "none" }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
