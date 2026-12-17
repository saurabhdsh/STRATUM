import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, ScatterChart, LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent, LegendComponent, AriaComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([BarChart, ScatterChart, LineChart, GridComponent, TooltipComponent, LegendComponent, AriaComponent, CanvasRenderer]);

export const PALETTE = ["#1f4fd1", "#a15c07", "#6d3fc0", "#13795b", "#b42318", "#5b6474"];

export function EChart({ option, height = 260, ariaLabel }: { option: echarts.EChartsCoreOption; height?: number; ariaLabel: string }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    chart.setOption({ color: PALETTE, aria: { enabled: true, label: { description: ariaLabel } }, textStyle: { fontFamily: "Inter, system-ui" },
      grid: { left: 48, right: 16, top: 28, bottom: 40, containLabel: true }, tooltip: { trigger: "axis" }, ...option });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); chart.dispose(); };
  }, [option, ariaLabel]);
  return <div ref={el} style={{ height }} role="img" aria-label={ariaLabel} />;
}

/** Renders the chart spec returned by ASK STRATUM / backend tools. */
export function SpecChart({ spec }: { spec: any }) {
  if (!spec) return null;
  if (spec.type === "scatter") {
    const pts = (spec.points ?? []).filter((p: any) => p.x != null && p.y != null);
    if (!pts.length) return null;
    return <EChart ariaLabel={spec.title} option={{ tooltip: { trigger: "item", formatter: (p: any) => `${p.data[2]}: ${p.data[0]}, ${p.data[1]}` },
      xAxis: { name: "Commercial attractiveness", min: 0, max: 100, nameLocation: "middle", nameGap: 26 }, yAxis: { name: "Right to win", min: 0, max: 100 },
      series: [{ type: "scatter", symbolSize: 12, data: pts.map((p: any) => [p.x, p.y, p.label]) }] }} />;
  }
  const stacked = spec.type === "stacked_bar";
  return <EChart ariaLabel={spec.title} option={{ legend: { top: 0 }, xAxis: { type: "category", data: spec.x, axisLabel: { interval: 0, rotate: spec.x.length > 5 ? 25 : 0 } },
    yAxis: { type: "value" }, series: (spec.series ?? []).map((s: any) => ({ type: "bar", name: s.name, data: s.data, stack: stacked ? "a" : undefined, barMaxWidth: 36 })) }} />;
}
