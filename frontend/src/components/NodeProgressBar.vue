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

const visitedSet = computed(() => {
  const s = new Set<string>(
    Object.keys(props.task.telemetry.node_durations_ms || {})
  );
  for (const evt of props.events) {
    s.add(evt.stage);
  }
  if (isTerminalDone.value) {
    for (const n of GRAPH_NODES) s.add(n.key);
  }
  return s;
});

const latestDetail = computed(() => {
  const last = props.events[props.events.length - 1];
  return last?.detail ?? null;
});

const totalDurationLabel = computed(() => {
  const durations = Object.values(props.task.telemetry.node_durations_ms || {});
  const totalMs = durations.reduce((sum, ms) => sum + (Number(ms) || 0), 0);
  if (totalMs <= 0) return null;
  return totalMs >= 1000
    ? `${(totalMs / 1000).toFixed(1)}s`
    : `${totalMs}ms`;
});

const evidenceCount = computed(
  () =>
    latestDetail.value?.evidence_count ??
    Object.keys(props.task.report?.evidence_map ?? {}).length
);

const toolSteps = computed(
  () => latestDetail.value?.tool_steps ?? props.task.telemetry.tool_steps
);

const currentStageLabel = computed(() => {
  const found = GRAPH_NODES.find((n) => n.key === props.task.current_stage);
  return found?.label ?? props.task.current_stage;
});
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
            task.current_stage === node.key && isRunning
              ? 'border-indigo-300 ring-2 ring-indigo-500/10'
              : visitedSet.has(node.key)
                ? 'border-slate-200/90'
                : 'border-slate-200/50 opacity-55'
          "
        >
          <Loader2
            v-if="task.current_stage === node.key && isRunning"
            class="w-3.5 h-3.5 shrink-0 animate-spin text-indigo-600"
          />
          <CheckCircle2
            v-else-if="visitedSet.has(node.key)"
            class="w-3.5 h-3.5 shrink-0 text-emerald-600"
          />
          <Circle v-else class="w-3.5 h-3.5 shrink-0 text-slate-300" />

          <div class="min-w-0">
            <div class="text-xs font-medium text-slate-800 truncate">
              {{ idx + 1 }}. {{ node.label }}
            </div>
            <div
              v-if="task.telemetry.node_durations_ms?.[node.key] !== undefined"
              class="text-[11px] text-slate-400 tabular-nums mt-0.5"
            >
              {{ task.telemetry.node_durations_ms[node.key] }} ms
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
