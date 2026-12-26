<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Loader2,
  XCircle,
} from "lucide-vue-next";
import type { AnalysisTaskRecord, TaskProgressEvent } from "../types/domain";

const props = defineProps<{
  task: AnalysisTaskRecord;
  events: TaskProgressEvent[];
}>();

const GRAPH_NODES = [
  { key: "planner", label: "问题拆解" },
  { key: "investigator", label: "调查规划" },
  { key: "tools", label: "取数检索" },
  { key: "synthesizer", label: "结论合成" },
  { key: "verifier", label: "证据校验" },
  { key: "critic", label: "质量复核" },
];

const EXTRA_STAGE_LABELS: Record<string, string> = {
  queued: "排队等待中",
  starting: "初始化流程",
  retrying: "上游波动，正在重试",
  completed: "已完成",
  failed: "执行中断",
};

const isTerminalDone = computed(
  () =>
    props.task.status === "completed" ||
    props.task.status === "completed_with_warnings"
);

const isRunning = computed(
  () => props.task.status === "queued" || props.task.status === "running"
);

// Running tasks stay expanded; completed tasks collapse to a clean single line by default.
const isExpanded = ref(isRunning.value);

watch(
  () => [props.task.id, props.task.status] as const,
  () => {
    isExpanded.value = isRunning.value;
  }
);

const durationsMap = computed<Record<string, number>>(() => {
  const merged: Record<string, number> = {
    ...(props.task.telemetry.node_durations_ms || {}),
  };
  for (const evt of props.events) {
    if (evt.detail?.node_durations_ms) {
      Object.assign(merged, evt.detail.node_durations_ms);
    }
  }
  return merged;
});

const activeStage = computed<string>(() => {
  const raw = props.task.current_stage;
  if (GRAPH_NODES.some((n) => n.key === raw)) return raw;
  // When retrying/starting mid-run, infer the active node from the last completed node.
  if (isRunning.value) {
    const done = durationsMap.value;
    if (done.verifier !== undefined) return "critic";
    if (done.synthesizer !== undefined) return "verifier";
    if (done.tools !== undefined || done.investigator !== undefined)
      return "investigator";
    if (done.planner !== undefined) return "investigator";
    if (raw === "starting") return "planner";
  }
  return raw;
});

const activeIndex = computed<number>(() =>
  GRAPH_NODES.findIndex((n) => n.key === activeStage.value)
);

const toolSteps = computed<number>(() => {
  let maxVal = props.task.telemetry.tool_steps || 0;
  for (const evt of props.events) {
    if (typeof evt.detail?.tool_steps === "number") {
      maxVal = Math.max(maxVal, evt.detail.tool_steps);
    }
  }
  return maxVal;
});

const evidenceCount = computed<number>(() => {
  let maxVal = Math.max(
    props.task.telemetry.evidence_count ?? 0,
    Object.keys(props.task.report?.evidence_map ?? {}).length
  );
  for (const evt of props.events) {
    if (typeof evt.detail?.evidence_count === "number") {
      maxVal = Math.max(maxVal, evt.detail.evidence_count);
    }
  }
  return maxVal;
});

const totalDurationLabel = computed(() => {
  const totalMs = Object.values(durationsMap.value).reduce(
    (sum, ms) => sum + (Number(ms) || 0),
    0
  );
  if (totalMs <= 0) return null;
  return totalMs >= 1000
    ? `${(totalMs / 1000).toFixed(1)}s`
    : `${totalMs}ms`;
});

const currentStageLabel = computed(() => {
  if (props.task.current_stage === "retrying") {
    return EXTRA_STAGE_LABELS.retrying;
  }
  const found = GRAPH_NODES.find((n) => n.key === activeStage.value);
  if (found) {
    if (found.key === "investigator" && toolSteps.value > 0) {
      return `${found.label}（多轮检索中）`;
    }
    return found.label;
  }
  return EXTRA_STAGE_LABELS[props.task.current_stage] ?? props.task.current_stage;
});

type StepVisualState = "done" | "active" | "looped" | "pending";

function nodeState(key: string, idx: number): StepVisualState {
  if (isTerminalDone.value) return "done";
  const hasDuration = durationsMap.value[key] !== undefined;
  if (isRunning.value) {
    if (idx === activeIndex.value) return "active";
    if (activeIndex.value >= 0) {
      if (idx < activeIndex.value) return "done";
      // During cyclic loops (e.g. investigator <-> tools), avoid misleading green checkmarks ahead of the spinner.
      if (hasDuration) return "looped";
      return "pending";
    }
    return hasDuration ? "done" : "pending";
  }
  return hasDuration ? "done" : "pending";
}
</script>

<template>
  <div
    class="rounded-2xl bg-white border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.03)] overflow-hidden"
  >
    <!-- Compact Summary Row -->
    <div
      class="px-5 py-3 flex flex-wrap items-center justify-between gap-3 cursor-pointer hover:bg-slate-50/70 transition"
      @click="isExpanded = !isExpanded"
    >
      <div class="flex items-center gap-2.5 min-w-0">
        <Loader2
          v-if="isRunning"
          class="w-4 h-4 text-indigo-600 animate-spin shrink-0"
        />
        <AlertTriangle
          v-else-if="task.status === 'completed_with_warnings'"
          class="w-4 h-4 text-amber-500 shrink-0"
        />
        <CheckCircle2
          v-else-if="task.status === 'completed'"
          class="w-4 h-4 text-emerald-600 shrink-0"
        />
        <XCircle v-else class="w-4 h-4 text-rose-500 shrink-0" />

        <span class="text-xs font-medium text-slate-800">
          <template v-if="isRunning">
            正在分析：{{ currentStageLabel }}
          </template>
          <template v-else-if="task.status === 'completed'">
            归因分析已完成
          </template>
          <template v-else-if="task.status === 'completed_with_warnings'">
            归因完成（含校验提示）
          </template>
          <template v-else>任务执行中断</template>
        </span>

        <span class="hidden sm:inline text-xs text-slate-400 tabular-nums">
          · {{ toolSteps }} 次工具检索 · {{ evidenceCount }} 项溯源证据
          <template v-if="totalDurationLabel">
            · 耗时 {{ totalDurationLabel }}
          </template>
        </span>
      </div>

      <button
        type="button"
        class="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800 transition cursor-pointer shrink-0"
      >
        <span>{{ isExpanded ? "收起轨迹" : "执行轨迹" }}</span>
        <ChevronUp v-if="isExpanded" class="w-3.5 h-3.5" />
        <ChevronDown v-else class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Expandable Horizontal Stepper -->
    <div
      v-if="isExpanded"
      class="px-5 pb-4 pt-3 border-t border-slate-100 bg-slate-50/50"
    >
      <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        <div
          v-for="(node, idx) in GRAPH_NODES"
          :key="node.key"
          class="rounded-xl px-3 py-2.5 border bg-white flex items-center gap-2 transition"
          :class="
            nodeState(node.key, idx) === 'active'
              ? 'border-indigo-300 ring-2 ring-indigo-500/10'
              : nodeState(node.key, idx) === 'done'
                ? 'border-slate-200/90'
                : nodeState(node.key, idx) === 'looped'
                  ? 'border-indigo-200/60 bg-indigo-50/30'
                  : 'border-slate-200/50 opacity-55'
          "
        >
          <Loader2
            v-if="nodeState(node.key, idx) === 'active'"
            class="w-3.5 h-3.5 shrink-0 animate-spin text-indigo-600"
          />
          <CheckCircle2
            v-else-if="nodeState(node.key, idx) === 'done'"
            class="w-3.5 h-3.5 shrink-0 text-emerald-600"
          />
          <Circle
            v-else-if="nodeState(node.key, idx) === 'looped'"
            class="w-3.5 h-3.5 shrink-0 text-indigo-400"
          />
          <Circle v-else class="w-3.5 h-3.5 shrink-0 text-slate-300" />

          <div class="min-w-0">
            <div class="text-xs font-medium text-slate-800 truncate">
              {{ idx + 1 }}. {{ node.label }}
            </div>
            <div
              v-if="durationsMap[node.key] !== undefined"
              class="text-[11px] text-slate-400 tabular-nums mt-0.5"
            >
              {{ durationsMap[node.key] }} ms
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
