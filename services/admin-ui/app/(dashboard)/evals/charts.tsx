"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

// ---------------------------------------------------------------------------
// Per-category horizontal bar chart
// ---------------------------------------------------------------------------
export interface CategoryDatum {
  category: string;
  passed: number;
  total: number;
  pct: number;
}

interface CategoryChartProps {
  data: CategoryDatum[];
}

export function CategoryChart({ data }: CategoryChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-32 text-text-muted text-small">
        No category data.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={Math.max(120, data.length * 40)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 60, bottom: 0, left: 0 }}>
        <XAxis
          type="number"
          domain={[0, 100]}
          tickFormatter={(v: number) => `${v}%`}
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
          dataKey="category"
          width={90}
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
          formatter={(value: number, _name: string, props: { payload?: CategoryDatum }) => {
            const d = props.payload;
            if (d) return [`${d.passed}/${d.total} (${value.toFixed(0)}%)`, "Pass rate"];
            return [`${value.toFixed(0)}%`, "Pass rate"];
          }}
        />
        <Bar dataKey="pct" radius={[0, 3, 3, 0]}>
          {data.map((entry) => (
            <Cell
              key={entry.category}
              fill={
                entry.pct === 100
                  ? "var(--status-ok)"
                  : entry.pct >= 80
                    ? "var(--text-secondary)"
                    : entry.pct >= 60
                      ? "var(--status-warn)"
                      : "var(--status-error)"
              }
            />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// ---------------------------------------------------------------------------
// Pass-rate trend line chart (last 30 runs)
// ---------------------------------------------------------------------------
export interface TrendDatum {
  run: string;
  pass_rate: number;
}

interface TrendChartProps {
  data: TrendDatum[];
}

export function EvalTrendChart({ data }: TrendChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-40 text-text-muted text-small">
        Not enough runs to show trend.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={180}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--border-soft)" strokeDasharray="3 3" vertical={false} />
        <XAxis
          dataKey="run"
          tick={{
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
          tickLine={false}
          axisLine={false}
          interval="preserveStartEnd"
        />
        <YAxis
          domain={[0, 100]}
          tickFormatter={(v: number) => `${v}%`}
          tick={{
            fill: "var(--text-muted)",
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
          }}
          tickLine={false}
          axisLine={false}
          width={32}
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
          formatter={(value: number) => [`${value.toFixed(1)}%`, "Pass rate"]}
        />
        {/* Threshold reference band is omitted to keep chart clean */}
        <Line
          type="monotone"
          dataKey="pass_rate"
          stroke="var(--text-secondary)"
          strokeWidth={1.5}
          dot={false}
          activeDot={{ r: 4, fill: "var(--accent)", stroke: "none" }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
