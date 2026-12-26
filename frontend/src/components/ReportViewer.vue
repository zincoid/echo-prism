<script setup lang="ts">
import { ref } from "vue";
import {
  AlertTriangle,
  Ban,
  ChevronDown,
  ChevronUp,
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
const showScoreDetails = ref(false);

const MODE_LABELS: Record<string, string> = {
  AUTO: "智能归因",
  SENTIMENT: "舆情口碑诊断",
  ATTRIBUTION: "传播互动归因",
  TOPIC_MINING: "话题深度挖掘",
  COMPARISON: "多内容横向对比",
};

function modeLabel(mode: string): string {
  return MODE_LABELS[mode] ?? mode;
}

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

function formatLimitations(items: string[]): string {
  const cleaned = items
    .map((item) => item.trim().replace(/[。；;]+$/u, ""))
    .filter(Boolean);
  return cleaned.length > 0 ? `${cleaned.join("；")}。` : "";
}
</script>

<template>
  <div v-if="task.report" class="space-y-6" @click="onProseClick">
    <!-- Report Executive Header Card -->
    <article
      class="rounded-2xl bg-white border border-slate-200/80 p-6 sm:p-8 shadow-[0_1px_3px_rgba(15,23,42,0.04)]"
    >
      <!-- Top Metadata Strip -->
      <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div class="flex flex-wrap items-center gap-2">
          <span
            class="h-7 px-2.5 rounded-full text-xs font-medium bg-indigo-50 text-indigo-700 inline-flex items-center"
          >
            {{ modeLabel(task.report.resolved_mode) }}
          </span>

          <button
            v-if="task.evaluation"
            type="button"
            class="h-7 inline-flex items-center gap-1.5 px-2.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 hover:bg-emerald-100/80 transition cursor-pointer tabular-nums"
            @click="showScoreDetails = !showScoreDetails"
          >
            <ShieldCheck class="w-3.5 h-3.5" />
            <span>可信度 {{ pct(task.evaluation.overall_score) }}</span>
            <ChevronUp v-if="showScoreDetails" class="w-3 h-3" />
            <ChevronDown v-else class="w-3 h-3" />
          </button>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="h-7 px-2.5 rounded-lg border text-xs font-medium inline-flex items-center justify-center gap-1 transition cursor-pointer"
            :class="
              task.user_rating === 1
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-slate-200 bg-white text-slate-500 hover:text-slate-800 hover:bg-slate-50'
            "
            @click="store.submitRating(1)"
          >
            <ThumbsUp class="w-3.5 h-3.5" />
            <span>有帮助</span>
          </button>
          <button
            type="button"
            aria-label="反馈不佳"
            class="h-7 w-7 rounded-lg border text-xs inline-flex items-center justify-center transition cursor-pointer"
            :class="
              task.user_rating === -1
                ? 'border-rose-200 bg-rose-50 text-rose-700'
                : 'border-slate-200 bg-white text-slate-500 hover:text-slate-800 hover:bg-slate-50'
            "
            title="反馈不佳"
            @click="store.submitRating(-1)"
          >
            <ThumbsDown class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <!-- Expandable Evaluation Breakdown (Hidden by default to reduce clutter) -->
      <div
        v-if="showScoreDetails && task.evaluation"
        class="mb-5 rounded-xl bg-slate-50 border border-slate-200/70 p-4 grid grid-cols-2 sm:grid-cols-5 gap-3"
      >
        <div>
          <div class="text-[11px] text-slate-500">引文真实率</div>
          <div class="text-sm font-semibold text-slate-900 mt-0.5 tabular-nums">
            {{ pct(task.evaluation.citation_precision) }}
          </div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">数值一致性</div>
          <div class="text-sm font-semibold text-slate-900 mt-0.5 tabular-nums">
            {{ pct(task.evaluation.numeric_consistency) }}
          </div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">章节有据率</div>
          <div class="text-sm font-semibold text-slate-900 mt-0.5 tabular-nums">
            {{ pct(task.evaluation.section_grounding_rate) }}
          </div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">证据覆盖度</div>
          <div class="text-sm font-semibold text-slate-900 mt-0.5 tabular-nums">
            {{ pct(task.evaluation.evidence_diversity) }}
          </div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">模型消耗</div>
          <div class="text-sm font-semibold text-slate-700 mt-0.5 tabular-nums">
            {{ task.telemetry.token_usage.total_tokens.toLocaleString() }} tok
          </div>
        </div>
      </div>

      <!-- Headline & Executive Summary -->
      <h1 class="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight leading-snug">
        {{ task.report.headline }}
      </h1>

      <p
        class="mt-4 text-[15px] text-slate-700 leading-7"
        v-html="renderGroundedMarkdown(task.report.executive_summary)"
      ></p>

      <!-- Key Takeaways Callout -->
      <div
        v-if="task.report.key_takeaways.length > 0"
        class="mt-6 rounded-xl bg-slate-50/90 border border-slate-200/70 p-4 sm:p-5"
      >
        <div class="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">
          核心结论速览
        </div>
        <ul class="space-y-2.5">
          <li
            v-for="(item, idx) in task.report.key_takeaways"
            :key="idx"
            class="flex items-start gap-2.5 text-sm text-slate-700 leading-relaxed"
          >
            <span
              class="w-1.5 h-1.5 rounded-full bg-indigo-500 shrink-0 mt-[9px]"
            ></span>
            <span v-html="renderGroundedMarkdown(item)"></span>
          </li>
        </ul>
      </div>
    </article>

    <!-- Verification Warnings -->
    <div
      v-if="task.report.verification_warnings.length > 0"
      class="rounded-2xl border border-amber-200 bg-amber-50/80 px-5 py-4 text-xs text-amber-900 space-y-1.5"
    >
      <div class="font-semibold flex items-center gap-1.5 text-amber-800">
        <AlertTriangle class="w-4 h-4 text-amber-600" />
        证据校验提醒（{{ task.report.verification_warnings.length }}）
      </div>
      <div
        v-for="(w, idx) in task.report.verification_warnings"
        :key="idx"
        class="leading-relaxed"
      >
        • {{ w }}
      </div>
    </div>

    <!-- Verified Charts Grid -->
    <div
      v-if="task.report.charts.length > 0"
      class="grid gap-5"
      :class="
        task.report.charts.length === 1
          ? 'grid-cols-1'
          : 'grid-cols-1 lg:grid-cols-2'
      "
    >
      <EChartPanel
        v-for="chart in task.report.charts"
        :key="chart.chart_id"
        :chart="chart"
      />
    </div>

    <!-- Cohesive Report Document Sections -->
    <div
      v-if="task.report.sections.length > 0"
      class="rounded-2xl bg-white border border-slate-200/80 px-6 sm:px-8 py-2 divide-y divide-slate-100 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
    >
      <section
        v-for="(sec, sIdx) in task.report.sections"
        :key="sIdx"
        class="py-6"
      >
        <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h2 class="text-base font-semibold text-slate-900">
            {{ sec.heading }}
          </h2>
          <div class="flex flex-wrap gap-1">
            <button
              v-for="cid in sec.citation_ids"
              :key="cid"
              type="button"
              class="h-6 px-2 rounded-md text-[11px] font-mono font-semibold bg-slate-100 text-slate-600 hover:bg-indigo-50 hover:text-indigo-700 inline-flex items-center transition cursor-pointer"
              @click.stop="store.focusEvidence(cid)"
            >
              {{ cid }}
            </button>
          </div>
        </div>

        <p
          class="text-[15px] text-slate-700 leading-7"
          v-html="renderGroundedMarkdown(sec.claim)"
        ></p>

        <ul
          v-if="sec.supporting_points.length > 0"
          class="mt-3.5 space-y-2 pl-5 list-disc marker:text-slate-300 text-sm text-slate-600 leading-relaxed"
        >
          <li
            v-for="(pt, pIdx) in sec.supporting_points"
            :key="pIdx"
            v-html="renderGroundedMarkdown(pt)"
          ></li>
        </ul>
      </section>
    </div>

    <!-- Opt-in Recommendations -->
    <div
      v-if="task.report.action_recommendations.length > 0"
      class="rounded-2xl bg-emerald-50/60 border border-emerald-200/80 p-6"
    >
      <h3 class="text-sm font-semibold text-emerald-900 flex items-center gap-2 mb-3.5">
        <Lightbulb class="w-4 h-4 text-emerald-600" />
        延伸建议
      </h3>
      <ol class="space-y-2.5">
        <li
          v-for="(rec, rIdx) in task.report.action_recommendations"
          :key="rIdx"
          class="flex items-start gap-3 text-sm text-slate-700 leading-relaxed"
        >
          <span
            class="w-5 h-5 rounded-full bg-emerald-600/15 text-emerald-800 text-xs font-semibold flex items-center justify-center shrink-0 mt-0.5 tabular-nums"
          >
            {{ rIdx + 1 }}
          </span>
          <span v-html="renderGroundedMarkdown(rec)"></span>
        </li>
      </ol>
    </div>

    <!-- Subtle Limitations Footnote -->
    <p
      v-if="task.report.limitations.length > 0"
      class="px-1 text-xs text-slate-400 leading-relaxed"
    >
      <span>数据范围与局限：</span>
      <span
        v-html="renderGroundedMarkdown(formatLimitations(task.report.limitations))"
      ></span>
    </p>
  </div>

  <!-- Cancelled Task Card -->
  <div
    v-else-if="task.status === 'cancelled'"
    class="rounded-2xl border border-slate-200/90 bg-white p-6 text-sm text-slate-700 space-y-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
  >
    <div class="font-semibold flex items-center gap-2 text-slate-800">
      <Ban class="w-4 h-4 shrink-0 text-slate-400" />
      <span>分析已手动停止</span>
    </div>
    <p class="text-xs text-slate-500 leading-relaxed">
      后台任务已中止并停止模型调用。你可以点击上方「重新分析」再次发起，或从左侧点击「+ 新提问」切换问题。
    </p>
  </div>

  <!-- Failed Task Card -->
  <div
    v-else-if="task.status === 'failed'"
    class="rounded-2xl border border-rose-200 bg-rose-50/70 p-6 text-sm text-rose-800 space-y-2"
  >
    <div class="font-semibold flex items-center gap-2 text-rose-700">
      <XCircle class="w-4 h-4 shrink-0" />
      归因任务执行失败
    </div>
    <p class="text-xs text-rose-700/90 leading-relaxed break-words">
      {{
        task.error_message ||
        "任务在异步消费阶段中止，请检查模型密钥配置或管理员死信台账。"
      }}
    </p>
  </div>

  <!-- Running Skeleton / Loading Card -->
  <div
    v-else
    class="rounded-2xl bg-white border border-slate-200/80 py-16 px-6 text-center space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
  >
    <Loader2 class="w-6 h-6 animate-spin text-indigo-600 mx-auto" />
    <div class="text-sm font-medium text-slate-800">
      正在生成有据归因报告…
    </div>
    <p class="text-xs text-slate-500 max-w-md mx-auto">
      系统正在并行执行只读 SQL 指标统计、评论混合检索与数值一致性核验，完成后将自动呈现完整报告与交互图表。
    </p>
  </div>
</template>
