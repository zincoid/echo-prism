<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  AlertTriangle,
  ArrowLeftRight,
  Ban,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Loader2,
  XCircle,
} from "lucide-vue-next";
import type { AnalysisTaskRecord, TaskProgressEvent } from "../types/domain";

const props = defineProps<{
  task: AnalysisTaskRecord;
  events: TaskProgressEvent[];
}>();

const NODE_LABELS: Record<string, string> = {
  planner: "问题拆解",
  investigator: "调查规划",
  tools: "数据查询",
  synthesizer: "结论合成",
  verifier: "证据校验",
  critic: "质量复核",
  queued: "排队等待中",
  starting: "初始化流程",
  retrying: "上游波动，正在重试",
  completed: "已完成",
  cancelled: "已停止",
  failed: "执行中断",
};

const LOOP_NODES = [
  { key: "investigator", label: "调查规划" },
  { key: "tools", label: "数据查询" },
] as const;

const TAIL_NODES = [
  { key: "synthesizer", label: "结论合成" },
  { key: "verifier", label: "证据校验" },
  { key: "critic", label: "质量复核" },
] as const;

const STAGE_ORDER: Record<string, number> = {
  planner: 0,
  investigator: 1,
  tools: 1,
  synthesizer: 2,
  verifier: 3,
  critic: 4,
};

const isTerminalDone = computed(
  () =>
    props.task.status === "completed" ||
    props.task.status === "completed_with_warnings"
);

const isRunning = computed(
  () => props.task.status === "queued" || props.task.status === "running"
);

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

const activeNode = computed<string>(() => {
  const raw = props.task.current_stage;
  if (raw in STAGE_ORDER) return raw;
  if (isRunning.value) {
    const done = durationsMap.value;
    if (done.verifier !== undefined) return "critic";
    if (done.synthesizer !== undefined) return "verifier";
    if (done.planner !== undefined) return "investigator";
    if (raw === "starting") return "planner";
  }
  return raw;
});

const activeGroupOrder = computed<number>(() =>
  activeNode.value in STAGE_ORDER ? STAGE_ORDER[activeNode.value] : -1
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

function formatDuration(ms: number): string {
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

const totalDurationLabel = computed(() => {
  const totalMs = Object.values(durationsMap.value).reduce(
    (sum, ms) => sum + (Number(ms) || 0),
    0
  );
  if (totalMs <= 0) return null;
  return formatDuration(totalMs);
});

const currentStageLabel = computed(() => {
  if (props.task.current_stage === "retrying") return NODE_LABELS.retrying;
  return NODE_LABELS[activeNode.value] ?? props.task.current_stage;
});

const warningCount = computed(
  () => props.task.report?.verification_warnings?.length ?? 0
);

type VisualState = "done" | "active" | "in_loop" | "pending";

function groupDone(order: number): boolean {
  if (isTerminalDone.value) return true;
  if (isRunning.value && activeGroupOrder.value >= 0) {
    return order < activeGroupOrder.value;
  }
  if (order === 0) return durationsMap.value.planner !== undefined;
  if (order === 1)
    return (
      durationsMap.value.investigator !== undefined &&
      durationsMap.value.synthesizer !== undefined
    );
  const key = order === 2 ? "synthesizer" : order === 3 ? "verifier" : "critic";
  return durationsMap.value[key] !== undefined;
}

const loopGroupState = computed<"done" | "active" | "pending">(() => {
  if (isTerminalDone.value) return "done";
  if (isRunning.value && activeGroupOrder.value === 1) return "active";
  if (groupDone(1)) return "done";
  return "pending";
});

function nodeState(key: string): VisualState {
  if (isTerminalDone.value) return "done";
  const order = STAGE_ORDER[key] ?? -1;
  const hasDuration = durationsMap.value[key] !== undefined;
  if (isRunning.value) {
    if (activeNode.value === key) return "active";
    if (order === 1 && activeGroupOrder.value === 1) {
      return hasDuration || (key === "tools" && toolSteps.value > 0)
        ? "in_loop"
        : "pending";
    }
    if (activeGroupOrder.value >= 0) {
      return order < activeGroupOrder.value ? "done" : "pending";
    }
    return hasDuration ? "done" : "pending";
  }
  return hasDuration ? "done" : "pending";
}

function nodeSubtext(key: string): string {
  const st = nodeState(key);
  const ms = durationsMap.value[key];
  if (st === "active") return "进行中";
  if (st === "done") return ms !== undefined ? formatDuration(ms) : "已完成";
  if (st === "in_loop") {
    if (key === "tools" && toolSteps.value > 0) return `已查 ${toolSteps.value} 次`;
    return ms !== undefined ? formatDuration(ms) : "循环中";
  }
  return "等待中";
}

function cardClass(state: VisualState | "done" | "active" | "pending"): string {
  if (state === "active") {
    return "bg-white border-indigo-300 ring-2 ring-indigo-500/10 shadow-[0_1px_3px_rgba(79,70,229,0.08)]";
  }
  if (state === "done") {
    return "bg-white border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.02)]";
  }
  return "bg-slate-50/70 border-slate-200/60";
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
        <Ban
          v-else-if="task.status === 'cancelled'"
          class="w-4 h-4 text-slate-400 shrink-0"
        />
        <XCircle v-else class="w-4 h-4 text-rose-500 shrink-0" />

        <span class="text-xs font-medium text-slate-800">
          <template v-if="isRunning">
            正在分析：{{ currentStageLabel }}
          </template>
          <template v-else-if="isTerminalDone">
            归因分析已完成
          </template>
          <template v-else-if="task.status === 'cancelled'">
            分析已停止
          </template>
          <template v-else>任务执行中断</template>
        </span>

        <span
          v-if="task.status === 'completed_with_warnings'"
          class="h-5 px-2 rounded-full text-[11px] font-medium bg-amber-50 text-amber-700 border border-amber-200/80 inline-flex items-center shrink-0 tabular-nums"
        >
          {{ warningCount > 0 ? `${warningCount} 项校验提示` : "含校验提示" }}
        </span>

        <span class="hidden sm:inline text-xs text-slate-400 tabular-nums">
          · {{ toolSteps }} 次查询 · {{ evidenceCount }} 项证据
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

    <!-- Uniform Equal-Height Pill Pipeline -->
    <div
      v-if="isExpanded"
      class="px-5 py-3.5 border-t border-slate-100 bg-slate-50/50"
    >
      <div class="flex flex-wrap lg:flex-nowrap items-center gap-1.5">
        <!-- Step 1: Planner -->
        <div
          class="h-12 flex-1 min-w-[96px] rounded-xl border px-3 flex items-center gap-2 transition"
          :class="cardClass(nodeState('planner'))"
        >
          <span
            class="w-4.5 h-4.5 rounded-full shrink-0 inline-flex items-center justify-center"
            :class="
              nodeState('planner') === 'active'
                ? 'bg-indigo-50 text-indigo-600'
                : nodeState('planner') === 'done'
                  ? 'bg-emerald-500 text-white'
                  : 'bg-slate-200/80 text-slate-400'
            "
          >
            <Loader2
              v-if="nodeState('planner') === 'active'"
              class="w-3 h-3 animate-spin"
            />
            <Check
              v-else-if="nodeState('planner') === 'done'"
              class="w-2.5 h-2.5 stroke-[3]"
            />
            <span v-else class="w-1.5 h-1.5 rounded-full bg-slate-400/70"></span>
          </span>
          <div class="min-w-0">
            <div
              class="text-xs font-medium leading-tight truncate"
              :class="
                nodeState('planner') === 'pending'
                  ? 'text-slate-400'
                  : 'text-slate-800'
              "
            >
              问题拆解
            </div>
            <div
              class="mt-0.5 text-[11px] leading-none tabular-nums truncate"
              :class="
                nodeState('planner') === 'active'
                  ? 'text-indigo-600 font-medium'
                  : 'text-slate-400'
              "
            >
              {{ nodeSubtext("planner") }}
            </div>
          </div>
        </div>

        <ChevronRight
          class="hidden lg:block w-3.5 h-3.5 shrink-0"
          :class="groupDone(0) ? 'text-slate-400' : 'text-slate-300'"
        />

        <!-- Step 2 Compound Pill: [ Investigator ⇄ Tools ] -->
        <div
          class="h-12 flex-[2.15] min-w-[216px] rounded-xl border px-3 flex items-center justify-between gap-2 transition"
          :class="cardClass(loopGroupState)"
        >
          <template v-for="(node, lIdx) in LOOP_NODES" :key="node.key">
            <div class="flex items-center gap-2 min-w-0 flex-1">
              <span
                class="w-4.5 h-4.5 rounded-full shrink-0 inline-flex items-center justify-center"
                :class="
                  nodeState(node.key) === 'active'
                    ? 'bg-indigo-50 text-indigo-600'
                    : nodeState(node.key) === 'done'
                      ? 'bg-emerald-500 text-white'
                      : nodeState(node.key) === 'in_loop'
                        ? 'bg-indigo-100 text-indigo-600'
                        : 'bg-slate-200/80 text-slate-400'
                "
              >
                <Loader2
                  v-if="nodeState(node.key) === 'active'"
                  class="w-3 h-3 animate-spin"
                />
                <Check
                  v-else-if="nodeState(node.key) === 'done'"
                  class="w-2.5 h-2.5 stroke-[3]"
                />
                <span
                  v-else-if="nodeState(node.key) === 'in_loop'"
                  class="w-1.5 h-1.5 rounded-full bg-indigo-600"
                ></span>
                <span
                  v-else
                  class="w-1.5 h-1.5 rounded-full bg-slate-400/70"
                ></span>
              </span>
              <div class="min-w-0">
                <div
                  class="text-xs font-medium leading-tight truncate"
                  :class="
                    nodeState(node.key) === 'pending'
                      ? 'text-slate-400'
                      : 'text-slate-800'
                  "
                >
                  {{ node.label }}
                </div>
                <div
                  class="mt-0.5 text-[11px] leading-none tabular-nums truncate"
                  :class="
                    nodeState(node.key) === 'active'
                      ? 'text-indigo-600 font-medium'
                      : 'text-slate-400'
                  "
                >
                  {{ nodeSubtext(node.key) }}
                </div>
              </div>
            </div>

            <ArrowLeftRight
              v-if="lIdx === 0"
              class="w-3.5 h-3.5 shrink-0"
              :class="
                loopGroupState === 'active'
                  ? 'text-indigo-400'
                  : 'text-slate-300'
              "
            />
          </template>
        </div>

        <!-- Steps 3-5: Synthesizer -> Verifier -> Critic -->
        <template v-for="(node, tIdx) in TAIL_NODES" :key="node.key">
          <ChevronRight
            class="hidden lg:block w-3.5 h-3.5 shrink-0"
            :class="groupDone(tIdx + 1) ? 'text-slate-400' : 'text-slate-300'"
          />

          <div
            class="h-12 flex-1 min-w-[96px] rounded-xl border px-3 flex items-center gap-2 transition"
            :class="cardClass(nodeState(node.key))"
          >
            <span
              class="w-4.5 h-4.5 rounded-full shrink-0 inline-flex items-center justify-center"
              :class="
                nodeState(node.key) === 'active'
                  ? 'bg-indigo-50 text-indigo-600'
                  : nodeState(node.key) === 'done'
                    ? 'bg-emerald-500 text-white'
                    : 'bg-slate-200/80 text-slate-400'
              "
            >
              <Loader2
                v-if="nodeState(node.key) === 'active'"
                class="w-3 h-3 animate-spin"
              />
              <Check
                v-else-if="nodeState(node.key) === 'done'"
                class="w-2.5 h-2.5 stroke-[3]"
              />
              <span v-else class="w-1.5 h-1.5 rounded-full bg-slate-400/70"></span>
            </span>
            <div class="min-w-0">
              <div
                class="text-xs font-medium leading-tight truncate"
                :class="
                  nodeState(node.key) === 'pending'
                    ? 'text-slate-400'
                    : 'text-slate-800'
                "
              >
                {{ node.label }}
              </div>
              <div
                class="mt-0.5 text-[11px] leading-none tabular-nums truncate"
                :class="
                  nodeState(node.key) === 'active'
                    ? 'text-indigo-600 font-medium'
                    : 'text-slate-400'
                "
              >
                {{ nodeSubtext(node.key) }}
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
