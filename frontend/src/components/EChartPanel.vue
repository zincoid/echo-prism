<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { ArrowUpRight } from "lucide-vue-next";
import type { RenderedChart } from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

const LIGHT_PALETTE = [
  "#4f46e5",
  "#10b981",
  "#f59e0b",
  "#ef4444",
  "#8b5cf6",
  "#06b6d4",
];

const props = defineProps<{
  chart: RenderedChart;
}>();

const store = useWorkbenchStore();
const containerRef = ref<HTMLDivElement | null>(null);
let instance: echarts.ECharts | null = null;
let resizeObserver: ResizeObserver | null = null;

function buildLightOption(raw: Record<string, unknown>): Record<string, unknown> {
  const isHoriz = props.chart.chart_type === "horizontal_bar";
  const isPie = props.chart.chart_type === "pie";

  const rawTooltip = (raw.tooltip as Record<string, unknown> | undefined) ?? {};
  const rawLegend = (raw.legend as Record<string, unknown> | undefined) ?? {};
  const rawGrid = (raw.grid as Record<string, unknown> | undefined) ?? {};
  const rawSeries = Array.isArray(raw.series) ? raw.series : [];

  const styledSeries = rawSeries.map((s) => {
    const item = s as Record<string, unknown>;
    if (item.type === "bar") {
      return {
        ...item,
        barMaxWidth: 34,
        barGap: "24%",
        itemStyle: {
          borderRadius: isHoriz ? [0, 6, 6, 0] : [6, 6, 0, 0],
          ...((item.itemStyle as Record<string, unknown> | undefined) ?? {}),
        },
      };
    }
    if (item.type === "line") {
      return {
        ...item,
        smooth: true,
        symbolSize: 6,
        lineStyle: { width: 2.5 },
      };
    }
    if (item.type === "pie") {
      return {
        ...item,
        itemStyle: {
          borderColor: "#ffffff",
          borderWidth: 2,
          borderRadius: 6,
        },
        label: { color: "#475569", fontSize: 12 },
      };
    }
    return item;
  });

  const styleAxis = (axis: unknown): unknown => {
    if (!axis || typeof axis !== "object") return axis;
    const obj = axis as Record<string, unknown>;
    const isValue = obj.type === "value";
    return {
      ...obj,
      axisLine: { lineStyle: { color: "#e2e8f0" } },
      axisTick: { show: false },
      axisLabel: {
        color: "#64748b",
        fontSize: 11,
        margin: 10,
      },
      splitLine: isValue
        ? { lineStyle: { color: "#f1f5f9", type: "dashed" } }
        : { show: false },
    };
  };

  const base: Record<string, unknown> = {
    ...raw,
    backgroundColor: "transparent",
    color: raw.color ?? LIGHT_PALETTE,
    tooltip: {
      ...rawTooltip,
      backgroundColor: "#ffffff",
      borderColor: "#e2e8f0",
      borderWidth: 1,
      textStyle: { color: "#0f172a", fontSize: 12 },
      extraCssText: "box-shadow: 0 8px 24px -4px rgba(15, 23, 42, 0.10); border-radius: 10px;",
    },
    legend: {
      ...rawLegend,
      icon: "roundRect",
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 14,
      textStyle: { color: "#475569", fontSize: 12 },
    },
    series: styledSeries,
  };

  if (!isPie) {
    base.grid = {
      left: "3%",
      right: "3%",
      top: 40,
      bottom: "4%",
      containLabel: true,
      ...rawGrid,
    };
    if (raw.xAxis) base.xAxis = styleAxis(raw.xAxis);
    if (raw.yAxis) base.yAxis = styleAxis(raw.yAxis);
  }

  return base;
}

function renderChart(): void {
  if (!containerRef.value) return;
  if (!instance) {
    instance = echarts.init(containerRef.value);
    instance.on("click", () => {
      store.focusEvidence(props.chart.source_evidence_id);
    });
  }
  instance.setOption(buildLightOption(props.chart.option), true);
}

onMounted(() => {
  renderChart();
  if (containerRef.value) {
    resizeObserver = new ResizeObserver(() => {
      instance?.resize();
    });
    resizeObserver.observe(containerRef.value);
  }
});

watch(
  () => props.chart,
  () => renderChart(),
  { deep: true }
);

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  instance?.dispose();
  instance = null;
});
</script>

<template>
  <div
    class="rounded-2xl bg-white border border-slate-200/80 p-5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
  >
    <div class="flex items-center justify-between gap-3 mb-3">
      <h4 class="text-sm font-semibold text-slate-800 truncate">
        {{ chart.title }}
      </h4>
      <button
        type="button"
        class="h-6 shrink-0 inline-flex items-center gap-1 px-2 rounded-lg text-[11px] font-medium text-indigo-700 bg-indigo-50/80 hover:bg-indigo-100 transition cursor-pointer"
        title="点击在证据抽屉查看底层数据表"
        @click="store.focusEvidence(chart.source_evidence_id)"
      >
        <span class="font-mono">{{ chart.source_evidence_id }}</span>
        <ArrowUpRight class="w-3 h-3" />
      </button>
    </div>
    <div ref="containerRef" class="w-full h-64"></div>
  </div>
</template>
