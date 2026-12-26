<script setup lang="ts">
import { computed } from "vue";
import { CheckCircle2, CircleDot, Loader2 } from "lucide-vue-next";
import type { AnalysisTaskRecord, TaskProgressEvent } from "../types/domain";

const props = defineProps<{
  task: AnalysisTaskRecord;
  events: TaskProgressEvent[];
}>();

const GRAPH_NODES = [
  { key: "planner", label: "Planner 假设拆解" },
  { key: "investigator", label: "Investigator 调查决策" },
  { key: "tools", label: "Tools 沙箱/混合检索" },
  { key: "synthesizer", label: "Synthesizer 结论合成" },
  { key: "verifier", label: "Verifier 硬回填校验" },
  { key: "critic", label: "Critic 质检把关" },
];

const isTerminalDone = computed(
  () =>
    props.task.status === "completed" ||
    props.task.status === "completed_with_warnings"
);

const visitedSet = computed(() => {
  const s = new Set<string>(Object.keys(props.task.telemetry.node_durations_ms || {}));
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
</script>

<template>
  <div class="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div class="flex items-center gap-2">
        <span class="text-xs font-semibold text-slate-200">
          LangGraph 循环状态图执行轨迹
        </span>
        <span
          class="px-2 py-0.5 rounded-full text-[11px] font-mono border"
          :class="
            isTerminalDone
              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
              : task.status === 'failed'
                ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                : 'bg-sky-500/15 text-sky-300 border-sky-500/30'
          "
        >
          {{ task.status }}
        </span>
      </div>

      <div class="flex items-center gap-3 text-[11px] text-slate-400 font-mono">
        <span>
          工具步数:
          {{ latestDetail?.tool_steps ?? task.telemetry.tool_steps }}
        </span>
        <span>
          质检轮次:
          {{ latestDetail?.critic_round ?? task.telemetry.critic_rounds }}
        </span>
        <span>
          已登记证据:
          {{
            latestDetail?.evidence_count ??
            Object.keys(task.report?.evidence_map ?? {}).length
          }}
        </span>
      </div>
    </div>

    <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
      <div
        v-for="node in GRAPH_NODES"
        :key="node.key"
        class="rounded-lg border px-2.5 py-2 flex items-center gap-2 text-xs transition"
        :class="
          task.current_stage === node.key && !isTerminalDone
            ? 'border-sky-400 bg-sky-500/15 text-sky-200'
            : visitedSet.has(node.key)
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
              : 'border-slate-800 bg-slate-950/60 text-slate-500'
        "
      >
        <Loader2
          v-if="task.current_stage === node.key && !isTerminalDone"
          class="w-3.5 h-3.5 shrink-0 animate-spin text-sky-400"
        />
        <CheckCircle2
          v-else-if="visitedSet.has(node.key)"
          class="w-3.5 h-3.5 shrink-0 text-emerald-400"
        />
        <CircleDot v-else class="w-3.5 h-3.5 shrink-0 text-slate-600" />
        <div class="truncate">
          <div class="font-medium truncate">{{ node.label }}</div>
          <div
            v-if="task.telemetry.node_durations_ms?.[node.key] !== undefined"
            class="text-[10px] font-mono opacity-75"
          >
            {{ task.telemetry.node_durations_ms[node.key] }}ms
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
