<script setup lang="ts">
import { computed } from "vue";
import { Check, ChevronRight, Loader2 } from "lucide-vue-next";
import type { DatasetSummary } from "../types/domain";

const props = defineProps<{
  dataset: DatasetSummary;
}>();

const INGEST_STEPS = [
  { key: "fetching", label: "数据采集" },
  { key: "cleaning", label: "去重整理" },
  { key: "enriching", label: "语义标注" },
  { key: "clustering", label: "话题聚类" },
] as const;

const currentStage = computed<string>(() => {
  const raw = props.dataset.processing_stage || "";
  if (raw === "processing") return "fetching";
  if (raw) return raw;
  return props.dataset.status === "pending" ? "queued" : "fetching";
});

const activeIndex = computed<number>(() =>
  INGEST_STEPS.findIndex((s) => s.key === currentStage.value)
);

type StepState = "done" | "active" | "pending";

function stepState(idx: number): StepState {
  if (currentStage.value === "queued") return "pending";
  if (activeIndex.value < 0) return idx === 0 ? "active" : "pending";
  if (idx < activeIndex.value) return "done";
  if (idx === activeIndex.value) return "active";
  return "pending";
}

function stepSubtext(idx: number): string {
  const st = stepState(idx);
  if (st === "done") return "已完成";
  if (st === "active") return props.dataset.processing_detail || "进行中";
  return "等待中";
}

const activeProgressPct = computed<number | null>(() => {
  const detail = props.dataset.processing_detail || "";
  const m = detail.match(/^(\d+)\s*\/\s*(\d+)$/);
  if (!m) return null;
  const done = Number(m[1]);
  const total = Number(m[2]);
  if (!Number.isFinite(done) || !Number.isFinite(total) || total <= 0)
    return null;
  return Math.min(100, Math.max(0, Math.round((done / total) * 100)));
});

function pillClass(st: StepState): string {
  if (st === "active") {
    return "bg-white border-indigo-300 ring-2 ring-indigo-500/10 shadow-[0_1px_3px_rgba(79,70,229,0.08)]";
  }
  if (st === "done") {
    return "bg-white border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.02)]";
  }
  return "bg-slate-50/70 border-slate-200/60";
}

const bannerHint = computed<string>(() => {
  if (currentStage.value === "queued") return "已进入队列，等待后台 Worker 接管…";
  if (currentStage.value === "retrying") return "上游波动，正在自动重试采集…";
  return "预处理完成后将自动就绪，无需手动刷新。";
});
</script>

<template>
  <div class="mt-5 space-y-3">
    <div class="flex flex-wrap sm:flex-nowrap items-center gap-1.5">
      <template v-for="(step, idx) in INGEST_STEPS" :key="step.key">
        <div
          class="relative overflow-hidden h-12 flex-1 min-w-[130px] rounded-xl border px-3 flex items-center gap-2 transition"
          :class="pillClass(stepState(idx))"
        >
          <span
            class="w-4.5 h-4.5 rounded-full shrink-0 inline-flex items-center justify-center"
            :class="
              stepState(idx) === 'active'
                ? 'bg-indigo-50 text-indigo-600'
                : stepState(idx) === 'done'
                  ? 'bg-emerald-500 text-white'
                  : 'bg-slate-200/80 text-slate-400'
            "
          >
            <Loader2
              v-if="stepState(idx) === 'active'"
              class="w-3 h-3 animate-spin"
            />
            <Check
              v-else-if="stepState(idx) === 'done'"
              class="w-2.5 h-2.5 stroke-[3]"
            />
            <span v-else class="w-1.5 h-1.5 rounded-full bg-slate-400/70"></span>
          </span>

          <div class="min-w-0 flex-1">
            <div
              class="text-xs font-medium leading-tight truncate"
              :class="
                stepState(idx) === 'pending'
                  ? 'text-slate-400'
                  : 'text-slate-800'
              "
            >
              {{ step.label }}
            </div>
            <div
              class="mt-0.5 text-[11px] leading-none tabular-nums truncate"
              :class="
                stepState(idx) === 'active'
                  ? 'text-indigo-600 font-medium'
                  : 'text-slate-400'
              "
              :title="stepSubtext(idx)"
            >
              {{ stepSubtext(idx) }}
            </div>
          </div>

          <div
            v-if="stepState(idx) === 'active' && activeProgressPct !== null"
            class="absolute inset-x-0 bottom-0 h-[2px] bg-indigo-100"
          >
            <div
              class="h-full bg-indigo-500 transition-all duration-300"
              :style="{ width: `${activeProgressPct}%` }"
            ></div>
          </div>
        </div>

        <ChevronRight
          v-if="idx < INGEST_STEPS.length - 1"
          class="hidden sm:block w-3.5 h-3.5 shrink-0"
          :class="stepState(idx) === 'done' ? 'text-slate-400' : 'text-slate-300'"
        />
      </template>
    </div>

    <p class="text-xs text-slate-400 px-0.5">{{ bannerHint }}</p>
  </div>
</template>
