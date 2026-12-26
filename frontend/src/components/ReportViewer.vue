<script setup lang="ts">
import {
  AlertTriangle,
  CheckCircle,
  Lightbulb,
  Loader2,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from "lucide-vue-next";
import type { AnalysisTaskRecord } from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";
import { renderGroundedMarkdown } from "../utils/markdown";
import EChartPanel from "./EChartPanel.vue";

defineProps<{
  task: AnalysisTaskRecord;
}>();

const store = useWorkbenchStore();

function onProseClick(event: MouseEvent): void {
  const target = (event.target as HTMLElement | null)?.closest(
    "[data-evidence-id]"
  ) as HTMLElement | null;
  const eid = target?.getAttribute("data-evidence-id");
  if (eid) {
    store.focusEvidence(eid);
  }
}

function pct(val: number | undefined): string {
  return `${((val ?? 0) * 100).toFixed(0)}%`;
}
</script>

<template>
  <div v-if="task.report" class="space-y-5" @click="onProseClick">
    <!-- Headline & Scorecard Header -->
    <div class="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div class="flex items-center gap-2">
          <span
            class="px-2.5 py-0.5 rounded-md text-xs font-mono font-semibold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30"
          >
            {{ task.report.resolved_mode }}
          </span>
          <span class="text-xs text-slate-400 font-mono">
            Tokens: {{ task.telemetry.token_usage.total_tokens }}
          </span>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="p-1.5 rounded-lg border text-xs flex items-center gap-1 transition cursor-pointer"
            :class="
              task.user_rating === 1
                ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300'
                : 'border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200'
            "
            @click="store.submitRating(1)"
          >
            <ThumbsUp class="w-3.5 h-3.5" />
            有帮助
          </button>
          <button
            type="button"
            class="p-1.5 rounded-lg border text-xs flex items-center gap-1 transition cursor-pointer"
            :class="
              task.user_rating === -1
                ? 'border-rose-500/50 bg-rose-500/20 text-rose-300'
                : 'border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200'
            "
            @click="store.submitRating(-1)"
          >
            <ThumbsDown class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <h2 class="text-lg font-bold text-white leading-snug mb-3">
        {{ task.report.headline }}
      </h2>

      <p
        class="text-sm text-slate-300 leading-relaxed"
        v-html="renderGroundedMarkdown(task.report.executive_summary)"
      ></p>

      <!-- Quality Scorecard Strip -->
      <div
        v-if="task.evaluation"
        class="mt-4 pt-4 border-t border-slate-800/80 grid grid-cols-2 sm:grid-cols-5 gap-2.5"
      >
        <div class="rounded-lg bg-slate-950/70 border border-slate-800/80 p-2.5">
          <div class="text-[11px] text-slate-400 flex items-center gap-1">
            <ShieldCheck class="w-3.5 h-3.5 text-emerald-400" />
            综合可信分
          </div>
          <div class="text-base font-bold font-mono text-emerald-300 mt-0.5">
            {{ pct(task.evaluation.overall_score) }}
          </div>
        </div>
        <div class="rounded-lg bg-slate-950/70 border border-slate-800/80 p-2.5">
          <div class="text-[11px] text-slate-400">引文真实率</div>
          <div class="text-sm font-semibold font-mono text-slate-200 mt-0.5">
            {{ pct(task.evaluation.citation_precision) }}
          </div>
        </div>
        <div class="rounded-lg bg-slate-950/70 border border-slate-800/80 p-2.5">
          <div class="text-[11px] text-slate-400">数值一致性</div>
          <div class="text-sm font-semibold font-mono text-slate-200 mt-0.5">
            {{ pct(task.evaluation.numeric_consistency) }}
          </div>
        </div>
        <div class="rounded-lg bg-slate-950/70 border border-slate-800/80 p-2.5">
          <div class="text-[11px] text-slate-400">章节有据率</div>
          <div class="text-sm font-semibold font-mono text-slate-200 mt-0.5">
            {{ pct(task.evaluation.section_grounding_rate) }}
          </div>
        </div>
        <div class="rounded-lg bg-slate-950/70 border border-slate-800/80 p-2.5">
          <div class="text-[11px] text-slate-400">多模态覆盖</div>
          <div class="text-sm font-semibold font-mono text-slate-200 mt-0.5">
            {{ pct(task.evaluation.evidence_diversity) }}
          </div>
        </div>
      </div>

      <!-- Takeaways -->
      <ul v-if="task.report.key_takeaways.length" class="mt-4 space-y-1.5">
        <li
          v-for="(item, idx) in task.report.key_takeaways"
          :key="idx"
          class="flex items-start gap-2 text-xs text-slate-300"
        >
          <CheckCircle class="w-3.5 h-3.5 text-sky-400 shrink-0 mt-0.5" />
          <span v-html="renderGroundedMarkdown(item)"></span>
        </li>
      </ul>
    </div>

    <!-- Verification Warnings if any -->
    <div
      v-if="task.report.verification_warnings.length > 0"
      class="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-200 space-y-1"
    >
      <div class="font-semibold flex items-center gap-1.5">
        <AlertTriangle class="w-4 h-4 text-amber-400" />
        确定性校验拦截提示 ({{ task.report.verification_warnings.length }})
      </div>
      <div v-for="(w, idx) in task.report.verification_warnings" :key="idx">
        • {{ w }}
      </div>
    </div>

    <!-- Deterministic ECharts Grid -->
    <div
      v-if="task.report.charts.length > 0"
      class="grid grid-cols-1 xl:grid-cols-2 gap-4"
    >
      <EChartPanel
        v-for="chart in task.report.charts"
        :key="chart.chart_id"
        :chart="chart"
      />
    </div>

    <!-- Grounded Report Sections -->
    <div class="space-y-3.5">
      <section
        v-for="(sec, sIdx) in task.report.sections"
        :key="sIdx"
        class="rounded-xl border border-slate-800 bg-slate-900/60 p-4"
      >
        <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
          <h3 class="text-sm font-bold text-white">{{ sec.heading }}</h3>
          <div class="flex flex-wrap gap-1">
            <button
              v-for="cid in sec.citation_ids"
              :key="cid"
              type="button"
              class="px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/30 transition cursor-pointer"
              @click.stop="store.focusEvidence(cid)"
            >
              [{{ cid }}]
            </button>
          </div>
        </div>

        <p
          class="text-sm text-slate-200 leading-relaxed"
          v-html="renderGroundedMarkdown(sec.claim)"
        ></p>

        <ul
          v-if="sec.supporting_points.length > 0"
          class="mt-2.5 space-y-1.5 pl-4 list-disc text-xs text-slate-300"
        >
          <li
            v-for="(pt, pIdx) in sec.supporting_points"
            :key="pIdx"
            v-html="renderGroundedMarkdown(pt)"
          ></li>
        </ul>
      </section>
    </div>

    <!-- Action Recommendations -->
    <div
      v-if="task.report.action_recommendations.length > 0"
      class="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-4"
    >
      <h3 class="text-xs font-semibold text-emerald-300 flex items-center gap-1.5 mb-2">
        <Lightbulb class="w-4 h-4" />
        可执行改进与运营建议
      </h3>
      <ul class="space-y-1.5 text-xs text-slate-200">
        <li v-for="(rec, rIdx) in task.report.action_recommendations" :key="rIdx">
          {{ rIdx + 1 }}. {{ rec }}
        </li>
      </ul>
    </div>
  </div>

  <div
    v-else-if="task.status === 'failed'"
    class="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-5 text-xs text-rose-200 space-y-1.5"
  >
    <div class="font-semibold text-sm flex items-center gap-2 text-rose-300">
      <XCircle class="w-4 h-4 shrink-0" />
      归因任务执行失败
    </div>
    <p class="text-rose-200/90 leading-relaxed break-words">
      {{ task.error_message || "任务在异步消费阶段中止，请检查模型密钥配置或后端死信台账。" }}
    </p>
  </div>

  <div
    v-else
    class="rounded-2xl border border-slate-800 bg-slate-900/50 py-14 px-6 text-center text-xs text-slate-400 flex flex-col items-center gap-2.5"
  >
    <Loader2 class="w-5 h-5 animate-spin text-sky-400" />
    <div>
      正在执行假设规划、只读 SQL 沙箱聚合与混合语义检索（当前阶段：<span class="font-mono text-sky-300">{{ task.current_stage }}</span>）...
    </div>
  </div>
</template>
